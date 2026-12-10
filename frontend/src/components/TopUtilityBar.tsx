"use client";

import { useEffect, useRef, useState } from "react";
import { AlertCircle, Search, Upload, X } from "lucide-react";
import type { HealthStatus, SearchMode } from "@/lib/types";

interface TopUtilityBarProps {
  query: string;
  onQueryChange: (value: string) => void;
  searchMode: SearchMode;
  onSearchModeChange: (mode: SearchMode) => void;
  needsReviewOnly: boolean;
  onToggleNeedsReview: () => void;
  onOpenUpload: () => void;
  health: HealthStatus | null;
  searchInputRef?: React.RefObject<HTMLInputElement | null>;
}

const MODES: Array<{ value: SearchMode; label: string }> = [
  { value: "hybrid", label: "Hybrid" },
  { value: "keyword", label: "Keyword" },
  { value: "semantic", label: "Semantic" },
];

export function TopUtilityBar({
  query,
  onQueryChange,
  searchMode,
  onSearchModeChange,
  needsReviewOnly,
  onToggleNeedsReview,
  onOpenUpload,
  health,
  searchInputRef,
}: TopUtilityBarProps) {
  const [localQuery, setLocalQuery] = useState(query);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    setLocalQuery(query);
  }, [query]);

  const handleInputChange = (next: string) => {
    setLocalQuery(next);
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => {
      onQueryChange(next);
    }, 280);
  };

  useEffect(() => {
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, []);

  const isHealthy =
    health?.status === "ok" &&
    health.database === "up" &&
    health.redis === "up";

  return (
    <header className="sticky top-0 z-30 border-b border-[#E5E2DC] bg-white">
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
        {/* Brand + System Health */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2.5">
            <svg
              width="26"
              height="26"
              viewBox="0 0 28 28"
              fill="none"
              aria-hidden="true"
              className="shrink-0"
            >
              <rect
                x="1.5"
                y="1.5"
                width="25"
                height="25"
                rx="5"
                fill="#1E3A8A"
              />
              <path
                d="M8 9H20M8 14H16M8 19H13"
                stroke="#F7F6F2"
                strokeWidth="2"
                strokeLinecap="round"
              />
              <circle cx="19.5" cy="18.5" r="2.5" fill="#FBBF24" />
            </svg>
            <div className="leading-tight">
              <span className="block text-[15px] font-bold tracking-tight text-[#18181B]">
                LedgerLens
              </span>
              <span className="block font-mono text-[10px] uppercase tracking-widest text-[#636059]">
                Audit Workstation
              </span>
            </div>
          </div>

          <div
            className="hidden items-center gap-1.5 rounded border border-[#E5E2DC] bg-[#F7F6F2] px-2 py-1 text-[11px] text-[#636059] sm:inline-flex"
            title={`API: ${health?.status ?? "checking"} | DB: ${health?.database ?? "..."} | Redis: ${health?.redis ?? "..."}`}
          >
            <span
              className={`h-2 w-2 rounded-full ${
                health === null
                  ? "bg-[#9CA3AF] animate-pulse"
                  : isHealthy
                    ? "bg-[#0F5132]"
                    : "bg-[#B91C1C]"
              }`}
            />
            <span className="font-mono text-[10px]">
              {health === null
                ? "CHK"
                : isHealthy
                  ? "DB·REDIS UP"
                  : "DEGRADED"}
            </span>
          </div>
        </div>

        {/* Center Search + Mode + Needs Review Filter */}
        <div className="flex flex-1 flex-wrap items-center justify-center gap-2 max-w-2xl">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#636059]" />
            <input
              ref={searchInputRef}
              type="text"
              value={localQuery}
              onChange={(e) => handleInputChange(e.target.value)}
              placeholder="Search invoices, suppliers, amounts, or OCR text… ( / )"
              aria-label="Search documents"
              className="w-full rounded-md border border-[#E5E2DC] bg-[#F7F6F2] py-1.5 pl-9 pr-8 text-[13px] text-[#18181B] placeholder:text-[#636059]/75 focus:border-[#1E3A8A] focus:bg-white focus:outline-none"
            />
            {localQuery && (
              <button
                type="button"
                onClick={() => {
                  if (timerRef.current) clearTimeout(timerRef.current);
                  setLocalQuery("");
                  onQueryChange("");
                }}
                aria-label="Clear search"
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#636059] hover:text-[#18181B]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          <div
            className="inline-flex rounded-md border border-[#E5E2DC] bg-[#F7F6F2] p-0.5"
            role="group"
            aria-label="Search mode"
          >
            {MODES.map((m) => {
              const active = searchMode === m.value;
              return (
                <button
                  key={m.value}
                  type="button"
                  onClick={() => onSearchModeChange(m.value)}
                  className={`rounded px-2.5 py-1 text-[12px] font-medium transition-colors ${
                    active
                      ? "bg-white text-[#1E3A8A] shadow-xs"
                      : "text-[#636059] hover:text-[#18181B]"
                  }`}
                >
                  {m.label}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            onClick={onToggleNeedsReview}
            aria-pressed={needsReviewOnly}
            className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-[12px] font-medium transition-colors ${
              needsReviewOnly
                ? "border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]"
                : "border-[#E5E2DC] bg-white text-[#636059] hover:bg-[#F7F6F2] hover:text-[#18181B]"
            }`}
          >
            <AlertCircle className="h-3.5 w-3.5" />
            Needs Review
          </button>
        </div>

        {/* Upload CTA */}
        <button
          type="button"
          onClick={onOpenUpload}
          className="inline-flex items-center gap-2 rounded-md bg-[#1E3A8A] px-3.5 py-1.5 text-[13px] font-medium text-white transition-colors hover:bg-[#1E3A8A]/90 focus:outline-none focus:ring-2 focus:ring-[#1E3A8A]/40"
        >
          <Upload className="h-3.5 w-3.5" />
          Upload Batch
        </button>
      </div>
    </header>
  );
}
