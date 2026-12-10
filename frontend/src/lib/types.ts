export type DocumentStatus =
  | "pending"
  | "processing"
  | "completed"
  | "needs_review"
  | "failed"
  | string;

export type SearchMode = "hybrid" | "keyword" | "semantic";

export type NumericValue = string | number | null;

export interface HealthStatus {
  status: string;
  database: string;
  redis: string;
}

export interface DocumentSummary {
  id: string;
  original_filename: string;
  status: DocumentStatus;
  needs_review: boolean;
  page_count: number;
  error_message: string | null;
  updated_at: string;
  file_type?: string | null;
  invoice_number?: string | null;
  supplier_name?: string | null;
  total?: NumericValue;
  currency?: string | null;
}

export interface LineItem {
  id: string;
  line_index: number;
  description: string | null;
  quantity: NumericValue;
  unit_price: NumericValue;
  line_total: NumericValue;
}

export interface ExtractedInvoice {
  id: string;
  invoice_number: string | null;
  invoice_date: string | null;
  supplier_name: string | null;
  customer_name: string | null;
  subtotal: NumericValue;
  tax: NumericValue;
  total: NumericValue;
  currency: string | null;
  raw_json: Record<string, unknown>;
  confidence_notes: Record<string, string> | null;
  is_manually_corrected: boolean;
  line_items: LineItem[];
}

export interface ValidationError {
  id: string;
  rule_code: string;
  severity: "error" | "warning" | string;
  field_name: string | null;
  message: string;
  details: Record<string, unknown> | null;
  is_resolved: boolean;
  created_at: string;
}

export interface ProcessingHistoryItem {
  id: string;
  stage: string;
  status: string;
  message: string | null;
  duration_ms: number | null;
  created_at: string;
}

export interface DocumentDetail extends DocumentSummary {
  file_type: string;
  file_size_bytes: number;
  sha256_hash: string;
  raw_text: string | null;
  created_at: string;
  extracted_invoice: ExtractedInvoice | null;
  validation_errors: ValidationError[];
  processing_history: ProcessingHistoryItem[];
}

export interface UploadItemResult {
  document_id: string;
  original_filename: string;
  file_type: string;
  status: DocumentStatus;
  already_existed: boolean;
}

export interface UploadRejectedItem {
  filename: string;
  reason: string;
}

export interface UploadResponse {
  uploaded: UploadItemResult[];
  rejected: UploadRejectedItem[];
}

export interface LineItemCorrectionInput {
  description: string | null;
  quantity: string | number | null;
  unit_price: string | number | null;
  line_total: string | number | null;
}

export interface DocumentCorrectionPayload {
  invoice_number?: string | null;
  invoice_date?: string | null;
  supplier_name?: string | null;
  customer_name?: string | null;
  subtotal?: string | number | null;
  tax?: string | number | null;
  total?: string | number | null;
  currency?: string | null;
  line_items?: LineItemCorrectionInput[];
}

export interface SearchResultItem {
  id: string;
  original_filename: string;
  file_type: string;
  status: DocumentStatus;
  needs_review: boolean;
  invoice_number: string | null;
  supplier_name: string | null;
  total: NumericValue;
  currency: string | null;
  score: number;
  snippet: string | null;
  created_at: string;
}

export interface SearchResponse {
  query: string;
  mode: SearchMode;
  total_results: number;
  results: SearchResultItem[];
}
