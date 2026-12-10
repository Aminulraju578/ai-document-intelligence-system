"use client";

import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileText,
  History,
  Loader2,
  Plus,
  RefreshCw,
  Save,
  Trash2,
} from "lucide-react";
import { FileTypeBadge, StatusPill } from "@/components/StatusBadge";
import { correctDocument, reprocessDocument } from "@/lib/api";
import type {
  DocumentCorrectionPayload,
  DocumentDetail,
  LineItemCorrectionInput,
} from "@/lib/types";

interface DocumentInspectorProps {
  document: DocumentDetail;
  onDocumentUpdated: (updated: DocumentDetail) => void;
  onReprocessStarted: () => void;
  onNotify: (type: "success" | "error", message: string) => void;
}

interface EditableLineItem {
  description: string;
  quantity: string;
  unit_price: string;
  line_total: string;
}

interface InvoiceFormState {
  invoice_number: string;
  invoice_date: string;
  supplier_name: string;
  customer_name: string;
  currency: string;
  subtotal: string;
  tax: string;
  total: string;
  line_items: EditableLineItem[];
}

function toStr(val: string | number | null | undefined): string {
  if (val === null || val === undefined) return "";
  return String(val);
}

function parseOptionalNum(val: string): number | null {
  const trimmed = val.trim();
  if (!trimmed) return null;
  const n = Number(trimmed);
  return Number.isNaN(n) ? null : n;
}

function toNullIfEmpty(val: string): string | null {
  const trimmed = val.trim();
  return trimmed ? trimmed : null;
}

function buildInitialForm(doc: DocumentDetail): InvoiceFormState {
  const inv = doc.extracted_invoice;
  return {
    invoice_number: toStr(inv?.invoice_number),
    invoice_date: toStr(inv?.invoice_date),
    supplier_name: toStr(inv?.supplier_name),
    customer_name: toStr(inv?.customer_name),
    currency: toStr(inv?.currency),
    subtotal: toStr(inv?.subtotal),
    tax: toStr(inv?.tax),
    total: toStr(inv?.total),
    line_items: (inv?.line_items ?? []).map((item) => ({
      description: toStr(item.description),
      quantity: toStr(item.quantity),
      unit_price: toStr(item.unit_price),
      line_total: toStr(item.line_total),
    })),
  };
}

export function DocumentInspector({
  document,
  onDocumentUpdated,
  onReprocessStarted,
  onNotify,
}: DocumentInspectorProps) {
  const [activeTab, setActiveTab] = useState<"text" | "history">("text");
  const [form, setForm] = useState<InvoiceFormState>(() =>
    buildInitialForm(document)
  );
  const [isSaving, setIsSaving] = useState(false);
  const [isReprocessing, setIsReprocessing] = useState(false);

  useEffect(() => {
    setForm(buildInitialForm(document));
  }, [document]);

  const flaggedFields = useMemo(() => {
    const map = new Map<string, { severity: string; notes: string[] }>();
    for (const err of document.validation_errors) {
      if (!err.field_name) continue;
      const existing = map.get(err.field_name);
      if (existing) {
        existing.notes.push(err.message);
        if (err.severity === "error") existing.severity = "error";
      } else {
        map.set(err.field_name, {
          severity: err.severity,
          notes: [err.message],
        });
      }
    }
    const conf = document.extracted_invoice?.confidence_notes ?? {};
    for (const [field, note] of Object.entries(conf)) {
      const existing = map.get(field);
      if (existing) {
        existing.notes.push(`AI note: ${note}`);
      } else {
        map.set(field, { severity: "warning", notes: [`AI note: ${note}`] });
      }
    }
    return map;
  }, [document]);

  const mathCheck = useMemo(() => {
    const lineTotals = form.line_items
      .map((li) => parseOptionalNum(li.line_total))
      .filter((n): n is number => n !== null);
    const lineSum =
      lineTotals.length > 0
        ? lineTotals.reduce((acc, v) => acc + v, 0)
        : null;

    const subtotal = parseOptionalNum(form.subtotal);
    const tax = parseOptionalNum(form.tax);
    const total = parseOptionalNum(form.total);

    const lineSumDelta =
      lineSum !== null && subtotal !== null
        ? Math.abs(lineSum - subtotal)
        : null;
    const expectedTotal =
      subtotal !== null ? subtotal + (tax ?? 0) : null;
    const totalDelta =
      expectedTotal !== null && total !== null
        ? Math.abs(expectedTotal - total)
        : null;

    return {
      lineSum,
      subtotal,
      tax,
      total,
      expectedTotal,
      lineSumOk: lineSumDelta === null ? null : lineSumDelta <= 0.01,
      totalOk:
        totalDelta === null
          ? null
          : tax === null && subtotal !== null && total !== null && Math.abs(subtotal - total) > 0.01
            ? false
            : totalDelta <= 0.01,
    };
  }, [form]);

  const rawLines = useMemo(() => {
    if (!document.raw_text) return [];
    return document.raw_text.split(/\r?\n/);
  }, [document.raw_text]);

  const canReprocess =
    document.status !== "pending" && document.status !== "processing";

  const handleReprocess = async () => {
    if (!canReprocess || isReprocessing) return;
    setIsReprocessing(true);
    try {
      await reprocessDocument(document.id);
      onNotify("success", "Document queued for reprocessing.");
      onReprocessStarted();
    } catch (err) {
      onNotify(
        "error",
        err instanceof Error ? err.message : "Failed to reprocess document."
      );
    } finally {
      setIsReprocessing(false);
    }
  };

  const handleSaveCorrections = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!document.extracted_invoice || isSaving) return;

    const lineItemsPayload: LineItemCorrectionInput[] = form.line_items.map(
      (li) => ({
        description: toNullIfEmpty(li.description),
        quantity: toNullIfEmpty(li.quantity),
        unit_price: toNullIfEmpty(li.unit_price),
        line_total: toNullIfEmpty(li.line_total),
      })
    );

    const payload: DocumentCorrectionPayload = {
      invoice_number: toNullIfEmpty(form.invoice_number),
      invoice_date: toNullIfEmpty(form.invoice_date),
      supplier_name: toNullIfEmpty(form.supplier_name),
      customer_name: toNullIfEmpty(form.customer_name),
      currency: toNullIfEmpty(form.currency),
      subtotal: toNullIfEmpty(form.subtotal),
      tax: toNullIfEmpty(form.tax),
      total: toNullIfEmpty(form.total),
      line_items: lineItemsPayload,
    };

    setIsSaving(true);
    try {
      const updated = await correctDocument(document.id, payload);
      onDocumentUpdated(updated);
      onNotify(
        "success",
        updated.needs_review
          ? "Saved corrections — validation flags still require attention."
          : "Corrections saved and verified clean."
      );
    } catch (err) {
      onNotify(
        "error",
        err instanceof Error ? err.message : "Failed to save corrections."
      );
    } finally {
      setIsSaving(false);
    }
  };

  const fieldRingClass = (fieldName: string) => {
    const flag = flaggedFields.get(fieldName);
    if (!flag) {
      return "border-[#E5E2DC] focus:border-[#1E3A8A]";
    }
    return flag.severity === "error"
      ? "border-[#FCA5A5] bg-[#FEF2F2]/40 focus:border-[#B91C1C]"
      : "border-[#FCD34D] bg-[#FFFBEB]/50 focus:border-[#B45309]";
  };

  return (
    <section className="flex min-w-0 flex-1 flex-col gap-4">
      {/* Top Action Header */}
      <div className="ledger-card flex flex-wrap items-center justify-between gap-3 rounded-lg px-5 py-3.5">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <FileTypeBadge fileType={document.file_type} />
            <h1 className="truncate text-[16px] font-semibold text-[#18181B]">
              {document.original_filename}
            </h1>
            <StatusPill status={document.status} />
            {document.extracted_invoice?.is_manually_corrected && (
              <span className="rounded border border-[#BFDBFE] bg-[#EFF6FF] px-2 py-0.5 text-[11px] font-medium text-[#1E3A8A]">
                Manually Corrected
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] text-[#636059]">
            <span>SHA256: {document.sha256_hash.slice(0, 12)}</span>
            <span>·</span>
            <span className="tabular-nums">
              {document.page_count} page{document.page_count === 1 ? "" : "s"}
            </span>
            <span>·</span>
            <span className="tabular-nums">
              {(document.file_size_bytes / 1024).toFixed(1)} KB
            </span>
          </div>
        </div>

        <button
          type="button"
          disabled={!canReprocess || isReprocessing}
          onClick={handleReprocess}
          className="inline-flex items-center gap-1.5 rounded-md border border-[#E5E2DC] bg-white px-3 py-1.5 text-[12px] font-medium text-[#18181B] transition-colors hover:bg-[#F7F6F2] disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isReprocessing ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <RefreshCw className="h-3.5 w-3.5" />
          )}
          Reprocess Job
        </button>
      </div>

      {/* Fatal Ingestion/Worker Error Strip */}
      {document.error_message && (
        <div className="flex items-start gap-2.5 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-[12px] text-[#B91C1C]">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <p className="font-semibold">Processing Error</p>
            <p className="mt-0.5 font-mono text-[11px]">
              {document.error_message}
            </p>
          </div>
        </div>
      )}

      {/* Validation Alert Strip */}
      {document.validation_errors.length > 0 && (
        <div className="grid gap-2 sm:grid-cols-2">
          {document.validation_errors.map((err) => {
            const isError = err.severity === "error";
            return (
              <div
                key={err.id}
                className={`rounded-lg border px-3.5 py-2.5 text-[12px] ${
                  isError
                    ? "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]"
                    : "border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 font-mono text-[11px] font-semibold">
                    {isError ? (
                      <AlertCircle className="h-3.5 w-3.5" />
                    ) : (
                      <AlertTriangle className="h-3.5 w-3.5" />
                    )}
                    {err.rule_code}
                  </span>
                  {err.field_name && (
                    <span className="rounded bg-white/75 px-1.5 py-0.5 font-mono text-[10px]">
                      {err.field_name}
                    </span>
                  )}
                </div>
                <p className="mt-1 leading-snug">{err.message}</p>
                {err.details && Object.keys(err.details).length > 0 && (
                  <pre className="mt-1.5 overflow-x-auto rounded bg-white/60 px-2 py-1 font-mono text-[10px]">
                    {JSON.stringify(err.details)}
                  </pre>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Split-Pane Body */}
      <div className="grid min-h-[540px] gap-4 xl:grid-cols-12">
        {/* Left Tabbed Pane: Extracted Text & Processing Audit */}
        <div className="ledger-card flex flex-col overflow-hidden rounded-lg xl:col-span-5">
          <div className="flex border-b border-[#E5E2DC] bg-[#F7F6F2]/70 px-2 pt-2">
            <button
              type="button"
              onClick={() => setActiveTab("text")}
              className={`inline-flex items-center gap-1.5 rounded-t-md px-3 py-2 text-[12px] font-medium transition-colors ${
                activeTab === "text"
                  ? "border border-b-0 border-[#E5E2DC] bg-white text-[#18181B]"
                  : "text-[#636059] hover:text-[#18181B]"
              }`}
            >
              <FileText className="h-3.5 w-3.5" />
              Extracted Text
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("history")}
              className={`inline-flex items-center gap-1.5 rounded-t-md px-3 py-2 text-[12px] font-medium transition-colors ${
                activeTab === "history"
                  ? "border border-b-0 border-[#E5E2DC] bg-white text-[#18181B]"
                  : "text-[#636059] hover:text-[#18181B]"
              }`}
            >
              <History className="h-3.5 w-3.5" />
              Processing Audit
              <span className="rounded bg-[#F7F6F2] px-1.5 py-0.5 font-mono text-[10px] text-[#636059]">
                {document.processing_history.length}
              </span>
            </button>
          </div>

          <div className="flex-1 overflow-auto p-4">
            {activeTab === "text" ? (
              rawLines.length === 0 ? (
                <p className="text-[12px] text-[#636059]">
                  No raw extracted text available yet.
                </p>
              ) : (
                <div className="font-mono text-[11px] leading-relaxed">
                  {rawLines.map((line, idx) => (
                    <div
                      key={idx}
                      className="grid grid-cols-[38px_1fr] gap-2 hover:bg-[#F7F6F2]"
                    >
                      <span className="select-none text-right tabular-nums text-[#636059]/60">
                        {idx + 1}
                      </span>
                      <span className="whitespace-pre-wrap break-words text-[#18181B]">
                        {line || " "}
                      </span>
                    </div>
                  ))}
                </div>
              )
            ) : document.processing_history.length === 0 ? (
              <p className="text-[12px] text-[#636059]">
                No processing audit events recorded.
              </p>
            ) : (
              <ol className="space-y-3 border-l border-[#E5E2DC] pl-4">
                {document.processing_history.map((item) => (
                  <li key={item.id} className="relative">
                    <span
                      className={`absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-white ${
                        item.status === "completed"
                          ? "bg-[#0F5132]"
                          : item.status === "failed"
                            ? "bg-[#B91C1C]"
                            : "bg-[#1D4ED8]"
                      }`}
                    />
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-semibold uppercase text-[#18181B]">
                        {item.stage} · {item.status}
                      </span>
                      <div className="flex items-center gap-2 font-mono tabular-nums text-[10px] text-[#636059]">
                        {item.duration_ms !== null && (
                          <span>{item.duration_ms} ms</span>
                        )}
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3 w-3" />
                          {new Date(item.created_at).toLocaleTimeString()}
                        </span>
                      </div>
                    </div>
                    {item.message && (
                      <p className="mt-0.5 text-[12px] text-[#636059]">
                        {item.message}
                      </p>
                    )}
                  </li>
                ))}
              </ol>
            )}
          </div>
        </div>

        {/* Right Editable Invoice Form */}
        <form
          onSubmit={handleSaveCorrections}
          className="ledger-card flex flex-col overflow-hidden rounded-lg xl:col-span-7"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E5E2DC] px-4 py-3">
            <div>
              <h2 className="text-[13px] font-semibold text-[#18181B]">
                Structured Invoice Fields
              </h2>
              <p className="text-[11px] text-[#636059]">
                Edit values and re-run Decimal validation & cross-verification.
              </p>
            </div>
            <button
              type="submit"
              disabled={!document.extracted_invoice || isSaving}
              className="inline-flex items-center gap-1.5 rounded-md bg-[#1E3A8A] px-3.5 py-1.5 text-[12px] font-medium text-white transition-colors hover:bg-[#1E3A8A]/90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isSaving ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Save className="h-3.5 w-3.5" />
              )}
              Save & Re-validate
            </button>
          </div>

          {!document.extracted_invoice ? (
            <div className="flex flex-1 items-center justify-center p-8 text-center text-[13px] text-[#636059]">
              {document.status === "pending" || document.status === "processing"
                ? "Extraction in progress — structured fields will appear here automatically."
                : "No extracted invoice data available for this document."}
            </div>
          ) : (
            <div className="flex-1 space-y-5 overflow-y-auto p-4">
              {/* Header Grid */}
              <div className="grid gap-3 sm:grid-cols-2">
                {(
                  [
                    { key: "invoice_number", label: "Invoice Number", mono: true },
                    { key: "invoice_date", label: "Invoice Date (YYYY-MM-DD)", mono: true },
                    { key: "supplier_name", label: "Supplier Name", mono: false },
                    { key: "customer_name", label: "Customer Name", mono: false },
                    { key: "currency", label: "Currency (ISO)", mono: true },
                    { key: "subtotal", label: "Subtotal", mono: true },
                    { key: "tax", label: "Tax", mono: true },
                    { key: "total", label: "Total", mono: true },
                  ] as const
                ).map(({ key, label, mono }) => {
                  const flag = flaggedFields.get(key);
                  return (
                    <div key={key}>
                      <label className="mb-1 block text-[11px] font-medium text-[#636059]">
                        {label}
                      </label>
                      <input
                        type="text"
                        value={form[key]}
                        onChange={(e) =>
                          setForm((prev) => ({
                            ...prev,
                            [key]: e.target.value,
                          }))
                        }
                        placeholder="null"
                        className={`w-full rounded-md border px-2.5 py-1.5 text-[13px] text-[#18181B] focus:outline-none ${
                          mono ? "font-mono tabular-nums" : ""
                        } ${fieldRingClass(key)}`}
                      />
                      {flag && (
                        <p
                          className={`mt-1 text-[11px] ${
                            flag.severity === "error"
                              ? "text-[#B91C1C]"
                              : "text-[#B45309]"
                          }`}
                        >
                          {flag.notes[0]}
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>

              {/* Live Math Indicator */}
              <div className="grid gap-2 rounded-md border border-[#E5E2DC] bg-[#F7F6F2] p-3 font-mono tabular-nums text-[11px] sm:grid-cols-2">
                <div className="flex items-center justify-between">
                  <span className="text-[#636059]">Line sum vs Subtotal:</span>
                  <span
                    className={`inline-flex items-center gap-1 font-semibold ${
                      mathCheck.lineSumOk === null
                        ? "text-[#636059]"
                        : mathCheck.lineSumOk
                          ? "text-[#0F5132]"
                          : "text-[#B91C1C]"
                    }`}
                  >
                    {mathCheck.lineSumOk === true && (
                      <CheckCircle2 className="h-3.5 w-3.5" />
                    )}
                    {mathCheck.lineSumOk === false && (
                      <AlertCircle className="h-3.5 w-3.5" />
                    )}
                    {mathCheck.lineSum !== null
                      ? `${mathCheck.lineSum.toFixed(2)} / ${
                          mathCheck.subtotal !== null
                            ? mathCheck.subtotal.toFixed(2)
                            : "null"
                        }`
                      : "N/A"}
                  </span>
                </div>

                <div className="flex items-center justify-between">
                  <span className="text-[#636059]">Subtotal + Tax vs Total:</span>
                  <span
                    className={`inline-flex items-center gap-1 font-semibold ${
                      mathCheck.totalOk === null
                        ? "text-[#636059]"
                        : mathCheck.totalOk
                          ? "text-[#0F5132]"
                          : "text-[#B91C1C]"
                    }`}
                  >
                    {mathCheck.totalOk === true && (
                      <CheckCircle2 className="h-3.5 w-3.5" />
                    )}
                    {mathCheck.totalOk === false && (
                      <AlertCircle className="h-3.5 w-3.5" />
                    )}
                    {mathCheck.expectedTotal !== null
                      ? `${mathCheck.expectedTotal.toFixed(2)} / ${
                          mathCheck.total !== null
                            ? mathCheck.total.toFixed(2)
                            : "null"
                        }`
                      : "N/A"}
                  </span>
                </div>
              </div>

              {/* Editable Line Items Table */}
              <div>
                <div className="mb-2 flex items-center justify-between">
                  <h3 className="text-[12px] font-semibold text-[#18181B]">
                    Line Items ({form.line_items.length})
                  </h3>
                  <button
                    type="button"
                    onClick={() =>
                      setForm((prev) => ({
                        ...prev,
                        line_items: [
                          ...prev.line_items,
                          {
                            description: "",
                            quantity: "",
                            unit_price: "",
                            line_total: "",
                          },
                        ],
                      }))
                    }
                    className="inline-flex items-center gap-1 rounded border border-[#E5E2DC] bg-white px-2 py-1 text-[11px] font-medium text-[#1E3A8A] hover:bg-[#F7F6F2]"
                  >
                    <Plus className="h-3 w-3" />
                    Add Row
                  </button>
                </div>

                <div className="overflow-x-auto rounded-md border border-[#E5E2DC]">
                  <table className="w-full border-collapse text-left text-[12px]">
                    <thead className="border-b border-[#E5E2DC] bg-[#F7F6F2] text-[11px] font-medium text-[#636059]">
                      <tr>
                        <th className="px-2.5 py-2">Description</th>
                        <th className="w-20 px-2 py-2 text-right">Qty</th>
                        <th className="w-24 px-2 py-2 text-right">Unit Price</th>
                        <th className="w-24 px-2 py-2 text-right">Line Total</th>
                        <th className="w-9 px-2 py-2" />
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E5E2DC]">
                      {form.line_items.length === 0 ? (
                        <tr>
                          <td
                            colSpan={5}
                            className="px-3 py-4 text-center text-[12px] text-[#636059]"
                          >
                            No line items extracted.
                          </td>
                        </tr>
                      ) : (
                        form.line_items.map((item, idx) => (
                          <tr key={idx}>
                            <td className="p-1.5">
                              <input
                                type="text"
                                value={item.description}
                                onChange={(e) =>
                                  setForm((prev) => {
                                    const next = [...prev.line_items];
                                    next[idx] = {
                                      ...next[idx],
                                      description: e.target.value,
                                    };
                                    return { ...prev, line_items: next };
                                  })
                                }
                                placeholder="Item description"
                                className="w-full rounded border border-[#E5E2DC] px-2 py-1 text-[12px] focus:border-[#1E3A8A] focus:outline-none"
                              />
                            </td>
                            {(["quantity", "unit_price", "line_total"] as const).map(
                              (col) => (
                                <td key={col} className="p-1.5">
                                  <input
                                    type="text"
                                    value={item[col]}
                                    onChange={(e) =>
                                      setForm((prev) => {
                                        const next = [...prev.line_items];
                                        next[idx] = {
                                          ...next[idx],
                                          [col]: e.target.value,
                                        };
                                        return { ...prev, line_items: next };
                                      })
                                    }
                                    placeholder="null"
                                    className={`w-full rounded border px-2 py-1 text-right font-mono tabular-nums text-[12px] focus:outline-none ${fieldRingClass(
                                      `line_items[${idx}].${col}`
                                    )}`}
                                  />
                                </td>
                              )
                            )}
                            <td className="p-1.5 text-center">
                              <button
                                type="button"
                                aria-label={`Remove line item ${idx + 1}`}
                                onClick={() =>
                                  setForm((prev) => ({
                                    ...prev,
                                    line_items: prev.line_items.filter(
                                      (_, i) => i !== idx
                                    ),
                                  }))
                                }
                                className="rounded p-1 text-[#636059] hover:bg-[#FEF2F2] hover:text-[#B91C1C]"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
        </form>
      </div>
    </section>
  );
}
