# Local IDE Setup, File Inventory & Improvement Review

> **Workspace:** `c:\Users\Acer\Downloads\care guide`  
> **Local Runtime Verified:** Python `3.13.14` (`backend/.venv`), Docker (`docintel_postgres` + `docintel_redis`), `tesseract.exe`, and `pdftoppm.exe` (Poppler) are installed.

---

## 1. Complete File Inventory (Current Repository)

| Path | Purpose | Status |
| :--- | :--- | :--- |
| `Ai Engineer Task 1.3.pdf` | Assignment specification (Tasks 1–7 & Deliverables) | Reference |
| `README.md` | Project overview, stack decisions, quick-start | Ready |
| `docker-compose.yml` | PostgreSQL 16 (`pgvector/pgvector:pg16`) + Redis 7 (`redis:7-alpine`) | Ready & Running |
| `.env.example` | Environment variable template | Ready |
| `.gitignore` | Ignores `.env*`, `backend/.venv/`, `__pycache__/`, `backend/uploads/`, `node_modules/`, `.next/` | Ready |
| `docs/architecture.md` | Mermaid system architecture diagram & initial SQL DDL | Needs sync with `models.py` |
| `docs/local_dev_and_review.md` | This file: local IDE run guide, inventory & review | Ready |
| `backend/requirements.txt` | Python dependencies (installed in `backend/.venv`) | Ready |
| `backend/app/__init__.py` | Backend package marker | Ready |
| `backend/app/core/__init__.py` | Core package marker | Ready |
| `backend/app/core/config.py` | `pydantic-settings` config (`Settings`, `settings`, `upload_path`, `allowed_origins_list`) | Ready |
| `backend/app/core/security.py` | `verify_api_key`, `limiter`, `SecurityHeadersMiddleware`, `validate_file_upload`, `safe_storage_path`, `compute_sha256` | Ready |
| `backend/app/db/__init__.py` | DB package marker | Ready |
| `backend/app/db/session.py` | SQLAlchemy `engine`, `SessionLocal`, `Base`, `get_db()` | Ready |
| `backend/app/db/models.py` | ORM models: `Document`, `ExtractedInvoice`, `LineItem`, `ValidationErrorRecord`, `ProcessingHistory`, `DocumentEmbedding` | Ready (single-invoice/doc) |
| `backend/app/db/init_db.py` | Idempotent `pgvector` extension, tables, GIN/HNSW indexes, and triggers | Ready & Verified |
| `backend/app/services/__init__.py` | Services package marker (pipelines not implemented yet) | Scaffold only |
| `backend/app/api/__init__.py` | API package marker | Scaffold only |
| `backend/app/api/routes/__init__.py` | Routes package marker (REST routes not implemented yet) | Scaffold only |
| `frontend/.gitkeep` | Placeholder for Next.js App Router + Tailwind CSS app | Not started |
| `eval/.gitkeep` | Placeholder for labeled evaluation dataset & benchmark scripts | Not started |
| `sample_data/.gitkeep` | Placeholder for sample PDF/image/Excel/CSV fixtures | Not started |

---

## 2. How to Run in Your Local IDE (VS Code / Cursor / PyCharm)

### Step 1: Select the Python Interpreter in Your IDE
Point your IDE Python interpreter to:
```text
c:\Users\Acer\Downloads\care guide\backend\.venv\Scripts\python.exe
```
*(In VS Code/Cursor: `Ctrl+Shift+P` -> `Python: Select Interpreter` -> choose `backend\.venv\Scripts\python.exe`.)*

### Step 2: Create Your Local `.env` File
From the repo root in PowerShell:
```powershell
Copy-Item .env.example .env
```
Then open `.env` and set real values for:
- `GEMINI_API_KEY=<your real Gemini API key>`
- `API_SECRET_KEY=<at least 32 random characters>`

### Step 3: Start PostgreSQL (`pgvector`) & Redis
```powershell
docker compose up -d
docker compose ps
```

### Step 4: Run / Re-verify the Existing Backend Foundation
```powershell
cd backend
.\.venv\Scripts\python.exe -m app.db.init_db
```
Quick config & security import check (from `backend/`):
```powershell
.\.venv\Scripts\python.exe -c "from app.core.config import settings; from app.core.security import validate_file_upload, compute_sha256; print('OK:', settings.GEMINI_MODEL, settings.upload_path)"
```

*(Note: Once `app/main.py` and `app/worker.py` are added in the next build steps, you will run `uvicorn app.main:app --reload --port 8000` and `celery -A app.worker.celery_app worker --loglevel=info --pool=solo` on Windows.)*

---

## 3. What Needs to Be Improved (Current Code + Missing Pieces)

### A. Improvements to Existing Foundation Files
1. **Sync `docs/architecture.md` with `backend/app/db/models.py`:**
   - `docs/architecture.md` currently lists `embeddings`, `search_tsv`, `source_page_or_sheet`, `status='queued'`, and `related_document_id` on `validation_errors`, while `models.py` / `init_db.py` implements `document_embeddings`, `search_vector`, `original_filename`, `needs_review`, `status='pending'`, and `confidence_notes`. Align `docs/architecture.md` so documentation matches the live database schema.
2. **Support Multi-Invoice Files (1,000-Page PDFs & Multi-Sheet Excel):**
   - `ExtractedInvoice.document_id` currently has `unique=True` (strictly 1 invoice per file). For multi-page PDFs or multi-sheet spreadsheets containing multiple invoices, remove `unique=True`, add `source_page_or_sheet`, and consider adding `related_document_id` (nullable FK to `documents.id`) on `ValidationErrorRecord` to link duplicate invoices and PDF-to-PDF / PDF-to-Excel cross-verification mismatches.
3. **Chunked Embeddings & Invoice-Level Keyword Search:**
   - `DocumentEmbedding.document_id` currently has `unique=True` (1 vector per document). Long PDFs (~1,000 pages) will truncate poorly into a single 768-dim vector; supporting multiple chunk rows (`chunk_index`, `chunk_text`, `embedding`) per document and indexing `extracted_invoices` fields (`invoice_number`, `supplier_name`, `customer_name`) will significantly improve hybrid search recall.
4. **Runtime Secret Strength & Startup Validation:**
   - `Settings.API_SECRET_KEY` and `Settings.GEMINI_API_KEY` currently default to `""` so `init_db` can run without `.env`. Add explicit startup validation in FastAPI lifespan (failing fast if `API_SECRET_KEY` is empty/short or `GEMINI_API_KEY` is missing in non-test environments).
5. **Stricter `.xlsx` & Corrupted File Verification:**
   - `validate_file_upload` checks `PK\x03\x04` magic bytes for `.xlsx`. The ingestion service should additionally inspect the ZIP structure (`[Content_Types].xml`) and wrap `PyMuPDF`/`openpyxl`/`xlrd`/`PIL` in clean error handlers so corrupted or password-protected files mark the document `failed` with a clear `error_message` and `ProcessingHistory` entry instead of crashing workers.
6. **Windows Celery Note:**
   - On Windows, Celery's default `prefork` pool is unsupported; document/use `--pool=solo` or `--pool=threads` for local Windows development.

### B. Core Features Remaining to Build (per `Ai Engineer Task 1.3.pdf`)
1. **FastAPI App & Endpoints (`backend/app/main.py`, `backend/app/api/routes/`):**
   - `GET /health`, `POST /documents/upload` (multi-file), `GET /documents` (status/filtering), `GET /documents/{id}` (details + history + validation errors), `GET /search` (keyword `tsvector` + semantic `pgvector` hybrid), `PATCH /invoices/{id}` (manual corrections + audit log + re-validation), `POST /documents/{id}/reprocess`.
2. **Celery Worker (`backend/app/worker.py`):**
   - Async pipeline orchestrating ingestion -> AI extraction -> validation & cross-verification -> embedding generation, recording `ProcessingHistory` timings per stage.
3. **Document Processing Services (`backend/app/services/`):**
   - Digital PDF (`PyMuPDF` with page-level text density check), Scanned PDF/Images (`pdf2image` + `OpenCV` deskew/denoise/threshold + `pytesseract`), Spreadsheets (`pandas`/`openpyxl`/`xlrd` multi-sheet).
4. **Gemini Structured Extraction & Embeddings (`backend/app/services/`):**
   - Strict JSON Schema output (`invoice_number`, `invoice_date`, `supplier_name`, `customer_name`, `subtotal`, `tax`, `total`, `currency`, `line_items`) returning `null` for uncertain fields, plus `text-embedding-004` embedding generation.
5. **Validation & Cross-Verification Engine (`backend/app/services/`):**
   - Missing required fields, negative/invalid numbers, `sum(line_items) == subtotal`, `subtotal + tax == total`, duplicate invoice detection, and PDF-to-PDF / PDF-to-Excel cross-verification.
6. **Next.js Frontend (`frontend/`):**
   - Multi-file upload, job status monitor, extracted invoice + line item viewer, validation error highlights, inline manual correction form, and hybrid search UI.
7. **Automated Tests & Evaluation (`backend/tests/`, `eval/`, `sample_data/`):**
   - Unit/integration tests for security, OCR, spreadsheets, validation, API endpoints, and failure modes, plus labeled dataset evaluation metrics (field accuracy, latency, success/failure rates).
