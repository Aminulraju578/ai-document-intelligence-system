"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, X } from "lucide-react";
import { DocumentInspector } from "@/components/DocumentInspector";
import { DocumentLedgerRail } from "@/components/DocumentLedgerRail";
import { OverviewEmptyState } from "@/components/OverviewEmptyState";
import { TopUtilityBar } from "@/components/TopUtilityBar";
import { UploadModal } from "@/components/UploadModal";
import {
  fetchHealth,
  getDocumentDetail,
  listDocuments,
  searchDocuments,
} from "@/lib/api";
import type {
  DocumentDetail,
  DocumentSummary,
  HealthStatus,
  SearchMode,
  UploadResponse,
} from "@/lib/types";

interface ToastState {
  type: "success" | "error";
  message: string;
}

export default function HomePage() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [snippetsById, setSnippetsById] = useState<Record<string, string | null>>({});
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<DocumentDetail | null>(null);

  const [query, setQuery] = useState("");
  const [searchMode, setSearchMode] = useState<SearchMode>("hybrid");
  const [needsReviewOnly, setNeedsReviewOnly] = useState(false);

  const [isLoadingList, setIsLoadingList] = useState(true);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [queuedDropFiles, setQueuedDropFiles] = useState<File[] | undefined>(
    undefined
  );
  const [toast, setToast] = useState<ToastState | null>(null);

  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const prevSelectedStatusRef = useRef<string | null>(null);

  const showToast = useCallback(
    (type: "success" | "error", message: string) => {
      setToast({ type, message });
    },
    []
  );

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 4000);
    return () => clearTimeout(timer);
  }, [toast]);

  // Poll /api/health
  useEffect(() => {
    let active = true;
    const check = async () => {
      try {
        const res = await fetchHealth();
        if (active) setHealth(res);
      } catch {
        if (active) {
          setHealth({ status: "degraded", database: "down", redis: "down" });
        }
      }
    };
    check();
    const id = setInterval(check, 15000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  const isSearchActive = query.trim().length > 0;

  const loadLedger = useCallback(
    async (silent = false) => {
      if (!silent) setIsLoadingList(true);
      try {
        if (query.trim().length > 0) {
          const res = await searchDocuments({
            q: query.trim(),
            mode: searchMode,
            needs_review: needsReviewOnly ? true : undefined,
            limit: 50,
          });
          const mapped: DocumentSummary[] = res.results.map((item) => ({
            id: item.id,
            original_filename: item.original_filename,
            file_type: item.file_type,
            status: item.status,
            needs_review: item.needs_review,
            page_count: 1,
            error_message: null,
            updated_at: item.created_at,
            invoice_number: item.invoice_number,
            supplier_name: item.supplier_name,
            total: item.total,
            currency: item.currency,
          }));
          const snippetMap: Record<string, string | null> = {};
          for (const r of res.results) {
            snippetMap[r.id] = r.snippet;
          }
          setDocuments(mapped);
          setSnippetsById(snippetMap);
        } else {
          const rows = await listDocuments({
            needs_review: needsReviewOnly ? true : undefined,
            limit: 100,
          });
          setDocuments(rows);
          setSnippetsById({});
        }
      } catch (err) {
        if (!silent) {
          showToast(
            "error",
            err instanceof Error ? err.message : "Failed to load documents."
          );
        }
      } finally {
        if (!silent) setIsLoadingList(false);
      }
    },
    [query, searchMode, needsReviewOnly, showToast]
  );

  useEffect(() => {
    loadLedger(false);
  }, [loadLedger]);

  const loadSelectedDetail = useCallback(
    async (docId: string, silent = false) => {
      if (!silent) setIsLoadingDetail(true);
      try {
        const detail = await getDocumentDetail(docId);
        setSelectedDetail(detail);
        prevSelectedStatusRef.current = detail.status;
      } catch (err) {
        if (!silent) {
          showToast(
            "error",
            err instanceof Error ? err.message : "Failed to load document detail."
          );
        }
      } finally {
        if (!silent) setIsLoadingDetail(false);
      }
    },
    [showToast]
  );

  useEffect(() => {
    if (!selectedId) {
      setSelectedDetail(null);
      prevSelectedStatusRef.current = null;
      return;
    }
    loadSelectedDetail(selectedId, false);
  }, [selectedId, loadSelectedDetail]);

  const hasInFlightJobs = useMemo(
    () =>
      documents.some(
        (doc) => doc.status === "pending" || doc.status === "processing"
      ),
    [documents]
  );

  // Poll every 2.5s whenever any visible document is pending or processing
  useEffect(() => {
    if (!hasInFlightJobs || isSearchActive) return;
    const intervalId = setInterval(async () => {
      await loadLedger(true);
    }, 2500);
    return () => clearInterval(intervalId);
  }, [hasInFlightJobs, isSearchActive, loadLedger]);

  // Refresh selected detail when its status changes in the ledger
  useEffect(() => {
    if (!selectedId) return;
    const currentInList = documents.find((d) => d.id === selectedId);
    if (
      currentInList &&
      prevSelectedStatusRef.current &&
      currentInList.status !== prevSelectedStatusRef.current
    ) {
      loadSelectedDetail(selectedId, true);
    }
  }, [documents, selectedId, loadSelectedDetail]);

  // Global keyboard shortcuts: / to focus search, Esc to close modal, ArrowUp/Down for ledger
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inInput =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable);

      if (e.key === "Escape" && uploadOpen) {
        setUploadOpen(false);
        return;
      }

      if (e.key === "/" && !inInput) {
        e.preventDefault();
        searchInputRef.current?.focus();
        return;
      }

      if ((e.key === "ArrowDown" || e.key === "ArrowUp") && !inInput && documents.length > 0) {
        e.preventDefault();
        const curIdx = documents.findIndex((d) => d.id === selectedId);
        if (e.key === "ArrowDown") {
          const nextIdx = curIdx < 0 ? 0 : Math.min(documents.length - 1, curIdx + 1);
          setSelectedId(documents[nextIdx].id);
        } else {
          const prevIdx = curIdx <= 0 ? 0 : curIdx - 1;
          setSelectedId(documents[prevIdx].id);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [documents, selectedId, uploadOpen]);

  const handleOpenUpload = (files?: File[]) => {
    setQueuedDropFiles(files);
    setUploadOpen(true);
  };

  const handleUploadComplete = async (res: UploadResponse) => {
    await loadLedger(true);
    if (res.uploaded.length > 0) {
      setSelectedId(res.uploaded[0].document_id);
      showToast(
        "success",
        `Queued ${res.uploaded.length} document${res.uploaded.length === 1 ? "" : "s"} for processing.`
      );
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-[#F7F6F2] text-[#18181B]">
      <TopUtilityBar
        query={query}
        onQueryChange={setQuery}
        searchMode={searchMode}
        onSearchModeChange={setSearchMode}
        needsReviewOnly={needsReviewOnly}
        onToggleNeedsReview={() => setNeedsReviewOnly((v) => !v)}
        onOpenUpload={() => handleOpenUpload()}
        health={health}
        searchInputRef={searchInputRef}
      />

      <main className="mx-auto flex w-full max-w-[1600px] flex-1 flex-col gap-4 px-4 py-4 sm:px-6 lg:flex-row">
        <div className="h-[360px] lg:h-[calc(100vh-88px)] lg:sticky lg:top-[72px]">
          <DocumentLedgerRail
            documents={documents}
            selectedId={selectedId}
            onSelect={(id) => setSelectedId(id)}
            isPolling={hasInFlightJobs && !isSearchActive}
            isLoading={isLoadingList}
            isSearchActive={isSearchActive}
            snippetsById={snippetsById}
          />
        </div>

        <div className="flex min-w-0 flex-1 flex-col">
          {selectedId && isLoadingDetail && !selectedDetail ? (
            <div className="ledger-card flex flex-1 items-center justify-center rounded-lg p-12 text-[13px] text-[#636059]">
              Loading document inspector…
            </div>
          ) : selectedId && selectedDetail ? (
            <DocumentInspector
              document={selectedDetail}
              onDocumentUpdated={(updated) => {
                setSelectedDetail(updated);
                prevSelectedStatusRef.current = updated.status;
                loadLedger(true);
              }}
              onReprocessStarted={() => {
                prevSelectedStatusRef.current = "pending";
                loadLedger(true);
                if (selectedId) loadSelectedDetail(selectedId, true);
              }}
              onNotify={showToast}
            />
          ) : (
            <OverviewEmptyState
              documents={documents}
              onOpenUploadWithFiles={handleOpenUpload}
            />
          )}
        </div>
      </main>

      <UploadModal
        isOpen={uploadOpen}
        initialFiles={queuedDropFiles}
        onClose={() => {
          setUploadOpen(false);
          setQueuedDropFiles(undefined);
        }}
        onUploadComplete={handleUploadComplete}
      />

      {toast && (
        <div
          role="status"
          className={`fixed bottom-5 right-5 z-50 flex items-center gap-2.5 rounded-lg border px-4 py-2.5 text-[13px] font-medium shadow-md ${
            toast.type === "success"
              ? "border-[#A7F3D0] bg-[#ECFDF5] text-[#0F5132]"
              : "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]"
          }`}
        >
          {toast.type === "success" ? (
            <CheckCircle2 className="h-4 w-4 shrink-0" />
          ) : (
            <AlertCircle className="h-4 w-4 shrink-0" />
          )}
          <span>{toast.message}</span>
          <button
            type="button"
            onClick={() => setToast(null)}
            aria-label="Dismiss notification"
            className="ml-1 opacity-70 hover:opacity-100"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}
    </div>
  );
}
