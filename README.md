# AI-Powered Document Intelligence System

Automated multi-format document processing, AI structured information extraction, financial validation & cross-verification, and hybrid keyword + semantic search.

## Architecture & Stack Decisions

- **Backend & Async Workers:** **Python FastAPI + Celery + Redis**  
  *Design decision:* Chosen over NestJS + BullMQ so digital PDF parsing (`PyMuPDF`), OCR (`pdf2image` + `OpenCV` + `pytesseract`), spreadsheet parsing (`pandas` / `openpyxl` / `xlrd`), financial validation, and Gemini AI extraction all live in one unified Python codebase without cross-language IPC or duplicate data models.
- **Document Processing & AI:**
  - Digital PDFs: `PyMuPDF` (`fitz`)
  - Scanned PDFs & Images (`JPG`, `PNG`, `TIFF`): `pdf2image` + `OpenCV` preprocessing + `pytesseract`
  - Spreadsheets (`XLSX`, `XLS`, `CSV`): `pandas`, `openpyxl`, `xlrd`
  - Information Extraction & Embeddings: Google **Gemini API** with **Structured Outputs** (strict JSON Schema, returning `null` for missing or uncertain fields rather than hallucinating values)
- **Database & Hybrid Search:** **PostgreSQL 16 + `pgvector`** (`tsvector` full-text keyword search + `pgvector` HNSW cosine similarity semantic search)
- **Frontend:** **Next.js (App Router) + Tailwind CSS**

## Repository Structure

```text
.
├── backend/          # FastAPI API server, Celery workers, extraction/OCR/validation pipelines
├── frontend/         # Next.js (App Router) + Tailwind CSS web application
├── eval/             # Labeled evaluation dataset, benchmark scripts, and accuracy reports
├── docs/             # Architecture diagrams, PostgreSQL schema, and prompt documentation
├── sample_data/      # Sample PDFs, images, Excel, and CSV test fixtures
├── docker-compose.yml
├── .env.example
└── README.md
```

## Documentation

- [Architecture & Database Schema](docs/architecture.md)

## Quick Start (Infrastructure)

1. Copy `.env.example` to `.env` and fill in `GEMINI_API_KEY`:
   ```bash
   cp .env.example .env
   ```
2. Start PostgreSQL (`pgvector/pgvector:pg16`) and Redis (`redis:7-alpine`):
   ```bash
   docker compose up -d
   ```
