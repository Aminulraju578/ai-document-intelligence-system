from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pymupdf
import pytest
from PIL import Image, ImageDraw

from app.services.ingestion import DocumentProcessingError, ingest_document


def test_digital_pdf_ingestion(tmp_path: Path) -> None:
    pdf_path = tmp_path / "digital_invoice.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text(
        (72, 72),
        "INVOICE INV-2026-1001\nSupplier: Northwind Traders\nSubtotal: 500.00 USD\nTax: 50.00 USD\nTotal: 550.00 USD",
    )
    p2 = doc.new_page()
    p2.insert_text(
        (72, 72),
        "Page 2 Line Items:\n1. Enterprise License Qty 5 x 100.00 = 500.00 USD",
    )
    doc.save(pdf_path)
    doc.close()

    result = ingest_document(pdf_path, "pdf")
    assert result.file_type == "pdf"
    assert result.page_count == 2
    assert all(p.method == "digital_pdf" for p in result.pages)
    assert "INV-2026-1001" in result.raw_text
    assert "Enterprise License" in result.raw_text


def test_noisy_skewed_png_ocr(tmp_path: Path) -> None:
    img = Image.new("RGB", (950, 320), "white")
    draw = ImageDraw.Draw(img)
    draw.text(
        (55, 80),
        "INVOICE 77812\nSUPPLIER: ACME CORP\nTOTAL: 450.00 USD",
        fill="black",
        font_size=34,
    )
    rng = np.random.default_rng(7)
    arr = np.clip(
        np.array(img, dtype=np.int16) + rng.integers(-10, 11, (320, 950, 3)),
        0,
        255,
    ).astype(np.uint8)
    noisy_rotated = Image.fromarray(arr).rotate(3.2, fillcolor="white")
    png_path = tmp_path / "scanned_invoice.png"
    noisy_rotated.save(png_path)

    result = ingest_document(png_path, "png")
    assert result.file_type == "png"
    assert result.page_count == 1
    assert result.pages[0].method == "ocr"
    upper_text = result.raw_text.upper()
    assert "INVOICE" in upper_text
    assert "450" in upper_text


def test_multisheet_xlsx_and_csv(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "ledger.xlsx"
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        pd.DataFrame(
            [{"invoice_number": "INV-10", "supplier": "Alpha", "total": 120.0}]
        ).to_excel(writer, sheet_name="Summary", index=False)
        pd.DataFrame(
            [{"invoice_number": "INV-10", "description": "Consulting", "line_total": 120.0}]
        ).to_excel(writer, sheet_name="Details", index=False)

    xlsx_res = ingest_document(xlsx_path, "xlsx")
    assert xlsx_res.file_type == "xlsx"
    assert xlsx_res.page_count == 2
    assert len(xlsx_res.spreadsheet_rows) == 2
    assert {row["_sheet"] for row in xlsx_res.spreadsheet_rows} == {"Summary", "Details"}

    csv_path = tmp_path / "ledger.csv"
    csv_path.write_text("invoice_number;total;currency\nINV-11;315.50;EUR\n", encoding="utf-8")
    csv_res = ingest_document(csv_path, "csv")
    assert csv_res.file_type == "csv"
    assert csv_res.page_count == 1
    assert len(csv_res.spreadsheet_rows) == 1
    assert csv_res.spreadsheet_rows[0]["invoice_number"] == "INV-11"
    assert csv_res.spreadsheet_rows[0]["currency"] == "EUR"


def test_corrupted_files_raise_processing_error(tmp_path: Path) -> None:
    bad_pdf = tmp_path / "corrupted.pdf"
    bad_pdf.write_bytes(b"not-a-pdf")
    with pytest.raises(DocumentProcessingError) as pdf_exc:
        ingest_document(bad_pdf, "pdf")
    assert pdf_exc.value.error_code == "CORRUPTED_FILE"

    bad_png = tmp_path / "corrupted.png"
    bad_png.write_bytes(b"bad-img")
    with pytest.raises(DocumentProcessingError) as img_exc:
        ingest_document(bad_png, "png")
    assert img_exc.value.error_code == "CORRUPTED_FILE"
