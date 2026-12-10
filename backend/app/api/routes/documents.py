from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from google.genai import types
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.config import settings
from app.core.security import (
    compute_sha256,
    limiter,
    safe_storage_path,
    validate_file_upload,
    verify_api_key,
)
from app.db.models import (
    Document,
    DocumentEmbedding,
    ExtractedInvoice,
    LineItem,
    ProcessingHistory,
    ValidationErrorRecord,
)
from app.db.session import get_db
from app.schemas.documents import (
    DocumentCorrectionRequest,
    DocumentDetailResponse,
    DocumentStatusResponse,
    SearchResponse,
    SearchResultItem,
    UploadItemResult,
    UploadResponse,
)
from app.services.extractor import (
    ExtractedInvoiceSchema,
    LineItemSchema,
    get_genai_client,
)
from app.services.validator import validate_invoice
from app.worker import process_document_task

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/documents",
    tags=["Documents"],
    dependencies=[Depends(verify_api_key)],
)


def _to_status_response(doc: Document) -> DocumentStatusResponse:
    inv = doc.extracted_invoice
    return DocumentStatusResponse(
        id=doc.id,
        original_filename=doc.original_filename,
        status=doc.status,
        needs_review=doc.needs_review,
        page_count=doc.page_count,
        error_message=doc.error_message,
        updated_at=doc.updated_at,
        file_type=doc.file_type,
        invoice_number=inv.invoice_number if inv else None,
        supplier_name=inv.supplier_name if inv else None,
        total=inv.total if inv else None,
        currency=inv.currency if inv else None,
    )


def _load_document_detail(db: Session, document_id: UUID) -> Document:
    doc = (
        db.query(Document)
        .options(
            joinedload(Document.extracted_invoice).joinedload(ExtractedInvoice.line_items),
            selectinload(Document.validation_errors),
            selectinload(Document.processing_history),
        )
        .filter(Document.id == document_id)
        .first()
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )
    if doc.extracted_invoice is not None:
        doc.extracted_invoice.line_items.sort(key=lambda item: item.line_index)
    doc.processing_history.sort(key=lambda h: h.created_at)
    doc.validation_errors.sort(key=lambda err: err.created_at)
    return doc


def _extract_snippet(raw_text: str | None, query_text: str, max_len: int = 240) -> str | None:
    if not raw_text:
        return None
    cleaned = " ".join(raw_text.split())
    if not cleaned:
        return None
    if not query_text.strip():
        return cleaned[:max_len]

    lowered = cleaned.lower()
    terms = [t.lower() for t in query_text.split() if len(t) >= 2]
    idx = -1
    for term in terms:
        pos = lowered.find(term)
        if pos != -1:
            idx = pos
            break

    if idx == -1:
        return cleaned[:max_len]

    start = max(0, idx - 60)
    end = min(len(cleaned), start + max_len)
    snippet = cleaned[start:end]
    if start > 0:
        snippet = "..." + snippet
    if end < len(cleaned):
        snippet = snippet + "..."
    return snippet


@router.post("/upload", response_model=UploadResponse)
@limiter.limit("30/minute")
async def upload_documents(
    request: Request,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
) -> UploadResponse:
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one file must be provided.",
        )
    if len(files) > 20:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maximum 20 files allowed per upload request.",
        )

    uploaded: list[UploadItemResult] = []
    rejected: list[dict[str, str]] = []

    for upload in files:
        orig_name = Path(upload.filename or "unknown").name or "unknown"
        try:
            file_bytes = await upload.read()
            file_type = validate_file_upload(file_bytes, orig_name)
        except ValueError as exc:
            rejected.append({"filename": orig_name, "reason": str(exc)})
            continue
        finally:
            await upload.close()

        sha256 = compute_sha256(file_bytes)
        existing = (
            db.query(Document)
            .filter(Document.sha256_hash == sha256, Document.status != "failed")
            .first()
        )
        if existing is not None:
            uploaded.append(
                UploadItemResult(
                    document_id=existing.id,
                    original_filename=existing.original_filename,
                    file_type=existing.file_type,
                    status=existing.status,
                    already_existed=True,
                )
            )
            continue

        stored_name, target_path = safe_storage_path(file_type)
        target_path.write_bytes(file_bytes)

        doc = Document(
            filename=stored_name,
            original_filename=orig_name,
            file_type=file_type,
            file_size_bytes=len(file_bytes),
            sha256_hash=sha256,
            status="pending",
        )
        db.add(doc)
        db.flush()

        db.add(
            ProcessingHistory(
                document_id=doc.id,
                stage="upload",
                status="completed",
                message=f"Uploaded '{orig_name}' ({len(file_bytes)} bytes).",
            )
        )
        db.commit()
        db.refresh(doc)

        try:
            process_document_task.delay(str(doc.id))
        except Exception:
            logger.exception("Failed to enqueue Celery task for document %s", doc.id)
            doc.status = "failed"
            doc.needs_review = True
            doc.error_message = "Failed to enqueue background processing task."
            db.add(
                ProcessingHistory(
                    document_id=doc.id,
                    stage="upload",
                    status="failed",
                    message=doc.error_message,
                )
            )
            db.commit()

        uploaded.append(
            UploadItemResult(
                document_id=doc.id,
                original_filename=doc.original_filename,
                file_type=doc.file_type,
                status=doc.status,
                already_existed=False,
            )
        )

    return UploadResponse(uploaded=uploaded, rejected=rejected)


@router.get("", response_model=list[DocumentStatusResponse])
def list_documents(
    doc_status: str | None = Query(default=None, alias="status"),
    needs_review: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[DocumentStatusResponse]:
    query = db.query(Document).options(joinedload(Document.extracted_invoice))
    if doc_status is not None:
        query = query.filter(Document.status == doc_status)
    if needs_review is not None:
        query = query.filter(Document.needs_review == needs_review)

    docs = (
        query.order_by(Document.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [_to_status_response(doc) for doc in docs]


@router.get("/search", response_model=SearchResponse)
@limiter.limit("60/minute")
def search_documents(
    request: Request,
    q: str = Query(default=""),
    mode: Literal["hybrid", "keyword", "semantic"] = Query(default="hybrid"),
    needs_review: bool | None = Query(default=None),
    doc_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> SearchResponse:
    filters: list[Any] = []
    if needs_review is not None:
        filters.append(Document.needs_review == needs_review)
    if doc_status is not None:
        filters.append(Document.status == doc_status)

    query_text = q.strip()
    if not query_text:
        recent_docs = (
            db.query(Document)
            .options(joinedload(Document.extracted_invoice))
            .filter(*filters)
            .order_by(Document.created_at.desc())
            .limit(limit)
            .all()
        )
        items = [
            SearchResultItem(
                id=doc.id,
                original_filename=doc.original_filename,
                file_type=doc.file_type,
                status=doc.status,
                needs_review=doc.needs_review,
                invoice_number=doc.extracted_invoice.invoice_number if doc.extracted_invoice else None,
                supplier_name=doc.extracted_invoice.supplier_name if doc.extracted_invoice else None,
                total=doc.extracted_invoice.total if doc.extracted_invoice else None,
                currency=doc.extracted_invoice.currency if doc.extracted_invoice else None,
                score=1.0,
                snippet=_extract_snippet(doc.raw_text, ""),
                created_at=doc.created_at,
            )
            for doc in recent_docs
        ]
        return SearchResponse(query="", mode=mode, total_results=len(items), results=items)

    docs_by_id: dict[UUID, Document] = {}
    raw_kw_scores: dict[UUID, float] = {}
    sem_scores: dict[UUID, float] = {}
    candidate_limit = max(limit * 3, 50)

    if mode in ("hybrid", "keyword"):
        pattern = f"%{query_text}%"
        tsq = func.websearch_to_tsquery("english", query_text)
        fts_rank = func.coalesce(func.ts_rank(Document.search_vector, tsq), 0.0)
        ilike_boost = (
            case((Document.original_filename.ilike(pattern), 0.5), else_=0.0)
            + case((ExtractedInvoice.invoice_number.ilike(pattern), 0.8), else_=0.0)
            + case((ExtractedInvoice.supplier_name.ilike(pattern), 0.6), else_=0.0)
            + case((ExtractedInvoice.customer_name.ilike(pattern), 0.4), else_=0.0)
        )
        combined_kw = (fts_rank + ilike_boost).label("kw_score")

        kw_rows = (
            db.query(Document, combined_kw)
            .outerjoin(ExtractedInvoice, ExtractedInvoice.document_id == Document.id)
            .options(joinedload(Document.extracted_invoice))
            .filter(
                *filters,
                or_(
                    Document.search_vector.op("@@")(tsq),
                    Document.original_filename.ilike(pattern),
                    ExtractedInvoice.invoice_number.ilike(pattern),
                    ExtractedInvoice.supplier_name.ilike(pattern),
                    ExtractedInvoice.customer_name.ilike(pattern),
                ),
            )
            .order_by(combined_kw.desc(), Document.created_at.desc())
            .limit(candidate_limit)
            .all()
        )
        for doc, kw_score in kw_rows:
            docs_by_id[doc.id] = doc
            raw_kw_scores[doc.id] = float(kw_score or 0.0)

    if mode in ("hybrid", "semantic"):
        query_vec: list[float] | None = None
        try:
            client = get_genai_client()
            embed_resp = client.models.embed_content(
                model=settings.GEMINI_EMBEDDING_MODEL,
                contents=query_text,
                config=types.EmbedContentConfig(output_dimensionality=768),
            )
            if embed_resp.embeddings and embed_resp.embeddings[0].values:
                query_vec = list(embed_resp.embeddings[0].values)
        except Exception as exc:
            logger.warning("Semantic query embedding failed: %s", exc)
            if mode == "semantic":
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Semantic search is currently unavailable.",
                ) from exc

        if query_vec is not None:
            distance_expr = DocumentEmbedding.embedding.cosine_distance(query_vec)
            sem_rows = (
                db.query(Document, (1.0 - distance_expr).label("similarity"))
                .join(DocumentEmbedding, DocumentEmbedding.document_id == Document.id)
                .options(joinedload(Document.extracted_invoice))
                .filter(*filters)
                .order_by(distance_expr.asc())
                .limit(candidate_limit)
                .all()
            )
            for doc, sim in sem_rows:
                docs_by_id[doc.id] = doc
                clamped = max(0.0, min(1.0, float(sim or 0.0)))
                sem_scores[doc.id] = clamped

    max_kw = max(raw_kw_scores.values(), default=0.0)
    norm_kw = {
        doc_id: (val / max_kw if max_kw > 0.0 else 0.0)
        for doc_id, val in raw_kw_scores.items()
    }

    scored_docs: list[tuple[float, Document]] = []
    for doc_id, doc in docs_by_id.items():
        kw = norm_kw.get(doc_id, 0.0)
        sem = sem_scores.get(doc_id, 0.0)
        if mode == "keyword":
            final_score = kw
        elif mode == "semantic":
            final_score = sem
        else:
            final_score = 0.4 * kw + 0.6 * sem

        if final_score > 0.0:
            scored_docs.append((round(final_score, 6), doc))

    scored_docs.sort(key=lambda pair: (pair[0], pair[1].created_at), reverse=True)
    top_docs = scored_docs[:limit]

    results = [
        SearchResultItem(
            id=doc.id,
            original_filename=doc.original_filename,
            file_type=doc.file_type,
            status=doc.status,
            needs_review=doc.needs_review,
            invoice_number=doc.extracted_invoice.invoice_number if doc.extracted_invoice else None,
            supplier_name=doc.extracted_invoice.supplier_name if doc.extracted_invoice else None,
            total=doc.extracted_invoice.total if doc.extracted_invoice else None,
            currency=doc.extracted_invoice.currency if doc.extracted_invoice else None,
            score=score,
            snippet=_extract_snippet(doc.raw_text, query_text),
            created_at=doc.created_at,
        )
        for score, doc in top_docs
    ]
    return SearchResponse(
        query=query_text,
        mode=mode,
        total_results=len(results),
        results=results,
    )


@router.get("/{document_id}/status", response_model=DocumentStatusResponse)
def get_document_status(
    document_id: UUID,
    db: Session = Depends(get_db),
) -> DocumentStatusResponse:
    doc = (
        db.query(Document)
        .options(joinedload(Document.extracted_invoice))
        .filter(Document.id == document_id)
        .first()
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )
    return _to_status_response(doc)


@router.get("/{document_id}", response_model=DocumentDetailResponse)
def get_document_detail(
    document_id: UUID,
    db: Session = Depends(get_db),
) -> DocumentDetailResponse:
    doc = _load_document_detail(db, document_id)
    return DocumentDetailResponse.model_validate(doc)


@router.patch("/{document_id}/correct", response_model=DocumentDetailResponse)
def correct_document(
    document_id: UUID,
    payload: DocumentCorrectionRequest,
    db: Session = Depends(get_db),
) -> DocumentDetailResponse:
    doc = _load_document_detail(db, document_id)
    inv = doc.extracted_invoice
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document has no extracted invoice to correct.",
        )

    scalar_fields = (
        "invoice_number",
        "invoice_date",
        "supplier_name",
        "customer_name",
        "subtotal",
        "tax",
        "total",
        "currency",
    )
    for field_name in scalar_fields:
        if field_name in payload.model_fields_set:
            setattr(inv, field_name, getattr(payload, field_name))

    if "line_items" in payload.model_fields_set and payload.line_items is not None:
        inv.line_items.clear()
        db.flush()
        for idx, item_in in enumerate(payload.line_items):
            inv.line_items.append(
                LineItem(
                    invoice_id=inv.id,
                    line_index=idx,
                    description=item_in.description,
                    quantity=item_in.quantity,
                    unit_price=item_in.unit_price,
                    line_total=item_in.line_total,
                )
            )

    inv.is_manually_corrected = True
    db.flush()

    sorted_items = sorted(inv.line_items, key=lambda item: item.line_index)
    schema = ExtractedInvoiceSchema(
        invoice_number=inv.invoice_number,
        invoice_date=inv.invoice_date.isoformat() if inv.invoice_date else None,
        supplier_name=inv.supplier_name,
        customer_name=inv.customer_name,
        subtotal=float(inv.subtotal) if inv.subtotal is not None else None,
        tax=float(inv.tax) if inv.tax is not None else None,
        total=float(inv.total) if inv.total is not None else None,
        currency=inv.currency,
        line_items=[
            LineItemSchema(
                description=li.description,
                quantity=float(li.quantity) if li.quantity is not None else None,
                unit_price=float(li.unit_price) if li.unit_price is not None else None,
                line_total=float(li.line_total) if li.line_total is not None else None,
            )
            for li in sorted_items
        ],
        confidence_notes=inv.confidence_notes if isinstance(inv.confidence_notes, dict) else {},
    )
    inv.raw_json = schema.model_dump(mode="json")

    db.query(ValidationErrorRecord).filter(
        ValidationErrorRecord.document_id == doc.id
    ).delete(synchronize_session=False)

    needs_review, errors = validate_invoice(db, doc.id, schema)
    for err in errors:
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
    doc.status = "needs_review" if needs_review else "completed"

    db.add(
        ProcessingHistory(
            document_id=doc.id,
            stage="manual_correction",
            status="completed",
            message="Manual user correction applied and re-validated",
        )
    )
    db.commit()

    refreshed = _load_document_detail(db, document_id)
    return DocumentDetailResponse.model_validate(refreshed)


@router.post("/{document_id}/reprocess", response_model=DocumentStatusResponse)
def reprocess_document(
    document_id: UUID,
    db: Session = Depends(get_db),
) -> DocumentStatusResponse:
    doc = (
        db.query(Document)
        .options(joinedload(Document.extracted_invoice))
        .filter(Document.id == document_id)
        .first()
    )
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    base_dir = settings.upload_path.resolve()
    target = (base_dir / doc.filename).resolve()
    if not target.is_relative_to(base_dir) or not target.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored document file is missing and cannot be reprocessed.",
        )

    doc.status = "pending"
    doc.error_message = None
    db.add(
        ProcessingHistory(
            document_id=doc.id,
            stage="reprocess",
            status="started",
            message="Document queued for reprocessing.",
        )
    )
    db.commit()
    db.refresh(doc)

    try:
        process_document_task.delay(str(doc.id))
    except Exception as exc:
        logger.exception("Failed to enqueue reprocess task for document %s", doc.id)
        doc.status = "failed"
        doc.error_message = "Failed to enqueue reprocessing task."
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Background worker queue is unavailable.",
        ) from exc

    return _to_status_response(doc)
