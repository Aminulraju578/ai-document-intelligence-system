# AI-Powered Document Intelligence System (LedgerLens)

An end-to-end document intelligence platform that ingests high-volume financial documents (`PDF`, `JPG`, `PNG`, `TIFF`, `XLSX`, `XLS`, `CSV`), extracts structured invoice JSON without hallucinating uncertain fields, performs `Decimal`-exact financial validation and PDF-to-PDF / PDF-to-Excel cross-verification, and supports hybrid keyword + semantic vector search through a Next.js audit workstation.

---

## Architecture & Design Decisions

* **Backend & Async Worker (`Python FastAPI` + `Celery` + `Redis`):**  
  *Chosen over Node.js/NestJS + BullMQ* so digital PDF parsing (`PyMuPDF`), OCR preprocessing (`pdf2image` + `OpenCV` + `pytesseract`), spreadsheet parsing (`pandas`/`openpyxl`/`xlrd`), `Decimal` financial validation, and Gemini AI extraction remain in one unified Python codebase without cross-language IPC overhead or duplicated schema definitions.
* **Document Processing Pipeline (`backend/app/services/ingestion.py`):**
  * Streams PDFs page-by-page up to `MAX_PDF_PAGES` (default `1000`) with automatic 200-DPI OCR fallback when digital text density is `< 40` characters, freeing pixmaps immediately to keep RAM flat.
  * Applies OpenCV grayscale, `fastNlMeansDenoising`, `minAreaRect` deskewing, CLAHE contrast enhancement, and adaptive thresholding before Tesseract OCR, plus multi-frame TIFF support and Pillow decompression-bomb guards (`50,000,000` pixels).
  * Parses multi-sheet `.xlsx`/`.xls` workbooks and delimiter-auto-detected `.csv` files while gracefully isolating corrupted or encrypted files.
* **AI Extraction & Hybrid Search (`backend/app/services/extractor.py`, `backend/app/api/routes/documents.py`):**
  * Uses Google **Gemini API** Structured Outputs (`temperature=0.0`, strict JSON Schema) returning `null` + `confidence_notes` for missing or illegible fields.
  * Stores normalized records, `tsvector` full-text indexes (GIN), and `768`-dim `pgvector` embeddings (HNSW cosine index) in **PostgreSQL 16** for `0.4 * keyword + 0.6 * semantic` hybrid ranking.
* **Frontend Audit Workstation (`frontend/`):**
  * **Next.js 15 (App Router) + TypeScript + Tailwind CSS** ("LedgerLens") featuring multi-file batch upload, 2.5s auto-polling for in-flight jobs, validation alert strips, line-numbered OCR viewer, processing audit timeline, inline correction & re-validation, and hybrid search.

---

## Security Architecture

* **Server-Side API Key Proxy:** `API_SECRET_KEY` is never exposed to the browser (`NEXT_PUBLIC_` is never used). Next.js Route Handlers (`frontend/src/app/api/...`) inject `X-API-Key` server-side; FastAPI validates `X-API-Key` / `Authorization: Bearer` with constant-time `hmac.compare_digest`.
* **Magic-Byte Upload Validation & Path Traversal Protection:** Rejects empty/oversized files (`MAX_UPLOAD_MB`), verifies binary signatures (`%PDF-`, PNG, JPEG, TIFF, OOXML ZIP, OLE2 XLS, printable CSV), stores files under UUID filenames verified with `Path.is_relative_to(...)`, and deduplicates via SHA-256.
* **Rate Limiting, CORS & HTTP Security Headers:** `slowapi` rate limits (`30/min` uploads, `60/min` search), strict `CORSMiddleware`, `SecurityHeadersMiddleware` (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store`), and opaque HTTP 500 handling (no stack traces leaked).
* **Prompt-Injection Defense:** Untrusted document text is isolated inside `<document_content>` tags with strict system instructions ignoring embedded commands.

---

## Repository Layout

```text
.
├── backend/                # FastAPI REST API, Celery worker, ingestion/OCR/AI/validator services & pytest suite
├── frontend/               # Next.js 15 App Router UI + server-side API key proxy
├── eval/                   # Synthetic 15-file labeled dataset generator & real-API evaluation runner
├── sample_data/            # Representative PDF, PNG, XLSX, and CSV fixtures for manual testing
├── docs/                   # Architecture diagram, DB DDL, test results, and evaluation report
├── docker-compose.yml      # pgvector/pgvector:pg16 + redis:7-alpine
├── .env.example            # Root environment template
├── PROMPTS.md              # AI-assisted development disclosure & prompt summary
└── README.md
```

---

## Setup & Running Locally

### Prerequisites
* **Docker Desktop** (for PostgreSQL 16 + `pgvector` and Redis 7)
* **Python 3.11+** (verified with Python `3.13.14` in `backend/.venv`)
* **Node.js 20+** and **npm** (verified with Node `v24.18.0`)
* **System OCR Binaries:** [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) (`tesseract` on `PATH`) and [Poppler](https://github.com/oschwartz10612/poppler-windows/releases) (`pdftoppm` on `PATH`)

### 1. Environment Configuration
Create the root `.env` file and set real secrets (`GEMINI_API_KEY` and a 32+ character `API_SECRET_KEY`):
```powershell
Copy-Item .env.example .env
```
Create `frontend/.env.local` using the **same** `API_SECRET_KEY`:
```powershell
Copy-Item frontend\.env.example frontend\.env.local
```

### 2. Start PostgreSQL (`pgvector`) & Redis
```powershell
docker compose up -d
docker compose ps
```

### 3. Backend Setup & Database Initialization
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m app.db.init_db
```

### 4. Run Backend API & Celery Worker (Two Terminals inside `backend/`)
* **FastAPI Server:**
  ```powershell
  .\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
  ```
* **Celery Worker (use `--pool=solo` on Windows):**
  ```powershell
  .\.venv\Scripts\celery.exe -A app.worker.celery_app worker --loglevel=info --pool=solo
  ```

### 5. Run Frontend Workstation (Terminal inside `frontend/`)
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000`.

### 6. Run Tests & Evaluation Benchmark
* **Automated Pytest Suite (from `backend/`):**
  ```powershell
  .\.venv\Scripts\pytest.exe -v
  ```
* **Generate Dataset & Run Real Gemini Evaluation (from repo root, requires `GEMINI_API_KEY` in `.env`):**
  ```powershell
  .\backend\.venv\Scripts\python.exe eval\generate_dataset.py
  .\backend\.venv\Scripts\python.exe eval\run_eval.py
  ```

---

## Deliverables & Documentation
* [Architecture Diagram & PostgreSQL Schema](docs/architecture.md)
* [Local IDE Setup & Review Guide](docs/local_dev_and_review.md)
* [Automated Test Results](docs/test_results.md)
* [Evaluation Report](docs/evaluation_report.md)
* [AI Prompts & Disclosure](PROMPTS.md)
