# Automated Test Results

## Backend Pytest Suite

**Command Run (from `backend/`):**
```powershell
.\.venv\Scripts\pytest.exe -v
```

**Environment:** Python `3.13.14`, `pytest-9.2.0`, PostgreSQL 16 (`pgvector`), Redis 7, Tesseract OCR (`pytesseract`), OpenCV, PyMuPDF (`pymupdf`), pandas/openpyxl.

**Actual Observed Output:**
```text
============================= test session starts =============================
platform win32 -- Python 3.13.14, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\Acer\Downloads\care guide\backend\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\Users\Acer\Downloads\care guide\backend
plugins: anyio-4.16.0
collecting ... 
collected 17 items

tests/test_api.py::test_health_endpoint PASSED                           [  5%]
tests/test_api.py::test_documents_auth_enforced PASSED                   [ 11%]
tests/test_api.py::test_upload_rejects_spoofed_pdf PASSED                [ 17%]
tests/test_api.py::test_correct_document_revalidates_and_clears_needs_review PASSED [ 23%]
tests/test_api.py::test_reprocess_resets_status_and_enqueues_celery PASSED [ 29%]
tests/test_extractor.py::test_extract_invoice_data_valid_json PASSED     [ 35%]
tests/test_extractor.py::test_extract_invoice_data_preserves_nulls_and_confidence_notes PASSED [ 41%]
tests/test_extractor.py::test_chunk_text_and_merge_extractions PASSED    [ 47%]
tests/test_ingestion.py::test_digital_pdf_ingestion PASSED               [ 52%]
tests/test_ingestion.py::test_noisy_skewed_png_ocr PASSED                [ 58%]
tests/test_ingestion.py::test_multisheet_xlsx_and_csv PASSED             [ 64%]
tests/test_ingestion.py::test_corrupted_files_raise_processing_error PASSED [ 70%]
tests/test_validator.py::test_clean_invoice_passes PASSED                [ 76%]
tests/test_validator.py::test_missing_required_fields PASSED             [ 82%]
tests/test_validator.py::test_negative_total_flagged_as_invalid_numeric PASSED [ 88%]
tests/test_validator.py::test_line_item_and_total_math_mismatches PASSED [ 94%]
tests/test_validator.py::test_duplicate_and_cross_verification_mismatch PASSED [100%]

============================= 17 passed in 13.77s =============================
```

## Frontend Production Build

**Command Run (from `frontend/`):**
```powershell
npm run build
```

**Observed Output:** Next.js `15.5.29` compiled with 0 TypeScript/ESLint errors (`7/7` static & dynamic routes generated).
