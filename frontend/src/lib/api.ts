import type {
  DocumentCorrectionPayload,
  DocumentDetail,
  DocumentSummary,
  HealthStatus,
  SearchMode,
  SearchResponse,
  UploadResponse,
} from "./types";

async function parseResponse<T>(res: Response): Promise<T> {
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }

  if (!res.ok) {
    const detail =
      typeof data === "object" && data !== null && "detail" in data
        ? String((data as { detail: unknown }).detail)
        : `Request failed (${res.status})`;
    throw new Error(detail);
  }

  return data as T;
}

export async function fetchHealth(): Promise<HealthStatus> {
  const res = await fetch("/api/health", { cache: "no-store" });
  const text = await res.text();
  if (!text) {
    return { status: "degraded", database: "down", redis: "down" };
  }
  return JSON.parse(text) as HealthStatus;
}

export async function listDocuments(params?: {
  status?: string;
  needs_review?: boolean;
  limit?: number;
  offset?: number;
}): Promise<DocumentSummary[]> {
  const qs = new URLSearchParams();
  if (params?.status) qs.set("status", params.status);
  if (params?.needs_review !== undefined) {
    qs.set("needs_review", String(params.needs_review));
  }
  if (params?.limit !== undefined) qs.set("limit", String(params.limit));
  if (params?.offset !== undefined) qs.set("offset", String(params.offset));

  const query = qs.toString();
  const res = await fetch(`/api/documents${query ? `?${query}` : ""}`, {
    cache: "no-store",
  });
  return parseResponse<DocumentSummary[]>(res);
}

export async function searchDocuments(params: {
  q: string;
  mode: SearchMode;
  needs_review?: boolean;
  status?: string;
  limit?: number;
}): Promise<SearchResponse> {
  const qs = new URLSearchParams();
  qs.set("q", params.q);
  qs.set("mode", params.mode);
  if (params.needs_review !== undefined) {
    qs.set("needs_review", String(params.needs_review));
  }
  if (params.status) qs.set("status", params.status);
  if (params.limit !== undefined) qs.set("limit", String(params.limit));

  const res = await fetch(`/api/documents/search?${qs.toString()}`, {
    cache: "no-store",
  });
  return parseResponse<SearchResponse>(res);
}

export async function getDocumentDetail(id: string): Promise<DocumentDetail> {
  const res = await fetch(`/api/documents/${encodeURIComponent(id)}`, {
    cache: "no-store",
  });
  return parseResponse<DocumentDetail>(res);
}

export async function getDocumentStatus(id: string): Promise<DocumentSummary> {
  const res = await fetch(`/api/documents/${encodeURIComponent(id)}/status`, {
    cache: "no-store",
  });
  return parseResponse<DocumentSummary>(res);
}

export async function uploadDocuments(files: File[]): Promise<UploadResponse> {
  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }
  const res = await fetch("/api/documents/upload", {
    method: "POST",
    body: formData,
  });
  return parseResponse<UploadResponse>(res);
}

export async function correctDocument(
  id: string,
  payload: DocumentCorrectionPayload
): Promise<DocumentDetail> {
  const res = await fetch(`/api/documents/${encodeURIComponent(id)}/correct`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseResponse<DocumentDetail>(res);
}

export async function reprocessDocument(id: string): Promise<DocumentSummary> {
  const res = await fetch(`/api/documents/${encodeURIComponent(id)}/reprocess`, {
    method: "POST",
  });
  return parseResponse<DocumentSummary>(res);
}
