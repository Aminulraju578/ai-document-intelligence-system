from __future__ import annotations

import logging
import time
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from celery import Celery
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import (
    Document,
    DocumentEmbedding,
    ExtractedInvoice,
    LineItem,
    ProcessingHistory,
    ValidationErrorRecord,
)
from app.db.session import SessionLocal
from app.services.extractor import (
    ExtractionServiceError,
    extract_invoice_data,
    generate_embedding,
)
from app.services.ingestion import DocumentProcessingError, ingest_document
from app.services.validator import validate_invoice

logger = logging.getLogger(__name__)

celery_app = Celery(
    "docintel",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_soft_time_limit=300,
    task_time_limit=360,
)


def _log_history(
    db: Session,
    document_id: UUID,
    stage: str,
    status: str,
    message: str | None = None,
    duration_ms: int | None = None,
) -> None:
    entry = ProcessingHistory(
        document_id=document_id,
        stage=stage,
        status=status,
        message=message,
        duration_ms=duration_ms,
    )
    db.add(entry)
    db.flush()


def _safe_parse_date(date_str: str | None) -> date | None:
    if not date_str or not isinstance(date_str, str):
        return None
    cleaned = date_str.strip()
    if len(cleaned) != 10:
        return None
    try:
        return datetime.strptime(cleaned, "%Y-%m-%d").date()
    except ValueError:
        return None


def _to_decimal_or_none(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


@celery_app.task(bind=True, max_retries=3, name="process_document_task")
def process_document_task(self, document_id_str: str) -> dict[str, Any]:
    db = SessionLocal()
    doc_id = UUID(document_id_str)

    try:
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if doc is None:
            logger.warning("process_document_task: document %s not found", document_id_str)
            return {"status": "not_found", "document_id": document_id_str}

        doc.status = "processing"
        doc.error_message = None
        db.commit()

        # Stage 1: Ingestion
        t0 = time.perf_counter()
        _log_history(db, doc.id, "ingestion", "started")
        db.commit()

        base_dir = settings.upload_path.resolve()
        file_path = (base_dir / doc.filename).resolve()
        if not file_path.is_relative_to(base_dir) or not file_path.is_file():
            raise DocumentProcessingError(
                "CORRUPTED_FILE", "Stored document file is missing or inaccessible."
            )

        ingestion_result = ingest_document(file_path, doc.file_type)
        doc.page_count = ingestion_result.page_count
        doc.raw_text = ingestion_result.raw_text
        ingestion_ms = int((time.perf_counter() - t0) * 1000)
        _log_history(
            db,
            doc.id,
            "ingestion",
            "completed",
            message=f"Extracted {ingestion_result.page_count} page(s)/sheet(s).",
            duration_ms=ingestion_ms,
        )
        db.commit()

        # Stage 2: AI Information Extraction
        t0 = time.perf_counter()
        _log_history(db, doc.id, "extraction", "started")
        db.commit()

        extracted = extract_invoice_data(doc.raw_text or "")

        existing_invoice = (
            db.query(ExtractedInvoice)
            .filter(ExtractedInvoice.document_id == doc.id)
            .first()
        )
        if existing_invoice is not None:
            db.delete(existing_invoice)
            db.flush()

        new_invoice = ExtractedInvoice(
            document_id=doc.id,
            invoice_number=extracted.invoice_number,
            invoice_date=_safe_parse_date(extracted.invoice_date),
            supplier_name=extracted.supplier_name,
            customer_name=extracted.customer_name,
            subtotal=_to_decimal_or_none(extracted.subtotal),
            tax=_to_decimal_or_none(extracted.tax),
            total=_to_decimal_or_none(extracted.total),
            currency=extracted.currency,
            raw_json=extracted.model_dump(mode="json"),
            confidence_notes=extracted.confidence_notes,
            is_manually_corrected=False,
        )
        db.add(new_invoice)
        db.flush()

        for idx, item in enumerate(extracted.line_items):
            db.add(
                LineItem(
                    invoice_id=new_invoice.id,
                    line_index=idx,
                    description=item.description,
                    quantity=_to_decimal_or_none(item.quantity),
                    unit_price=_to_decimal_or_none(item.unit_price),
                    line_total=_to_decimal_or_none(item.line_total),
                )
            )

        extraction_ms = int((time.perf_counter() - t0) * 1000)
        _log_history(
            db,
            doc.id,
            "extraction",
            "completed",
            message=f"Extracted {len(extracted.line_items)} line item(s).",
            duration_ms=extraction_ms,
        )
        db.commit()

        # Stage 3: Validation & Cross-Verification
        t0 = time.perf_counter()
        _log_history(db, doc.id, "validation", "started")
        db.commit()

        db.query(ValidationErrorRecord).filter(
            ValidationErrorRecord.document_id == doc.id
        ).delete(synchronize_session=False)

        needs_review, validation_errors = validate_invoice(db, doc.id, extracted)
        for err in validation_errors:
            db.add(
                ValidationErrorRecord(
                    document_id=doc.id,
                    rule_code=err["rule_code"],
                    severity=err["severity"],
                    field_name=err.get("field_name"),
                    message=err["message"],
                    details=err.get("details"),
                )
            )

        doc.needs_review = needs_review
        validation_ms = int((time.perf_counter() - t0) * 1000)
        _log_history(
            db,
            doc.id,
            "validation",
            "completed",
            message=f"Found {len(validation_errors)} validation issue(s).",
            duration_ms=validation_ms,
        )
        db.commit()

        # Stage 4: Semantic Embedding (graceful degradation on transient failure)
        t0 = time.perf_counter()
        _log_history(db, doc.id, "embedding", "started")
        db.commit()
        try:
            vector = generate_embedding(extracted, doc.raw_text or "")
            existing_emb = (
                db.query(DocumentEmbedding)
                .filter(DocumentEmbedding.document_id == doc.id)
                .first()
            )
            preview = (doc.raw_text or "")[:500]
            if existing_emb is not None:
                existing_emb.embedding = vector
                existing_emb.content_preview = preview
            else:
                db.add(
                    DocumentEmbedding(
                        document_id=doc.id,
                        embedding=vector,
                        content_preview=preview,
                    )
                )
            embedding_ms = int((time.perf_counter() - t0) * 1000)
            _log_history(
                db,
                doc.id,
                "embedding",
                "completed",
                duration_ms=embedding_ms,
            )
        except (ExtractionServiceError, Exception) as emb_exc:
            embedding_ms = int((time.perf_counter() - t0) * 1000)
            logger.warning(
                "Embedding generation failed for document %s: %s",
                document_id_str,
                emb_exc,
            )
            _log_history(
                db,
                doc.id,
                "embedding",
                "failed",
                message=f"Embedding skipped: {str(emb_exc)[:300]}",
                duration_ms=embedding_ms,
            )

        doc.status = "needs_review" if needs_review else "completed"
        db.commit()
        return {
            "status": doc.status,
            "document_id": document_id_str,
            "needs_review": needs_review,
        }

    except DocumentProcessingError as exc:
        db.rollback()
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if doc is not None:
            doc.status = "failed"
            doc.needs_review = True
            doc.error_message = f"[{exc.error_code}] {exc.message}"
            _log_history(db, doc.id, "ingestion", "failed", message=doc.error_message)
            db.commit()
        return {
            "status": "failed",
            "document_id": document_id_str,
            "error_code": exc.error_code,
        }

    except SoftTimeLimitExceeded:
        db.rollback()
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if doc is not None:
            doc.status = "failed"
            doc.needs_review = True
            doc.error_message = "[TIMEOUT] Processing exceeded time limit"
            _log_history(db, doc.id, "worker", "failed", message=doc.error_message)
            db.commit()
        return {
            "status": "failed",
            "document_id": document_id_str,
            "error_code": "TIMEOUT",
        }

    except Exception as exc:
        db.rollback()
        logger.exception("Transient/unexpected error processing document %s", document_id_str)
        doc = db.query(Document).filter(Document.id == doc_id).first()
        is_permanent = isinstance(exc, ExtractionServiceError) and not exc.retryable
        if doc is not None:
            _log_history(
                db,
                doc.id,
                "extraction" if is_permanent else "worker",
                "failed",
                message=str(exc)[:500],
            )
            if is_permanent:
                doc.status = "failed"
                doc.needs_review = True
                doc.error_message = f"[EXTRACTION_ERROR] {str(exc)[:300]}"
                db.commit()
                return {
                    "status": "failed",
                    "document_id": document_id_str,
                    "error": doc.error_message,
                }
            if self.request.retries >= self.max_retries:
                doc.status = "failed"
                doc.needs_review = True
                doc.error_message = "Processing failed after maximum retries"
                db.commit()
                return {
                    "status": "failed",
                    "document_id": document_id_str,
                    "error": doc.error_message,
                }
            db.commit()

        countdown = min(60, (2 ** self.request.retries) * 5)
        raise self.retry(exc=exc, countdown=countdown)

    finally:
        db.close()
