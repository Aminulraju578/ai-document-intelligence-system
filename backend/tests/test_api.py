from __future__ import annotations

import uuid
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.routes import documents as documents_route
from app.core.config import settings
from app.db.models import Document, ExtractedInvoice, LineItem, ValidationErrorRecord
from app.db.session import get_db
from app.main import app


@pytest.fixture()
def api_client(db_session: Session) -> TestClient:
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def test_health_endpoint(api_client: TestClient) -> None:
    res = api_client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] == "up"
    assert body["redis"] == "up"


def test_documents_auth_enforced(api_client: TestClient) -> None:
    unauth = api_client.get("/api/documents")
    assert unauth.status_code == 401

    auth = api_client.get(
        "/api/documents", headers={"X-API-Key": settings.API_SECRET_KEY}
    )
    assert auth.status_code == 200
    assert isinstance(auth.json(), list)


def test_upload_rejects_spoofed_pdf(api_client: TestClient) -> None:
    res = api_client.post(
        "/api/documents/upload",
        headers={"X-API-Key": settings.API_SECRET_KEY},
        files=[("files", ("spoofed.pdf", b"not-actually-a-pdf", "application/pdf"))],
    )
    assert res.status_code == 200
    body = res.json()
    assert body["uploaded"] == []
    assert len(body["rejected"]) == 1
    assert body["rejected"][0]["filename"] == "spoofed.pdf"


def test_correct_document_revalidates_and_clears_needs_review(
    api_client: TestClient, db_session: Session
) -> None:
    doc = Document(
        filename=f"{uuid.uuid4().hex}.pdf",
        original_filename="needs_fix.pdf",
        file_type="pdf",
        file_size_bytes=2048,
        sha256_hash="b" * 64,
        status="needs_review",
        needs_review=True,
    )
    db_session.add(doc)
    db_session.flush()

    inv = ExtractedInvoice(
        document_id=doc.id,
        invoice_number="INV-FIX-01",
        supplier_name="Fixable Supplier",
        subtotal=Decimal("100.00"),
        tax=Decimal("10.00"),
        total=Decimal("125.00"),  # Wrong total
        currency="USD",
        raw_json={},
    )
    db_session.add(inv)
    db_session.flush()

    db_session.add(
        LineItem(
            invoice_id=inv.id,
            line_index=0,
            description="Service",
            quantity=Decimal("1"),
            unit_price=Decimal("100.00"),
            line_total=Decimal("100.00"),
        )
    )
    db_session.add(
        ValidationErrorRecord(
            document_id=doc.id,
            rule_code="TOTAL_MATH_MISMATCH",
            severity="error",
            field_name="total",
            message="subtotal + tax != total",
        )
    )
    db_session.commit()

    res = api_client.patch(
        f"/api/documents/{doc.id}/correct",
        headers={"X-API-Key": settings.API_SECRET_KEY},
        json={"total": "110.00"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["needs_review"] is False
    assert body["status"] == "completed"
    assert body["validation_errors"] == []
    assert body["extracted_invoice"]["is_manually_corrected"] is True
    assert Decimal(body["extracted_invoice"]["total"]) == Decimal("110.00")


def test_reprocess_resets_status_and_enqueues_celery(
    api_client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored_name = f"{uuid.uuid4().hex}.pdf"
    stored_file: Path = settings.upload_path / stored_name
    stored_file.write_bytes(b"%PDF-1.4\n%test")

    doc = Document(
        filename=stored_name,
        original_filename="failed_job.pdf",
        file_type="pdf",
        file_size_bytes=16,
        sha256_hash="c" * 64,
        status="failed",
        needs_review=True,
        error_message="[OCR_FAILED] Transient error",
    )
    db_session.add(doc)
    db_session.commit()

    mock_delay = MagicMock()
    monkeypatch.setattr(documents_route.process_document_task, "delay", mock_delay)

    res = api_client.post(
        f"/api/documents/{doc.id}/reprocess",
        headers={"X-API-Key": settings.API_SECRET_KEY},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "pending"
    assert body["error_message"] is None
    mock_delay.assert_called_once_with(str(doc.id))
