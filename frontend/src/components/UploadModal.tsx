"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  FileUp,
  Loader2,
  Trash2,
  X,
} from "lucide-react";
import { uploadDocuments } from "@/lib/api";
import type { UploadResponse } from "@/lib/types";

interface UploadModalProps {
  isOpen: boolean;
  initialFiles?: File[];
  onClose: () => void;
  onUploadComplete: (response: UploadResponse) => void;
}

const ACCEPTED_EXTENSIONS =
  ".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function UploadModal({
  isOpen,
  initialFiles,
  onClose,
  onUploadComplete,
}: UploadModalProps) {
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [isDragging, setIsDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [result, setResult] = useState<UploadResponse | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (isOpen && initialFiles && initialFiles.length > 0) {
      setSelectedFiles(initialFiles.slice(0, 20));
      setResult(null);
      setErrorMsg(null);
    }
  }, [isOpen, initialFiles]);

  if (!isOpen) return null;

  const appendFiles = (incoming: FileList | File[]) => {
    const arr = Array.from(incoming);
    if (!arr.length) return;
    setErrorMsg(null);
    setResult(null);
    setSelectedFiles((prev) => {
      const combined = [...prev];
      for (const f of arr) {
        const dup = combined.some(
          (existing) =>
            existing.name === f.name &&
            existing.size === f.size &&
            existing.lastModified === f.lastModified
        );
        if (!dup && combined.length < 20) {
          combined.push(f);
        }
      }
      return combined;
    });
  };

  const handleSubmit = async () => {
    if (selectedFiles.length === 0 || isUploading) return;
    setIsUploading(true);
    setErrorMsg(null);
    try {
      const res = await uploadDocuments(selectedFiles);
      setResult(res);
      setSelectedFiles([]);
      onUploadComplete(res);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Upload failed unexpectedly."
      );
    } finally {
      setIsUploading(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#18181B]/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Upload Document Batch"
    >
      <div className="ledger-card w-full max-w-2xl rounded-lg">
        {/* Modal Header */}
        <div className="flex items-center justify-between border-b border-[#E5E2DC] px-5 py-3.5">
          <div>
            <h2 className="text-[15px] font-semibold text-[#18181B]">
              Upload Document Batch
            </h2>
            <p className="text-[12px] text-[#636059]">
              Supports PDF (digital & scanned), JPG, PNG, TIFF, XLSX, XLS, and
              CSV — up to 20 files per batch.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="rounded p-1 text-[#636059] hover:bg-[#F7F6F2] hover:text-[#18181B]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4 p-5">
          {/* Dropzone */}
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setIsDragging(false);
              if (e.dataTransfer.files) appendFiles(e.dataTransfer.files);
            }}
            onClick={() => inputRef.current?.click()}
            className={`cursor-pointer rounded-md border-2 border-dashed px-6 py-8 text-center transition-colors ${
              isDragging
                ? "border-[#1E3A8A] bg-[#EFF6FF]/60"
                : "border-[#D4CFC4] bg-[#F7F6F2] hover:border-[#1E3A8A]/60"
            }`}
          >
            <input
              ref={inputRef}
              type="file"
              multiple
              accept={ACCEPTED_EXTENSIONS}
              onChange={(e) => {
                if (e.target.files) appendFiles(e.target.files);
                e.target.value = "";
              }}
              className="hidden"
            />
            <FileUp className="mx-auto h-7 w-7 text-[#1E3A8A]" />
            <p className="mt-2 text-[13px] font-medium text-[#18181B]">
              Drop financial documents here, or{" "}
              <span className="text-[#1E3A8A] underline underline-offset-2">
                browse files
              </span>
            </p>
            <p className="mt-1 font-mono text-[11px] text-[#636059]">
              Magic-byte & SHA-256 verification applied server-side
            </p>
          </div>

          {/* Selected Files Queue */}
          {selectedFiles.length > 0 && (
            <div className="rounded-md border border-[#E5E2DC] bg-white">
              <div className="flex items-center justify-between border-b border-[#E5E2DC] px-3 py-2 text-[12px] font-medium text-[#636059]">
                <span>Selected Files ({selectedFiles.length}/20)</span>
                <button
                  type="button"
                  onClick={() => setSelectedFiles([])}
                  className="text-[11px] text-[#B91C1C] hover:underline"
                >
                  Clear all
                </button>
              </div>
              <ul className="max-h-44 divide-y divide-[#E5E2DC] overflow-y-auto">
                {selectedFiles.map((file, idx) => (
                  <li
                    key={`${file.name}-${file.size}-${idx}`}
                    className="flex items-center justify-between px-3 py-2 text-[12px]"
                  >
                    <span className="truncate font-medium text-[#18181B]">
                      {file.name}
                    </span>
                    <div className="flex items-center gap-3 shrink-0">
                      <span className="font-mono tabular-nums text-[11px] text-[#636059]">
                        {formatBytes(file.size)}
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          setSelectedFiles((prev) =>
                            prev.filter((_, i) => i !== idx)
                          )
                        }
                        aria-label={`Remove ${file.name}`}
                        className="text-[#636059] hover:text-[#B91C1C]"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Error Banner */}
          {errorMsg && (
            <div className="flex items-start gap-2 rounded-md border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[12px] text-[#B91C1C]">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}

          {/* Upload Outcome Breakdown */}
          {result && (
            <div className="space-y-2 rounded-md border border-[#E5E2DC] bg-[#F7F6F2] p-3 text-[12px]">
              {result.uploaded.length > 0 && (
                <div>
                  <p className="mb-1 flex items-center gap-1.5 font-semibold text-[#0F5132]">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Accepted ({result.uploaded.length})
                  </p>
                  <ul className="space-y-1">
                    {result.uploaded.map((item) => (
                      <li
                        key={item.document_id}
                        className="flex items-center justify-between text-[#18181B]"
                      >
                        <span className="truncate">
                          {item.original_filename}
                        </span>
                        <span className="font-mono text-[11px] text-[#636059]">
                          {item.already_existed ? "already indexed" : item.status}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {result.rejected.length > 0 && (
                <div>
                  <p className="mb-1 flex items-center gap-1.5 font-semibold text-[#B91C1C]">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    Rejected ({result.rejected.length})
                  </p>
                  <ul className="space-y-1">
                    {result.rejected.map((item, idx) => (
                      <li key={`${item.filename}-${idx}`} className="text-[#B91C1C]">
                        <span className="font-medium">{item.filename}:</span>{" "}
                        {item.reason}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Modal Footer */}
        <div className="flex items-center justify-end gap-2 border-t border-[#E5E2DC] px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-[#E5E2DC] bg-white px-3.5 py-1.5 text-[13px] font-medium text-[#18181B] hover:bg-[#F7F6F2]"
          >
            Close
          </button>
          <button
            type="button"
            disabled={selectedFiles.length === 0 || isUploading}
            onClick={handleSubmit}
            className="inline-flex items-center gap-2 rounded-md bg-[#1E3A8A] px-4 py-1.5 text-[13px] font-medium text-white transition-colors hover:bg-[#1E3A8A]/90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isUploading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            {isUploading
              ? "Uploading & Queueing…"
              : `Upload ${selectedFiles.length || ""} File${selectedFiles.length === 1 ? "" : "s"}`}
          </button>
        </div>
      </div>
    </div>
  );
}
