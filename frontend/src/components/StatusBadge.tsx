import type { DocumentStatus } from "@/lib/types";

const STATUS_STYLES: Record<
  string,
  { label: string; bg: string; text: string; border: string; dot: string }
> = {
  completed: {
    label: "Completed",
    bg: "bg-[#ECFDF5]",
    text: "text-[#0F5132]",
    border: "border-[#A7F3D0]",
    dot: "bg-[#0F5132]",
  },
  needs_review: {
    label: "Needs Review",
    bg: "bg-[#FFFBEB]",
    text: "text-[#B45309]",
    border: "border-[#FDE68A]",
    dot: "bg-[#B45309]",
  },
  failed: {
    label: "Failed",
    bg: "bg-[#FEF2F2]",
    text: "text-[#B91C1C]",
    border: "border-[#FECACA]",
    dot: "bg-[#B91C1C]",
  },
  processing: {
    label: "Processing",
    bg: "bg-[#EFF6FF]",
    text: "text-[#1D4ED8]",
    border: "border-[#BFDBFE]",
    dot: "bg-[#1D4ED8]",
  },
  pending: {
    label: "Pending",
    bg: "bg-[#EFF6FF]",
    text: "text-[#1D4ED8]",
    border: "border-[#BFDBFE]",
    dot: "bg-[#1D4ED8]",
  },
};

export function StatusPill({ status }: { status: DocumentStatus }) {
  const style = STATUS_STYLES[status] ?? {
    label: status,
    bg: "bg-[#F4F3EF]",
    text: "text-[#636059]",
    border: "border-[#E5E2DC]",
    dot: "bg-[#636059]",
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-[11px] font-medium border ${style.bg} ${style.text} ${style.border}`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${style.dot} ${
          status === "processing" || status === "pending" ? "animate-pulse" : ""
        }`}
      />
      {style.label}
    </span>
  );
}

export function FileTypeBadge({ fileType }: { fileType?: string | null }) {
  const normalized = (fileType || "").toLowerCase();
  let tag = "DOC";
  if (normalized === "pdf") tag = "PDF";
  else if (["jpg", "jpeg", "png", "tif", "tiff"].includes(normalized)) tag = "IMG";
  else if (["xlsx", "xls"].includes(normalized)) tag = "XLS";
  else if (normalized === "csv") tag = "CSV";

  return (
    <span className="inline-flex items-center rounded border border-[#E5E2DC] bg-[#F7F6F2] px-1.5 py-0.5 font-mono text-[10px] font-semibold tracking-wider text-[#636059]">
      {tag}
    </span>
  );
}
