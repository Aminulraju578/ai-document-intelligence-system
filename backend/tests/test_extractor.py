from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services import extractor
from app.services.extractor import (
    ExtractedInvoiceSchema,
    LineItemSchema,
    _chunk_text,
    _merge_extractions,
    extract_invoice_data,
)


class _FakeModels:
    def __init__(self, payload_json: str) -> None:
        self._payload_json = payload_json
        self.calls: list[dict] = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(text=self._payload_json)


def test_extract_invoice_data_valid_json(monkeypatch: pytest.MonkeyPatch) -> None:
    expected = ExtractedInvoiceSchema(
        invoice_number="INV-2026-001",
        invoice_date="2026-02-10",
        supplier_name="Acme Supplies Ltd",
        customer_name="Contoso Inc",
        subtotal=200.0,
        tax=20.0,
        total=220.0,
        currency="USD",
        line_items=[
            LineItemSchema(
                description="Cloud Hosting",
                quantity=2.0,
                unit_price=100.0,
                line_total=200.0,
            )
        ],
        confidence_notes={},
    )
    fake_client = SimpleNamespace(models=_FakeModels(expected.model_dump_json()))
    monkeypatch.setattr(extractor, "get_genai_client", lambda: fake_client)

    result = extract_invoice_data("INVOICE INV-2026-001 Total 220.00 USD")
    assert result.invoice_number == "INV-2026-001"
    assert result.total == 220.0
    assert result.currency == "USD"
    assert len(result.line_items) == 1
    assert result.line_items[0].description == "Cloud Hosting"
    assert "<document_content>" in fake_client.models.calls[0]["contents"]


def test_extract_invoice_data_preserves_nulls_and_confidence_notes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    partial = ExtractedInvoiceSchema(
        invoice_number="INV-88",
        invoice_date=None,
        supplier_name="BlurScan Co",
        customer_name=None,
        subtotal=None,
        tax=None,
        total=95.0,
        currency="USD",
        line_items=[],
        confidence_notes={
            "invoice_date": "Date region smudged and illegible",
            "tax": "Not stated on receipt",
        },
    )
    fake_client = SimpleNamespace(models=_FakeModels(partial.model_dump_json()))
    monkeypatch.setattr(extractor, "get_genai_client", lambda: fake_client)

    result = extract_invoice_data("Receipt #INV-88 BlurScan Co 95.00 USD")
    assert result.invoice_date is None
    assert result.subtotal is None
    assert result.tax is None
    assert result.confidence_notes["invoice_date"] == "Date region smudged and illegible"
    assert result.confidence_notes["tax"] == "Not stated on receipt"


def test_chunk_text_and_merge_extractions() -> None:
    page1 = "--- Page 1 ---\n" + ("Line A\n" * 100)
    page2 = "--- Page 2 ---\n" + ("Line B\n" * 100)
    combined = f"{page1}\n\n{page2}"

    chunks = _chunk_text(combined, max_chars=900)
    assert len(chunks) == 2
    assert chunks[0].startswith("--- Page 1 ---")
    assert chunks[1].startswith("--- Page 2 ---")

    c1 = ExtractedInvoiceSchema(
        invoice_number="INV-MULTI-1",
        supplier_name="Global Freight",
        currency="USD",
        line_items=[
            LineItemSchema(description="Freight", quantity=1.0, unit_price=100.0, line_total=100.0)
        ],
        confidence_notes={"total": "Summary on last page"},
    )
    c2 = ExtractedInvoiceSchema(
        invoice_number="INV-WRONG-OVERWRITE",
        subtotal=150.0,
        tax=15.0,
        total=165.0,
        line_items=[
            LineItemSchema(description="Freight", quantity=1.0, unit_price=100.0, line_total=100.0),
            LineItemSchema(description="Handling", quantity=1.0, unit_price=50.0, line_total=50.0),
        ],
        confidence_notes={"customer_name": "Missing on page 2"},
    )

    merged = _merge_extractions([c1, c2])
    assert merged.invoice_number == "INV-MULTI-1"
    assert merged.supplier_name == "Global Freight"
    assert merged.subtotal == 150.0
    assert merged.tax == 15.0
    assert merged.total == 165.0
    assert len(merged.line_items) == 2
    assert set(merged.confidence_notes.keys()) == {"total", "customer_name"}
