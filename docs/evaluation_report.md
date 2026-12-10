# Evaluation Report — AI-Powered Document Intelligence System

**Run Timestamp:** 2026-12-10 21:37:42 UTC  
**Dataset:** 15 labeled documents (`eval/dataset/` + `eval/ground_truth.json`)

## Summary Metrics (Measured)

| Metric | Measured Value |
| :--- | :--- |
| Overall Field Extraction Accuracy | **98.90%** (90/91 fields) |
| Valid Document Processing Success Rate | **100.00%** (13/13) |
| Corrupted File Failure Handling Rate | **100.00%** (2/2 caught as `CORRUPTED_FILE`) |
| Intentional Validation / Cross-Check Catch Rate | **100.00%** (3/3) |
| Average Processing Time / Document | **2.286 s** |
| Min / Max Processing Time | **0.001 s** / **5.210 s** |

## Per-Field Extraction Accuracy

| Field | Correct | Total | Accuracy |
| :--- | ---: | ---: | ---: |
| `invoice_number` | 13 | 13 | 100.00% |
| `invoice_date` | 13 | 13 | 100.00% |
| `supplier_name` | 13 | 13 | 100.00% |
| `subtotal` | 13 | 13 | 100.00% |
| `tax` | 13 | 13 | 100.00% |
| `total` | 12 | 13 | 92.31% |
| `currency` | 13 | 13 | 100.00% |

## Per-Document Breakdown

| Filename | Category | Outcome | Time (s) | Field Match | Validation Flags |
| :--- | :--- | :--- | ---: | ---: | :--- |
| `inv_pdf_01.pdf` | digital_pdf | `completed` | 2.592 | 7/7 | — |
| `inv_pdf_02.pdf` | digital_pdf | `completed` | 4.352 | 7/7 | — |
| `inv_pdf_03.pdf` | digital_pdf | `completed` | 1.739 | 7/7 | — |
| `inv_pdf_04.pdf` | digital_pdf | `needs_review` | 1.269 | 7/7 | TOTAL_MATH_MISMATCH |
| `inv_pdf_05.pdf` | digital_pdf | `completed` | 1.417 | 7/7 | — |
| `inv_scan_01.png` | scanned_png | `completed` | 4.076 | 7/7 | — |
| `inv_scan_02.png` | scanned_png | `needs_review` | 3.797 | 6/7 | MISSING_REQUIRED_FIELD |
| `inv_scan_03.png` | scanned_png | `completed` | 5.210 | 7/7 | — |
| `inv_scan_04.png` | scanned_png | `completed` | 3.190 | 7/7 | — |
| `ledger_01.xlsx` | spreadsheet | `completed` | 1.652 | 7/7 | — |
| `ledger_02.xlsx` | spreadsheet | `needs_review` | 1.412 | 7/7 | CROSS_VERIFICATION_MISMATCH, DUPLICATE_INVOICE |
| `ledger_01.csv` | spreadsheet | `completed` | 0.936 | 7/7 | — |
| `ledger_02.csv` | spreadsheet | `needs_review` | 2.638 | 7/7 | CROSS_VERIFICATION_MISMATCH, DUPLICATE_INVOICE |
| `corrupted_invoice.pdf` | corrupted | `CAUGHT:CORRUPTED_FILE` | 0.006 | N/A | — |
| `corrupted_scan.png` | corrupted | `CAUGHT:CORRUPTED_FILE` | 0.001 | N/A | — |
