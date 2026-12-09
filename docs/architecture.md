# System Architecture & Database Schema

## 1. Architecture Overview

The **AI-Powered Document Intelligence System** uses a unified Python backend and async worker architecture paired with a Next.js App Router frontend:

- **Frontend (`frontend/`):** Next.js (App Router) + Tailwind CSS for multi-file upload, real-time job status polling, extracted invoice inspection, validation error review, manual inline corrections, and hybrid keyword + semantic search.
- **API Service (`backend/`):** Python **FastAPI** handling REST endpoints (`/upload`, `/documents`, `/status`, `/search`, `/corrections`, `/reprocess`), request validation, file hashing/storage, and task enqueueing.
- **Async Task Queue:** **Redis** + **Celery** workers executing CPU-bound OCR/parsing and I/O-bound LLM calls asynchronously so HTTP requests stay responsive even for ~1,000-page PDFs.
- **Processing Pipeline:**
  - **Digital PDFs:** `PyMuPDF` (`fitz`) page-level text extraction with automatic fallback to OCR for image-only/low-text pages.
  - **Scanned PDFs & Images (`JPG`, `PNG`, `TIFF`):** `pdf2image` + `OpenCV` (grayscale, denoising, deskewing, adaptive thresholding) + `pytesseract`.
  - **Spreadsheets (`XLSX`, `XLS`, `CSV`):** `pandas`, `openpyxl`, and `xlrd` across all sheets, preserving sheet provenance.
- **AI Extraction & Embeddings:** **Gemini API** with **Structured Outputs** (strict JSON Schema, returning `null` for missing or uncertain values) and embedding generation for semantic search.
- **Validation & Cross-Verification:** Deterministic rule checks (required fields, numeric sanity, line-item sum vs. `subtotal`, `subtotal + tax` vs. `total`, duplicate detection) plus cross-document verification (PDF-to-PDF and PDF-to-Excel matching).
- **Database & Hybrid Search:** **PostgreSQL 16 + `pgvector`** combining `tsvector` GIN full-text keyword search and `pgvector` HNSW cosine similarity search.

---

## 2. System Architecture Diagram

```mermaid
flowchart TB
    User["User / Finance Reviewer"]
    UI["Next.js App Router + Tailwind CSS UI"]
    API["FastAPI REST API"]
    Store["File Storage (uploads/)"]
    Redis["Redis (Broker + Result Backend)"]

    subgraph Worker["Celery Worker Pipeline (Python)"]
        Router["Format & Quality Router"]
        PDF["PyMuPDF (Digital PDFs)"]
        OCR["pdf2image + OpenCV + pytesseract (Scanned PDFs & Images)"]
        Sheet["pandas + openpyxl + xlrd (XLSX, XLS, CSV)"]
        Gemini["Gemini API (Structured JSON Schema Extraction)"]
        Embed["Gemini Embeddings API"]
        Validator["Validation & Cross-Verification Engine"]
    end

    subgraph DB["PostgreSQL 16 + pgvector"]
        Meta["documents & processing_history"]
        Invoices["extracted_invoices & line_items"]
        Errors["validation_errors"]
        SearchIdx["tsvector (GIN) + vector (HNSW)"]
    end

    User --> UI
    UI -->|"REST / Multipart Upload"| API
    API -->|"Save Raw Files"| Store
    API -->|"Enqueue Task"| Redis
    API <-->|"Query / Search / Corrections"| DB

    Redis -->|"Dispatch Job"| Router
    Store -->|"Read File"| Router

    Router -->|"Digital PDF"| PDF
    Router -->|"Scanned PDF / Image"| OCR
    Router -->|"Spreadsheet / CSV"| Sheet

    PDF --> Gemini
    OCR --> Gemini
    Sheet --> Gemini

    Gemini -->|"Structured JSON (null if uncertain)"| Validator
    PDF --> Embed
    OCR --> Embed
    Sheet --> Embed

    Validator -->|"Save Invoices, Line Items & Flags"| Invoices
    Validator -->|"Save Errors & Cross-Check Alerts"| Errors
    Validator -->|"Audit Trail & Status"| Meta
    Embed -->|"Store Chunk Vectors"| SearchIdx
```

---

## 3. PostgreSQL + `pgvector` Database Schema

The schema supports six core tables:
1. `documents` — File metadata, ingestion status, SHA-256 deduplication hash, raw extracted text, and full-text `tsvector`.
2. `extracted_invoices` — Normalized structured invoice header fields, LLM JSON payload, manual correction audit fields, review status, and full-text `tsvector`.
3. `line_items` — Per-invoice line items extracted from tables or unstructured text.
4. `validation_errors` — Intra-document math/field errors, duplicate warnings, and cross-document verification discrepancies (`related_document_id`).
5. `processing_history` — Stage-by-stage execution telemetry (`upload`, `text_extraction`, `ocr`, `spreadsheet_parse`, `ai_extraction`, `validation`, `cross_verification`, `embedding`, `manual_correction`, `reprocess`).
6. `embeddings` — Text chunks and `vector(768)` embeddings linked to documents and extracted invoices for semantic search.

### Full SQL DDL

```sql
-- Required extensions
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

-- ============================================================================
-- 1. DOCUMENTS
-- ============================================================================
CREATE TABLE IF NOT EXISTS documents (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id        UUID,
    filename        TEXT NOT NULL,
    file_type       VARCHAR(16) NOT NULL CHECK (file_type IN ('pdf', 'jpg', 'png', 'tiff', 'xlsx', 'xls', 'csv')),
    mime_type       VARCHAR(128) NOT NULL,
    file_size_bytes BIGINT NOT NULL CHECK (file_size_bytes >= 0),
    sha256_hash     CHAR(64) NOT NULL,
    storage_path    TEXT NOT NULL,
    page_count      INTEGER CHECK (page_count IS NULL OR page_count >= 0),
    sheet_count     INTEGER CHECK (sheet_count IS NULL OR sheet_count >= 0),
    is_scanned      BOOLEAN NOT NULL DEFAULT FALSE,
    status          VARCHAR(32) NOT NULL DEFAULT 'queued'
                    CHECK (status IN ('queued', 'processing', 'completed', 'needs_review', 'failed')),
    raw_text        TEXT,
    error_message   TEXT,
    search_tsv      TSVECTOR GENERATED ALWAYS AS (
                        to_tsvector(
                            'english',
                            coalesce(filename, '') || ' ' || coalesce(raw_text, '')
                        )
                    ) STORED,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_documents_status ON documents (status);
CREATE INDEX IF NOT EXISTS idx_documents_sha256 ON documents (sha256_hash);
CREATE INDEX IF NOT EXISTS idx_documents_batch_id ON documents (batch_id) WHERE batch_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_documents_created_at ON documents (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_documents_search_tsv ON documents USING GIN (search_tsv);

-- ============================================================================
-- 2. EXTRACTED INVOICES
-- ============================================================================
CREATE TABLE IF NOT EXISTS extracted_invoices (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id           UUID NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    source_page_or_sheet  TEXT,
    invoice_number        TEXT,
    invoice_date          DATE,
    supplier_name         TEXT,
    customer_name         TEXT,
    currency              VARCHAR(16),
    subtotal              NUMERIC(14, 4),
    tax                   NUMERIC(14, 4),
    total                 NUMERIC(14, 4),
    confidence_score      REAL CHECK (confidence_score IS NULL OR (confidence_score >= 0.0 AND confidence_score <= 1.0)),
    raw_llm_json          JSONB NOT NULL DEFAULT '{}'::jsonb,
    review_status         VARCHAR(32) NOT NULL DEFAULT 'pending'
                          CHECK (review_status IN ('pending', 'approved', 'flagged', 'corrected')),
    is_manually_corrected BOOLEAN NOT NULL DEFAULT FALSE,
    corrected_by          TEXT,
    corrected_at          TIMESTAMPTZ,
    search_tsv            TSVECTOR GENERATED ALWAYS AS (
                              to_tsvector(
                                  'english',
                                  coalesce(invoice_number, '') || ' ' ||
                                  coalesce(supplier_name, '') || ' ' ||
                                  coalesce(customer_name, '') || ' ' ||
                                  coalesce(currency, '') || ' ' ||
                                  coalesce(source_page_or_sheet, '')
                              )
                          ) STORED,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_extracted_invoices_document_id ON extracted_invoices (document_id);
CREATE INDEX IF NOT EXISTS idx_extracted_invoices_invoice_number ON extracted_invoices (invoice_number);
CREATE INDEX IF NOT EXISTS idx_extracted_invoices_supplier_name ON extracted_invoices (supplier_name);
CREATE INDEX IF NOT EXISTS idx_extracted_invoices_invoice_date ON extracted_invoices (invoice_date);
CREATE INDEX IF NOT EXISTS idx_extracted_invoices_review_status ON extracted_invoices (review_status);
CREATE INDEX IF NOT EXISTS idx_extracted_invoices_search_tsv ON extracted_invoices USING GIN (search_tsv);

-- ============================================================================
-- 3. LINE ITEMS
-- ============================================================================
CREATE TABLE IF NOT EXISTS line_items (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id    UUID NOT NULL REFERENCES extracted_invoices (id) ON DELETE CASCADE,
    line_index    INTEGER NOT NULL CHECK (line_index >= 0),
    description   TEXT,
    quantity      NUMERIC(14, 4),
    unit_price    NUMERIC(14, 4),
    tax_amount    NUMERIC(14, 4),
    line_total    NUMERIC(14, 4),
    raw_json      JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_line_items_invoice_id ON line_items (invoice_id, line_index);

-- ============================================================================
-- 4. VALIDATION ERRORS
-- ============================================================================
CREATE TABLE IF NOT EXISTS validation_errors (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id          UUID NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    invoice_id           UUID REFERENCES extracted_invoices (id) ON DELETE CASCADE,
    related_document_id  UUID REFERENCES documents (id) ON DELETE SET NULL,
    rule_code            VARCHAR(64) NOT NULL,
    severity             VARCHAR(16) NOT NULL CHECK (severity IN ('error', 'warning')),
    field_name           VARCHAR(100),
    message              TEXT NOT NULL,
    details              JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_resolved          BOOLEAN NOT NULL DEFAULT FALSE,
    resolved_at          TIMESTAMPTZ,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_validation_errors_document_id ON validation_errors (document_id);
CREATE INDEX IF NOT EXISTS idx_validation_errors_invoice_id ON validation_errors (invoice_id) WHERE invoice_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_validation_errors_unresolved ON validation_errors (is_resolved, severity);
CREATE INDEX IF NOT EXISTS idx_validation_errors_rule_code ON validation_errors (rule_code);

-- ============================================================================
-- 5. PROCESSING HISTORY
-- ============================================================================
CREATE TABLE IF NOT EXISTS processing_history (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id  UUID NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    task_id      VARCHAR(128),
    stage        VARCHAR(48) NOT NULL CHECK (
                     stage IN (
                         'upload',
                         'text_extraction',
                         'ocr',
                         'spreadsheet_parse',
                         'ai_extraction',
                         'validation',
                         'cross_verification',
                         'embedding',
                         'manual_correction',
                         'reprocess'
                     )
                 ),
    status       VARCHAR(24) NOT NULL CHECK (status IN ('started', 'succeeded', 'failed', 'retried')),
    attempt      INTEGER NOT NULL DEFAULT 1 CHECK (attempt >= 1),
    duration_ms  INTEGER CHECK (duration_ms IS NULL OR duration_ms >= 0),
    message      TEXT,
    metadata     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_processing_history_document_id ON processing_history (document_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_processing_history_task_id ON processing_history (task_id) WHERE task_id IS NOT NULL;

-- ============================================================================
-- 6. EMBEDDINGS (SEMANTIC SEARCH)
-- ============================================================================
CREATE TABLE IF NOT EXISTS embeddings (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id  UUID NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    invoice_id   UUID REFERENCES extracted_invoices (id) ON DELETE CASCADE,
    chunk_index  INTEGER NOT NULL DEFAULT 0 CHECK (chunk_index >= 0),
    chunk_text   TEXT NOT NULL,
    model_name   VARCHAR(100) NOT NULL DEFAULT 'text-embedding-004',
    embedding    vector(768) NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_embeddings_document_id ON embeddings (document_id);
CREATE INDEX IF NOT EXISTS idx_embeddings_invoice_id ON embeddings (invoice_id) WHERE invoice_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_embeddings_hnsw_cosine
    ON embeddings USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- ============================================================================
-- UPDATED_AT TRIGGER HELPER
-- ============================================================================
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_documents_updated_at ON documents;
CREATE TRIGGER trg_documents_updated_at
    BEFORE UPDATE ON documents
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_extracted_invoices_updated_at ON extracted_invoices;
CREATE TRIGGER trg_extracted_invoices_updated_at
    BEFORE UPDATE ON extracted_invoices
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
```
