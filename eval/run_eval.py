from __future__ import annotations

import json
import sys
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy.orm import Session  # noqa: E402

from app.db.models import Document, ExtractedInvoice  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.services.extractor import ExtractionServiceError, extract_invoice_data  # noqa: E402
from app.services.ingestion import DocumentProcessingError, ingest_document  # noqa: E402
from app.services.validator import validate_invoice  # noqa: E402

DATASET_DIR = ROOT_DIR / "eval" / "dataset"
GROUND_TRUTH_PATH = ROOT_DIR / "eval" / "ground_truth.json"
REPORT_PATH = ROOT_DIR / "docs" / "evaluation_report.md"

EVAL_FIELDS = (
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "subtotal",
    "tax",
    "total",
    "currency",
)


def _norm_str(val: Any) -> str | None:
    if val is None:
        return None
    cleaned = " ".join(str(val).strip().lower().split())
    return cleaned if cleaned else None


def _to_dec(val: Any) -> Decimal | None:
    if val is None:
        return None
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError):
        return None


def _field_matches(field_name: str, predicted: Any, expected: Any) -> bool:
    if field_name in ("subtotal", "tax", "total"):
        p_dec = _to_dec(predicted)
        e_dec = _to_dec(expected)
        if p_dec is None or e_dec is None:
            return p_dec is None and e_dec is None
        return abs(p_dec - e_dec) <= Decimal("0.01")
    return _norm_str(predicted) == _norm_str(expected)


def main() -> None:
    items: list[dict[str, Any]] = json.loads(
        GROUND_TRUTH_PATH.read_text(encoding="utf-8")
    )

    field_correct: dict[str, int] = {f: 0 for f in EVAL_FIELDS}
    field_total: dict[str, int] = {f: 0 for f in EVAL_FIELDS}
    durations: list[float] = []

    valid_docs_count = 0
    valid_docs_succeeded = 0
    corrupted_docs_count = 0
    corrupted_docs_caught = 0

    expected_val_checks = 0
    caught_val_checks = 0

    per_doc_rows: list[dict[str, Any]] = []

    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")

    try:
        for item in items:
            filename = item["filename"]
            file_type = item["file_type"]
            file_path = DATASET_DIR / filename
            expect_failure = bool(item["expect_failure"])
            expected_val_codes: list[str] = item.get("expected_validation_codes") or []

            t0 = time.perf_counter()
            if expect_failure:
                corrupted_docs_count += 1
                try:
                    ingest_document(file_path, file_type)
                    elapsed = time.perf_counter() - t0
                    durations.append(elapsed)
                    per_doc_rows.append(
                        {
                            "filename": filename,
                            "category": item["category"],
                            "status": "UNEXPECTED_SUCCESS",
                            "duration_s": round(elapsed, 3),
                            "field_acc": "N/A",
                            "validation_codes": [],
                        }
                    )
                except DocumentProcessingError as exc:
                    elapsed = time.perf_counter() - t0
                    durations.append(elapsed)
                    if exc.error_code == item["expected_error_code"]:
                        corrupted_docs_caught += 1
                    per_doc_rows.append(
                        {
                            "filename": filename,
                            "category": item["category"],
                            "status": f"CAUGHT:{exc.error_code}",
                            "duration_s": round(elapsed, 3),
                            "field_acc": "N/A",
                            "validation_codes": [],
                        }
                    )
                continue

            valid_docs_count += 1
            try:
                ingestion = ingest_document(file_path, file_type)
                extracted = None
                for attempt in range(4):
                    try:
                        extracted = extract_invoice_data(ingestion.raw_text)
                        break
                    except ExtractionServiceError as ext_exc:
                        if not ext_exc.retryable or attempt == 3:
                            raise
                        time.sleep(2.0 * (attempt + 1))
                assert extracted is not None

                doc_id = uuid.uuid4()
                needs_review, val_errors = validate_invoice(db, doc_id, extracted)
                found_codes = sorted({err["rule_code"] for err in val_errors})

                # Persist into rolled-back session so later files cross-verify against it
                db_doc = Document(
                    id=doc_id,
                    filename=filename,
                    original_filename=filename,
                    file_type=file_type,
                    file_size_bytes=file_path.stat().st_size,
                    sha256_hash=uuid.uuid4().hex.ljust(64, "0")[:64],
                    status="needs_review" if needs_review else "completed",
                    page_count=ingestion.page_count,
                    raw_text=ingestion.raw_text,
                    needs_review=needs_review,
                )
                db.add(db_doc)
                db.flush()

                parsed_date = None
                if extracted.invoice_date:
                    try:
                        parsed_date = datetime.strptime(
                            extracted.invoice_date.strip(), "%Y-%m-%d"
                        ).date()
                    except ValueError:
                        parsed_date = None

                db.add(
                    ExtractedInvoice(
                        document_id=doc_id,
                        invoice_number=extracted.invoice_number,
                        invoice_date=parsed_date,
                        supplier_name=extracted.supplier_name,
                        customer_name=extracted.customer_name,
                        subtotal=_to_dec(extracted.subtotal),
                        tax=_to_dec(extracted.tax),
                        total=_to_dec(extracted.total),
                        currency=extracted.currency,
                        raw_json=extracted.model_dump(mode="json"),
                    )
                )
                db.flush()

                elapsed = time.perf_counter() - t0
                durations.append(elapsed)
                valid_docs_succeeded += 1

                gt_fields = item["fields"]
                doc_correct = 0
                for fname in EVAL_FIELDS:
                    field_total[fname] += 1
                    if _field_matches(fname, getattr(extracted, fname), gt_fields[fname]):
                        field_correct[fname] += 1
                        doc_correct += 1

                for expected_code in expected_val_codes:
                    expected_val_checks += 1
                    if expected_code in found_codes:
                        caught_val_checks += 1

                per_doc_rows.append(
                    {
                        "filename": filename,
                        "category": item["category"],
                        "status": "needs_review" if needs_review else "completed",
                        "duration_s": round(elapsed, 3),
                        "field_acc": f"{doc_correct}/{len(EVAL_FIELDS)}",
                        "validation_codes": found_codes,
                    }
                )
            except Exception as exc:
                elapsed = time.perf_counter() - t0
                durations.append(elapsed)
                per_doc_rows.append(
                    {
                        "filename": filename,
                        "category": item["category"],
                        "status": f"ERROR:{type(exc).__name__}: {exc}",
                        "duration_s": round(elapsed, 3),
                        "field_acc": "0/7",
                        "validation_codes": [],
                    }
                )
    finally:
        db.close()
        transaction.rollback()
        connection.close()

    total_fields = sum(field_total.values())
    total_correct = sum(field_correct.values())
    overall_acc = (total_correct / total_fields * 100.0) if total_fields else 0.0

    avg_time = sum(durations) / len(durations) if durations else 0.0
    min_time = min(durations) if durations else 0.0
    max_time = max(durations) if durations else 0.0

    success_rate = (
        (valid_docs_succeeded / valid_docs_count * 100.0) if valid_docs_count else 0.0
    )
    failure_catch_rate = (
        (corrupted_docs_caught / corrupted_docs_count * 100.0)
        if corrupted_docs_count
        else 0.0
    )
    val_catch_rate = (
        (caught_val_checks / expected_val_checks * 100.0)
        if expected_val_checks
        else 0.0
    )

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    lines = [
        "# Evaluation Report — AI-Powered Document Intelligence System",
        "",
        f"**Run Timestamp:** {now_utc}  ",
        f"**Dataset:** 15 labeled documents (`eval/dataset/` + `eval/ground_truth.json`)",
        "",
        "## Summary Metrics (Measured)",
        "",
        "| Metric | Measured Value |",
        "| :--- | :--- |",
        f"| Overall Field Extraction Accuracy | **{overall_acc:.2f}%** ({total_correct}/{total_fields} fields) |",
        f"| Valid Document Processing Success Rate | **{success_rate:.2f}%** ({valid_docs_succeeded}/{valid_docs_count}) |",
        f"| Corrupted File Failure Handling Rate | **{failure_catch_rate:.2f}%** ({corrupted_docs_caught}/{corrupted_docs_count} caught as `CORRUPTED_FILE`) |",
        f"| Intentional Validation / Cross-Check Catch Rate | **{val_catch_rate:.2f}%** ({caught_val_checks}/{expected_val_checks}) |",
        f"| Average Processing Time / Document | **{avg_time:.3f} s** |",
        f"| Min / Max Processing Time | **{min_time:.3f} s** / **{max_time:.3f} s** |",
        "",
        "## Per-Field Extraction Accuracy",
        "",
        "| Field | Correct | Total | Accuracy |",
        "| :--- | ---: | ---: | ---: |",
    ]
    for fname in EVAL_FIELDS:
        c = field_correct[fname]
        t = field_total[fname]
        pct = (c / t * 100.0) if t else 0.0
        lines.append(f"| `{fname}` | {c} | {t} | {pct:.2f}% |")

    lines.extend(
        [
            "",
            "## Per-Document Breakdown",
            "",
            "| Filename | Category | Outcome | Time (s) | Field Match | Validation Flags |",
            "| :--- | :--- | :--- | ---: | ---: | :--- |",
        ]
    )
    for row in per_doc_rows:
        flags = ", ".join(row["validation_codes"]) if row["validation_codes"] else "—"
        lines.append(
            f"| `{row['filename']}` | {row['category']} | `{row['status']}` | {row['duration_s']:.3f} | {row['field_acc']} | {flags} |"
        )

    report_text = "\n".join(lines) + "\n"
    REPORT_PATH.write_text(report_text, encoding="utf-8")
    print(report_text)


if __name__ == "__main__":
    main()
