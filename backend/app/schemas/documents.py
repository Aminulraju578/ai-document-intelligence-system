from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class UploadItemResult(BaseModel):
    document_id: UUID
    original_filename: str
    file_type: str
    status: str
    already_existed: bool = False


class UploadResponse(BaseModel):
    uploaded: list[UploadItemResult] = Field(default_factory=list)
    rejected: list[dict[str, str]] = Field(default_factory=list)


class DocumentStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    original_filename: str
    status: str
    needs_review: bool
    page_count: int
    error_message: str | None = None
    updated_at: datetime
    file_type: str | None = None
    invoice_number: str | None = None
    supplier_name: str | None = None
    total: Decimal | None = None
    currency: str | None = None


class LineItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    line_index: int
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None


class ExtractedInvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    invoice_number: str | None = None
    invoice_date: date | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    currency: str | None = None
    raw_json: dict[str, Any]
    confidence_notes: dict[str, Any] | None = None
    is_manually_corrected: bool
    line_items: list[LineItemOut] = Field(default_factory=list)


class ValidationErrorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    rule_code: str
    severity: str
    field_name: str | None = None
    message: str
    details: dict[str, Any] | None = None
    is_resolved: bool
    created_at: datetime


class ProcessingHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    stage: str
    status: str
    message: str | None = None
    duration_ms: int | None = None
    created_at: datetime


class DocumentDetailResponse(DocumentStatusResponse):
    model_config = ConfigDict(from_attributes=True)

    file_type: str
    file_size_bytes: int
    sha256_hash: str
    raw_text: str | None = None
    created_at: datetime
    extracted_invoice: ExtractedInvoiceOut | None = None
    validation_errors: list[ValidationErrorOut] = Field(default_factory=list)
    processing_history: list[ProcessingHistoryOut] = Field(default_factory=list)


class LineItemCorrectionInput(BaseModel):
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None


class DocumentCorrectionRequest(BaseModel):
    invoice_number: str | None = None
    invoice_date: date | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    currency: str | None = None
    line_items: list[LineItemCorrectionInput] | None = None


class SearchResultItem(BaseModel):
    id: UUID
    original_filename: str
    file_type: str
    status: str
    needs_review: bool
    invoice_number: str | None = None
    supplier_name: str | None = None
    total: Decimal | None = None
    currency: str | None = None
    score: float
    snippet: str | None = None
    created_at: datetime


class SearchResponse(BaseModel):
    query: str
    mode: str
    total_results: int
    results: list[SearchResultItem] = Field(default_factory=list)
