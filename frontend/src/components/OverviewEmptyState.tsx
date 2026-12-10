"use client";

import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  FileSpreadsheet,
  FileUp,
  Keyboard,
  XCircle,
} from "lucide-react";
import type { DocumentSummary } from "@/lib/types";

interface OverviewEmptyStateProps {
  documents: DocumentSummary[];
  onOpenUploadWithFiles: (files?: File[]) => void;
}

export function OverviewEmptyState({
  documents,
  onOpenUploadWithFiles,
}: OverviewEmptyStateProps) {
  const [isDragging, setIsDragging] = useState(false);

  const totalCount = documents.length;
  const verifiedCount = documents.filter((d) => d.status === "completed").length;
  const reviewCount = documents.filter(
    (d) => d.status === "needs_review" || d.needs_review
  ).length;
  const failedCount = documents.filter((d) => d.status === "failed").length;

  const kpis = [
    {
      label: "Total Documents",
      value: totalCount,
      icon: FileSpreadsheet,
      tone: "text-[#18181B]",
      bg: "bg-white",
    },
    {
      label: "Verified Clean",
      value: verifiedCount,
      icon: CheckCircle2,
      tone: "text-[#0F5132]",
      bg: "bg-[#ECFDF5]/60",
    },
    {
      label: "Needs Review",
      value: reviewCount,
      icon: AlertTriangle,
      tone: "text-[#B45309]",
      bg: "bg-[#FFFBEB]/70",
    },
    {
      label: "Failed",
      value: failedCount,
      icon: XCircle,
      tone: "text-[#B91C1C]",
      bg: "bg-[#FEF2F2]/70",
    },
  ];

  return (
    <section className="flex flex-1 flex-col gap-5">
      {/* 4-Metric KPI Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {kpis.map((kpi) => {
          const Icon = kpi.icon;
          return (
            <div
              key={kpi.label}
              className={`ledger-card rounded-lg px-4 py-3.5 ${kpi.bg}`}
            >
              <div className="flex items-center justify-between text-[12px] text-[#636059]">
                <span>{kpi.label}</span>
                <Icon className={`h-4 w-4 ${kpi.tone}`} />
              </div>
              <p
                className={`mt-2 font-mono tabular-nums text-2xl font-semibold ${kpi.tone}`}
              >
                {kpi.value}
              </p>
            </div>
          );
        })}
      </div>

      {/* Quick Drag-and-Drop Upload Card */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setIsDragging(false);
          const files = Array.from(e.dataTransfer.files || []);
          if (files.length > 0) onOpenUploadWithFiles(files);
        }}
        className={`ledger-card flex flex-1 flex-col items-center justify-center rounded-lg border-2 border-dashed p-10 text-center transition-colors ${
          isDragging
            ? "border-[#1E3A8A] bg-[#EFF6FF]/60"
            : "border-[#D4CFC4] bg-white"
        }`}
      >
        <div className="flex h-12 w-12 items-center justify-center rounded-lg border border-[#E5E2DC] bg-[#F7F6F2] text-[#1E3A8A]">
          <FileUp className="h-6 w-6" />
        </div>
        <h2 className="mt-4 text-[16px] font-semibold text-[#18181B]">
          Select a document from the ledger or drop a batch here
        </h2>
        <p className="mt-1.5 max-w-md text-[13px] text-[#636059]">
          Upload digital or scanned PDFs, PNG/JPG/TIFF receipts, or Excel/CSV
          workbooks for Gemini structured extraction and Decimal cross-checks.
        </p>
        <button
          type="button"
          onClick={() => onOpenUploadWithFiles()}
          className="mt-5 inline-flex items-center gap-2 rounded-md bg-[#1E3A8A] px-4 py-2 text-[13px] font-medium text-white hover:bg-[#1E3A8A]/90"
        >
          <FileUp className="h-4 w-4" />
          Open Batch Uploader
        </button>

        {/* Keyboard Shortcut Hints */}
        <div className="mt-8 flex flex-wrap items-center justify-center gap-4 border-t border-[#E5E2DC] pt-4 text-[11px] text-[#636059]">
          <span className="inline-flex items-center gap-1.5">
            <Keyboard className="h-3.5 w-3.5" />
            Shortcuts:
          </span>
          <span>
            <kbd className="rounded border border-[#E5E2DC] bg-[#F7F6F2] px-1.5 py-0.5 font-mono text-[10px] text-[#18181B]">
              /
            </kbd>{" "}
            Focus search
          </span>
          <span>
            <kbd className="rounded border border-[#E5E2DC] bg-[#F7F6F2] px-1.5 py-0.5 font-mono text-[10px] text-[#18181B]">
              ↑ / ↓
            </kbd>{" "}
            Navigate ledger
          </span>
          <span>
            <kbd className="rounded border border-[#E5E2DC] bg-[#F7F6F2] px-1.5 py-0.5 font-mono text-[10px] text-[#18181B]">
              Esc
            </kbd>{" "}
            Close uploader
          </span>
        </div>
      </div>
    </section>
  );
}
