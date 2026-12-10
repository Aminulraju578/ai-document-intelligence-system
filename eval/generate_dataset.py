from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pymupdf
from PIL import Image, ImageDraw

ROOT_DIR = Path(__file__).resolve().parents[1]
EVAL_DIR = ROOT_DIR / "eval"
DATASET_DIR = EVAL_DIR / "dataset"
SAMPLE_DIR = ROOT_DIR / "sample_data"
GROUND_TRUTH_PATH = EVAL_DIR / "ground_truth.json"


def _create_digital_pdf(path: Path, inv: dict[str, Any]) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    lines = [
        f"INVOICE #{inv['invoice_number']}",
        f"Invoice Date: {inv['invoice_date']}",
        f"Supplier: {inv['supplier_name']}",
        f"Bill To: {inv['customer_name']}",
        f"Currency: {inv['currency']}",
        "",
        "Line Items:",
    ]
    for idx, li in enumerate(inv["line_items"], start=1):
        lines.append(
            f"  {idx}. {li['description']} | Qty: {li['quantity']} | Unit: {li['unit_price']:.2f} | Total: {li['line_total']:.2f}"
        )
    lines.extend(
        [
            "",
            f"Subtotal: {inv['subtotal']:.2f} {inv['currency']}",
            f"Tax: {inv['tax']:.2f} {inv['currency']}",
            f"Grand Total: {inv['total']:.2f} {inv['currency']}",
        ]
    )
    page.insert_text((56, 64), "\n".join(lines), fontsize=12)
    doc.save(path)
    doc.close()


def _create_scanned_png(path: Path, inv: dict[str, Any], angle: float, seed: int) -> None:
    img = Image.new("RGB", (1250, 820), "white")
    draw = ImageDraw.Draw(img)
    lines = [
        f"INVOICE: {inv['invoice_number']}",
        f"DATE: {inv['invoice_date']}",
        f"SUPPLIER: {inv['supplier_name']}",
        f"CUSTOMER: {inv['customer_name']}",
        f"CURRENCY: {inv['currency']}",
        "",
    ]
    for idx, li in enumerate(inv["line_items"], start=1):
        lines.append(
            f"{idx}. {li['description']}  QTY {li['quantity']} x {li['unit_price']:.2f} = {li['line_total']:.2f}"
        )
    lines.extend(
        [
            "",
            f"SUBTOTAL: {inv['subtotal']:.2f} {inv['currency']}",
            f"TAX: {inv['tax']:.2f} {inv['currency']}",
            f"TOTAL DUE: {inv['total']:.2f} {inv['currency']}",
        ]
    )
    draw.text((70, 65), "\n".join(lines), fill="black", font_size=28, spacing=12)

    rng = np.random.default_rng(seed)
    noise = rng.integers(-10, 11, (820, 1250, 3))
    arr = np.clip(np.array(img, dtype=np.int16) + noise, 0, 255).astype(np.uint8)
    rotated = Image.fromarray(arr).rotate(angle, fillcolor="white")
    rotated.save(path)


def _create_multisheet_xlsx(path: Path, inv: dict[str, Any]) -> None:
    header_df = pd.DataFrame(
        [
            {
                "invoice_number": inv["invoice_number"],
                "invoice_date": inv["invoice_date"],
                "supplier_name": inv["supplier_name"],
                "customer_name": inv["customer_name"],
                "subtotal": inv["subtotal"],
                "tax": inv["tax"],
                "total": inv["total"],
                "currency": inv["currency"],
            }
        ]
    )
    items_df = pd.DataFrame(
        [
            {
                "invoice_number": inv["invoice_number"],
                "description": li["description"],
                "quantity": li["quantity"],
                "unit_price": li["unit_price"],
                "line_total": li["line_total"],
            }
            for li in inv["line_items"]
        ]
    )
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        header_df.to_excel(writer, sheet_name="Invoices", index=False)
        items_df.to_excel(writer, sheet_name="LineItems", index=False)


def _create_csv(path: Path, inv: dict[str, Any]) -> None:
    rows = [
        {
            "invoice_number": inv["invoice_number"],
            "invoice_date": inv["invoice_date"],
            "supplier_name": inv["supplier_name"],
            "customer_name": inv["customer_name"],
            "description": li["description"],
            "quantity": li["quantity"],
            "unit_price": li["unit_price"],
            "line_total": li["line_total"],
            "subtotal": inv["subtotal"],
            "tax": inv["tax"],
            "total": inv["total"],
            "currency": inv["currency"],
        }
        for li in inv["line_items"]
    ]
    pd.DataFrame(rows).to_csv(path, index=False)


def main() -> None:
    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)

    for keep_file in (EVAL_DIR / ".gitkeep", SAMPLE_DIR / ".gitkeep"):
        if keep_file.exists():
            keep_file.unlink()

    digital_pdfs = [
        {
            "filename": "inv_pdf_01.pdf",
            "invoice_number": "INV-2026-5001",
            "invoice_date": "2026-01-12",
            "supplier_name": "Northstar Cloud Services",
            "customer_name": "Meridian Retail Group",
            "subtotal": 1000.00,
            "tax": 100.00,
            "total": 1100.00,
            "currency": "USD",
            "line_items": [
                {"description": "Managed Kubernetes Cluster", "quantity": 2, "unit_price": 400.0, "line_total": 800.0},
                {"description": "Object Storage 5TB", "quantity": 2, "unit_price": 100.0, "line_total": 200.0},
            ],
            "expected_validation_codes": [],
        },
        {
            "filename": "inv_pdf_02.pdf",
            "invoice_number": "INV-2026-5002",
            "invoice_date": "2026-01-18",
            "supplier_name": "EuroFreight Logistics GmbH",
            "customer_name": "Meridian Retail Group",
            "subtotal": 850.00,
            "tax": 161.50,
            "total": 1011.50,
            "currency": "EUR",
            "line_items": [
                {"description": "Hamburg-Rotterdam Container", "quantity": 1, "unit_price": 650.0, "line_total": 650.0},
                {"description": "Customs Clearance Fee", "quantity": 1, "unit_price": 200.0, "line_total": 200.0},
            ],
            "expected_validation_codes": [],
        },
        {
            "filename": "inv_pdf_03.pdf",
            "invoice_number": "INV-2026-5003",
            "invoice_date": "2026-01-25",
            "supplier_name": "Thames Legal Advisory LLP",
            "customer_name": "Meridian Retail Group",
            "subtotal": 1200.00,
            "tax": 240.00,
            "total": 1440.00,
            "currency": "GBP",
            "line_items": [
                {"description": "Contract Review Retainer", "quantity": 4, "unit_price": 300.0, "line_total": 1200.0},
            ],
            "expected_validation_codes": [],
        },
        {
            "filename": "inv_pdf_04.pdf",
            "invoice_number": "INV-2026-5004",
            "invoice_date": "2026-02-02",
            "supplier_name": "Apex Hardware Supply",
            "customer_name": "Meridian Retail Group",
            "subtotal": 400.00,
            "tax": 40.00,
            "total": 455.00,  # Intentional math mismatch (400 + 40 != 455)
            "currency": "USD",
            "line_items": [
                {"description": "Barcode Scanners", "quantity": 4, "unit_price": 100.0, "line_total": 400.0},
            ],
            "expected_validation_codes": ["TOTAL_MATH_MISMATCH"],
        },
        {
            "filename": "inv_pdf_05.pdf",
            "invoice_number": "INV-2026-5005",
            "invoice_date": "2026-02-05",
            "supplier_name": "Summit Energy Partners",
            "customer_name": "Meridian Retail Group",
            "subtotal": 1150.00,
            "tax": 100.00,
            "total": 1250.00,
            "currency": "USD",
            "line_items": [
                {"description": "Commercial Power Supply", "quantity": 1, "unit_price": 1150.0, "line_total": 1150.0},
            ],
            "expected_validation_codes": [],
        },
    ]

    scanned_pngs = [
        {
            "filename": "inv_scan_01.png",
            "invoice_number": "INV-2026-6001",
            "invoice_date": "2026-02-07",
            "supplier_name": "Metro Office Print",
            "customer_name": "Meridian Retail Group",
            "subtotal": 250.00,
            "tax": 25.00,
            "total": 275.00,
            "currency": "USD",
            "line_items": [
                {"description": "Thermal Receipt Rolls", "quantity": 10, "unit_price": 25.0, "line_total": 250.0},
            ],
            "angle": 2.4,
            "seed": 11,
            "expected_validation_codes": [],
        },
        {
            "filename": "inv_scan_02.png",
            "invoice_number": "INV-2026-6002",
            "invoice_date": "2026-02-10",
            "supplier_name": "BlueWave Packaging",
            "customer_name": "Meridian Retail Group",
            "subtotal": 600.00,
            "tax": 48.00,
            "total": 648.00,
            "currency": "USD",
            "line_items": [
                {"description": "Corrugated Boxes", "quantity": 200, "unit_price": 3.0, "line_total": 600.0},
            ],
            "angle": -2.7,
            "seed": 22,
            "expected_validation_codes": [],
        },
        {
            "filename": "inv_scan_03.png",
            "invoice_number": "INV-2026-6003",
            "invoice_date": "2026-02-12",
            "supplier_name": "Harbor Security Co",
            "customer_name": "Meridian Retail Group",
            "subtotal": 320.00,
            "tax": 32.00,
            "total": 352.00,
            "currency": "USD",
            "line_items": [
                {"description": "Site Monitoring Monthly", "quantity": 1, "unit_price": 320.0, "line_total": 320.0},
            ],
            "angle": 3.0,
            "seed": 33,
            "expected_validation_codes": [],
        },
        {
            "filename": "inv_scan_04.png",
            "invoice_number": "INV-2026-6004",
            "invoice_date": "2026-02-14",
            "supplier_name": "Delta Courier Services",
            "customer_name": "Meridian Retail Group",
            "subtotal": 800.00,
            "tax": 80.00,
            "total": 880.00,
            "currency": "USD",
            "line_items": [
                {"description": "Express Freight Batch", "quantity": 8, "unit_price": 100.0, "line_total": 800.0},
            ],
            "angle": -1.8,
            "seed": 44,
            "expected_validation_codes": [],
        },
    ]

    spreadsheets = [
        {
            "filename": "ledger_01.xlsx",
            "file_type": "xlsx",
            "invoice_number": "INV-2026-7001",
            "invoice_date": "2026-02-16",
            "supplier_name": "Vertex Cloud Ops",
            "customer_name": "Meridian Retail Group",
            "subtotal": 500.00,
            "tax": 50.00,
            "total": 550.00,
            "currency": "USD",
            "line_items": [
                {"description": "Database Hosting", "quantity": 2, "unit_price": 250.0, "line_total": 500.0},
            ],
            "expected_validation_codes": [],
        },
        {
            "filename": "ledger_02.xlsx",
            "file_type": "xlsx",
            "invoice_number": "INV-2026-5005",  # Cross-check vs inv_pdf_05.pdf (1250 vs 1300)
            "invoice_date": "2026-02-05",
            "supplier_name": "Summit Energy Partners",
            "customer_name": "Meridian Retail Group",
            "subtotal": 1200.00,
            "tax": 100.00,
            "total": 1300.00,
            "currency": "USD",
            "line_items": [
                {"description": "Commercial Power Supply", "quantity": 1, "unit_price": 1200.0, "line_total": 1200.0},
            ],
            "expected_validation_codes": ["CROSS_VERIFICATION_MISMATCH"],
        },
        {
            "filename": "ledger_01.csv",
            "file_type": "csv",
            "invoice_number": "INV-2026-8001",
            "invoice_date": "2026-02-18",
            "supplier_name": "Crescent Telecom",
            "customer_name": "Meridian Retail Group",
            "subtotal": 150.00,
            "tax": 15.00,
            "total": 165.00,
            "currency": "USD",
            "line_items": [
                {"description": "Fiber Uplink", "quantity": 1, "unit_price": 150.0, "line_total": 150.0},
            ],
            "expected_validation_codes": [],
        },
        {
            "filename": "ledger_02.csv",
            "file_type": "csv",
            "invoice_number": "INV-2026-6004",  # Cross-check vs inv_scan_04.png (880 vs 910)
            "invoice_date": "2026-02-14",
            "supplier_name": "Delta Courier Services",
            "customer_name": "Meridian Retail Group",
            "subtotal": 830.00,
            "tax": 80.00,
            "total": 910.00,
            "currency": "USD",
            "line_items": [
                {"description": "Express Freight Batch", "quantity": 8, "unit_price": 103.75, "line_total": 830.0},
            ],
            "expected_validation_codes": ["CROSS_VERIFICATION_MISMATCH"],
        },
    ]

    ground_truth: list[dict[str, Any]] = []

    for inv in digital_pdfs:
        out_path = DATASET_DIR / inv["filename"]
        _create_digital_pdf(out_path, inv)
        ground_truth.append(
            {
                "filename": inv["filename"],
                "file_type": "pdf",
                "category": "digital_pdf",
                "expect_failure": False,
                "expected_error_code": None,
                "expected_validation_codes": inv["expected_validation_codes"],
                "fields": {
                    "invoice_number": inv["invoice_number"],
                    "invoice_date": inv["invoice_date"],
                    "supplier_name": inv["supplier_name"],
                    "subtotal": inv["subtotal"],
                    "tax": inv["tax"],
                    "total": inv["total"],
                    "currency": inv["currency"],
                },
            }
        )

    for inv in scanned_pngs:
        out_path = DATASET_DIR / inv["filename"]
        _create_scanned_png(out_path, inv, angle=inv["angle"], seed=inv["seed"])
        ground_truth.append(
            {
                "filename": inv["filename"],
                "file_type": "png",
                "category": "scanned_png",
                "expect_failure": False,
                "expected_error_code": None,
                "expected_validation_codes": inv["expected_validation_codes"],
                "fields": {
                    "invoice_number": inv["invoice_number"],
                    "invoice_date": inv["invoice_date"],
                    "supplier_name": inv["supplier_name"],
                    "subtotal": inv["subtotal"],
                    "tax": inv["tax"],
                    "total": inv["total"],
                    "currency": inv["currency"],
                },
            }
        )

    for inv in spreadsheets:
        out_path = DATASET_DIR / inv["filename"]
        if inv["file_type"] == "xlsx":
            _create_multisheet_xlsx(out_path, inv)
        else:
            _create_csv(out_path, inv)
        ground_truth.append(
            {
                "filename": inv["filename"],
                "file_type": inv["file_type"],
                "category": "spreadsheet",
                "expect_failure": False,
                "expected_error_code": None,
                "expected_validation_codes": inv["expected_validation_codes"],
                "fields": {
                    "invoice_number": inv["invoice_number"],
                    "invoice_date": inv["invoice_date"],
                    "supplier_name": inv["supplier_name"],
                    "subtotal": inv["subtotal"],
                    "tax": inv["tax"],
                    "total": inv["total"],
                    "currency": inv["currency"],
                },
            }
        )

    corrupted_specs = [
        ("corrupted_invoice.pdf", "pdf", b"%PDF-1.4\n%%corrupted-truncated-binary-payload\x00\xff"),
        ("corrupted_scan.png", "png", b"\x89PNG\r\n\x1a\nCORRUPTED_TRUNCATED_PNG_STREAM"),
    ]
    for fname, ftype, payload in corrupted_specs:
        (DATASET_DIR / fname).write_bytes(payload)
        ground_truth.append(
            {
                "filename": fname,
                "file_type": ftype,
                "category": "corrupted",
                "expect_failure": True,
                "expected_error_code": "CORRUPTED_FILE",
                "expected_validation_codes": [],
                "fields": None,
            }
        )

    GROUND_TRUTH_PATH.write_text(json.dumps(ground_truth, indent=2), encoding="utf-8")

    # Populate sample_data/ with 4 representative fixtures for manual testing
    for sample_name in ("inv_pdf_01.pdf", "inv_scan_01.png", "ledger_01.xlsx", "ledger_01.csv"):
        shutil.copy2(DATASET_DIR / sample_name, SAMPLE_DIR / sample_name)

    print(f"Generated {len(ground_truth)} labeled files in {DATASET_DIR} and ground truth at {GROUND_TRUTH_PATH}.")


if __name__ == "__main__":
    main()
