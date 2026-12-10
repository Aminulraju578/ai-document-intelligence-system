from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy.orm import Session

from app.db.models import Document, ExtractedInvoice
from app.services.extractor import ExtractedInvoiceSchema, LineItemSchema
from app.services.validator import validate_invoice


def test_clean_invoice_passes(db_session: Session) -> None:
    doc_id = uuid.uuid4()
    invoice = ExtractedInvoiceSchema(
        invoice_number="INV-CLEAN-01",
        invoice_date="2026-03-01",
        supplier_name="Clean Vendor LLC",
        customer_name="Client Corp",
        subtotal=200.0,
        tax=20.0,
        total=220.0,
        currency="USD",
        line_items=[
            LineItemSchema(description="Item 1", quantity=2.0, unit_price=100.0, line_total=200.0)
        ],
    )
    needs_review, errors = validate_invoice(db_session, doc_id, invoice)
    assert needs_review is False
    assert errors == []


def test_missing_required_fields(db_session: Session) -> None:
    doc_id = uuid.uuid4()
    invoice = ExtractedInvoiceSchema(
        invoice_number=None,
        supplier_name="Vendor A",
        total=None,
        currency="USD",
    )
    needs_review, errors = validate_invoice(db_session, doc_id, invoice)
    assert needs_review is True
    missing_fields = {
        err["field_name"]
        for err in errors
        if err["rule_code"] == "MISSING_REQUIRED_FIELD"
    }
    assert missing_fields == {"invoice_number", "total"}


def test_negative_total_flagged_as_invalid_numeric(db_session: Session) -> None:
    doc_id = uuid.uuid4()
    invoice = ExtractedInvoiceSchema(
        invoice_number="INV-NEG-01",
        supplier_name="Vendor B",
        total=-45.0,
        currency="USD",
    )
    needs_review, errors = validate_invoice(db_session, doc_id, invoice)
    assert needs_review is True
    assert any(
        err["rule_code"] == "INVALID_NUMERIC" and err["field_name"] == "total"
        for err in errors
    )


def test_line_item_and_total_math_mismatches(db_session: Session) -> None:
    doc_id = uuid.uuid4()
    invoice = ExtractedInvoiceSchema(
        invoice_number="INV-MATH-01",
        supplier_name="Math Co",
        subtotal=100.0,
        tax=10.0,
        total=130.0,
        currency="USD",
        line_items=[
            LineItemSchema(description="Widget", quantity=2.0, unit_price=30.0, line_total=70.0)
        ],
    )
    needs_review, errors = validate_invoice(db_session, doc_id, invoice)
    assert needs_review is True
    codes = [err["rule_code"] for err in errors]
    assert codes.count("LINE_ITEM_MATH_MISMATCH") == 2
    assert "TOTAL_MATH_MISMATCH" in codes


def test_duplicate_and_cross_verification_mismatch(db_session: Session) -> None:
    existing_doc = Document(
        filename="existing.xlsx",
        original_filename="master_ledger.xlsx",
        file_type="xlsx",
        file_size_bytes=1024,
        sha256_hash="a" * 64,
        status="completed",
    )
    db_session.add(existing_doc)
    db_session.flush()

    existing_inv = ExtractedInvoice(
        document_id=existing_doc.id,
        invoice_number="INV-CROSS-77",
        supplier_name="Pacific Logistics",
        subtotal=Decimal("500.00"),
        tax=Decimal("50.00"),
        total=Decimal("550.00"),
        currency="USD",
        raw_json={},
    )
    db_session.add(existing_inv)
    db_session.flush()

    new_doc_id = uuid.uuid4()
    candidate = ExtractedInvoiceSchema(
        invoice_number="INV-CROSS-77",
        supplier_name="Pacific Logistics",
        subtotal=500.0,
        tax=50.0,
        total=600.0,  # Intentional mismatch vs Excel (550.00)
        currency="USD",
    )

    needs_review, errors = validate_invoice(db_session, new_doc_id, candidate)
    assert needs_review is True
    codes = {err["rule_code"] for err in errors}
    assert "DUPLICATE_INVOICE" in codes
    assert "CROSS_VERIFICATION_MISMATCH" in codes
