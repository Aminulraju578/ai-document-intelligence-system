"use client";

import { FileTypeBadge, StatusPill } from "@/components/StatusBadge";
import type { DocumentSummary, NumericValue } from "@/lib/types";

interface DocumentLedgerRailProps {
  documents: DocumentSummary[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  isPolling: boolean;
  isLoading: boolean;
  isSearchActive: boolean;
  snippetsById?: Record<string, string | null>;
}

function formatTotal(total: NumericValue | undefined, currency?: string | null): string {
  if (total === null || total === undefined || total === "") return "—";
  const num = typeof total === "number" ? total : Number(total);
  if (Number.isNaN(num)) return String(total);
  const formatted = num.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return currency ? `${formatted} ${currency}` : formatted;
}

export function DocumentLedgerRail({
  documents,
  selectedId,
  onSelect,
  isPolling,
  isLoading,
  isSearchActive,
  snippetsById,
}: DocumentLedgerRailProps) {
  return (
    <aside className="ledger-card flex h-full w-full flex-col overflow-hidden rounded-lg lg:w-[340px] lg:shrink-0">
      <div className="flex items-center justify-between border-b border-[#E5E2DC] px-3.5 py-2.5">
        <div className="flex items-center gap-2">
          <h2 className="text-[13px] font-semibold text-[#18181B]">
            {isSearchActive ? "Search Matches" : "Document Ledger"}
          </h2>
          <span className="rounded bg-[#F7F6F2] px-1.5 py-0.5 font-mono tabular-nums text-[11px] text-[#636059]">
            {documents.length}
          </span>
        </div>
        {isPolling && (
          <span className="inline-flex items-center gap-1.5 font-mono text-[10px] text-[#1D4ED8]">
            <span className="h-1.5 w-1.5 rounded-full bg-[#1D4ED8] animate-ping" />
            SYNCING
          </span>
        )}
      </div>

      <div className="flex-1 overflow-y-auto divide-y divide-[#E5E2DC]">
        {isLoading ? (
          <div className="p-6 text-center text-[12px] text-[#636059]">
            Loading ledger…
          </div>
        ) : documents.length === 0 ? (
          <div className="p-6 text-center text-[12px] text-[#636059]">
            {isSearchActive
              ? "No documents match your query."
              : "No documents uploaded yet."}
          </div>
        ) : (
          documents.map((doc) => {
            const selected = doc.id === selectedId;
            const snippet = snippetsById?.[doc.id];
            return (
              <button
                key={doc.id}
                type="button"
                onClick={() => onSelect(doc.id)}
                className={`w-full px-3.5 py-3 text-left transition-colors ${
                  selected
                    ? "bg-[#EFF6FF]/65 border-l-2 border-l-[#1E3A8A]"
                    : "hover:bg-[#F7F6F2]"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <FileTypeBadge fileType={doc.file_type} />
                    <span className="truncate text-[13px] font-medium text-[#18181B]">
                      {doc.original_filename}
                    </span>
                  </div>
                  <StatusPill status={doc.status} />
                </div>

                <div className="mt-1.5 flex items-baseline justify-between gap-2">
                  <span className="truncate text-[12px] text-[#636059]">
                    {doc.supplier_name || doc.invoice_number || "Pending extraction"}
                  </span>
                  <span className="shrink-0 font-mono tabular-nums text-[12px] font-medium text-[#18181B]">
                    {formatTotal(doc.total, doc.currency)}
                  </span>
                </div>

                {snippet && (
                  <p className="mt-1.5 line-clamp-2 text-[11px] leading-snug text-[#636059]">
                    {snippet}
                  </p>
                )}
              </button>
            );
          })
        )}
      </div>
    </aside>
  );
}
