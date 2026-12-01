"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { CheckCircle2, FileSpreadsheet, Play, Upload } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { StatusBadge } from "@/components/StatusBadges";
import { apiFetch } from "@/lib/api";
import type { ImportBatch, ImportPreviewResponse } from "@/lib/types";

export default function ImportsPage() {
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null);
  const [mappings, setMappings] = useState<Record<string, Record<string, string>>>({});
  const [batchName, setBatchName] = useState("");
  const [defaultCategory, setDefaultCategory] = useState("");
  const [batches, setBatches] = useState<ImportBatch[]>([]);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successBatch, setSuccessBatch] = useState<ImportBatch | null>(null);

  const loadBatches = useCallback(async () => {
    try {
      const list = await apiFetch<ImportBatch[]>("/imports/batches");
      setBatches(list);
    } catch {
      // handled gracefully
    }
  }, []);

  useEffect(() => {
    loadBatches();
  }, [loadBatches]);

  const handleFileChange = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const arr = Array.from(files);
    setSelectedFiles(arr);
    setError(null);
    setSuccessBatch(null);
    setLoadingPreview(true);
    try {
      const form = new FormData();
      arr.forEach((f) => form.append("files", f));
      const res = await apiFetch<ImportPreviewResponse>("/imports/preview", {
        method: "POST",
        body: form,
      });
      setPreview(res);
      const initMap: Record<string, Record<string, string>> = {};
      res.files.forEach((f) => {
        initMap[f.filename] = { ...f.suggested_mapping };
      });
      setMappings(initMap);
      if (!batchName) {
        setBatchName(
          arr.length === 1 ? arr[0].name.replace(/\.(csv|xlsx)$/i, "") : `Multi-file (${arr.length} files)`
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to preview files");
      setPreview(null);
    } finally {
      setLoadingPreview(false);
    }
  };

  const updateMapping = (filename: string, rawHeader: string, target: string) => {
    setMappings((prev) => ({
      ...prev,
      [filename]: {
        ...(prev[filename] || {}),
        [rawHeader]: target,
      },
    }));
  };

  const handleCommit = async () => {
    if (!preview) return;
    setCommitting(true);
    setError(null);
    try {
      const committed = await apiFetch<ImportBatch>("/imports/commit", {
        method: "POST",
        body: JSON.stringify({
          staging_id: preview.staging_id,
          batch_name: batchName || "LeadForge Import",
          default_category: defaultCategory || null,
          column_mappings: mappings,
        }),
      });
      setSuccessBatch(committed);
      setPreview(null);
      setSelectedFiles([]);
      setBatchName("");
      loadBatches();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Import commit failed");
    } finally {
      setCommitting(false);
    }
  };

  const startBatchDeepScan = async (batchId: string) => {
    try {
      await apiFetch("/jobs/scan", {
        method: "POST",
        body: JSON.stringify({ job_type: "deep_scan", batch_id: batchId }),
      });
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start batch scan");
    }
  };

  return (
    <AppShell
      title="Imports"
      subtitle="Lossless multi-file CSV / XLSX ingestion with automatic column detection"
    >
      {error && (
        <div className="mb-4 rounded border border-red-500/30 bg-red-500/10 px-4 py-3 text-xs text-red-300">
          {error}
        </div>
      )}

      {successBatch && (
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-300">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4" />
            <span>
              Imported <strong>{successBatch.name}</strong>: {successBatch.total_records} rows →{" "}
              <strong>{successBatch.unique_companies}</strong> unique companies (
              {successBatch.duplicate_records} duplicates merged).
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => startBatchDeepScan(successBatch.id)}
              className="inline-flex items-center gap-1 rounded bg-[#F97316] px-3 py-1 font-semibold text-[#0B0D10]"
            >
              <Play className="h-3 w-3" /> Launch Deep Scan
            </button>
            <Link href="/leads" className="rounded border border-emerald-500/40 px-3 py-1 hover:bg-emerald-500/10">
              Open Leads
            </Link>
          </div>
        </div>
      )}

      {/* Upload Zone */}
      <div className="mb-6 rounded-md border border-dashed border-[#323C4E] bg-[#11141A] p-6">
        <div className="flex flex-col items-center justify-center text-center">
          <Upload className="mb-3 h-7 w-7 text-[#F97316]" />
          <p className="text-sm font-medium text-white">
            Select one or multiple CSV / XLSX files
          </p>
          <p className="mt-1 text-xs text-[#9CA3AF]">
            All 37 Google Maps fields plus any extra columns are preserved verbatim in PostgreSQL JSONB.
          </p>
          <label className="mt-4 cursor-pointer rounded-md bg-[#F97316] px-4 py-2 text-xs font-semibold text-[#0B0D10] hover:bg-[#FB923C]">
            {loadingPreview ? "Parsing & Mapping Columns..." : "Choose CSV / XLSX Files"}
            <input
              type="file"
              multiple
              accept=".csv,.xlsx"
              className="hidden"
              onChange={(e) => handleFileChange(e.target.files)}
            />
          </label>
          {selectedFiles.length > 0 && (
            <p className="mt-2 text-xs text-[#9CA3AF]">
              Selected: {selectedFiles.map((f) => f.name).join(", ")}
            </p>
          )}
        </div>
      </div>

      {/* Preview & Column Mapping */}
      {preview && (
        <div className="mb-6 space-y-5 rounded-md border border-[#242B38] bg-[#11141A] p-5">
          <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#242B38] pb-4">
            <div className="grid flex-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-[#9CA3AF]">Import Batch Name</label>
                <input
                  type="text"
                  value={batchName}
                  onChange={(e) => setBatchName(e.target.value)}
                  className="w-full rounded border border-[#242B38] bg-[#0B0D10] px-3 py-1.5 text-sm text-white outline-none focus:border-[#F97316]"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-[#9CA3AF]">
                  Default Category (optional)
                </label>
                <input
                  type="text"
                  value={defaultCategory}
                  onChange={(e) => setDefaultCategory(e.target.value)}
                  placeholder="e.g. Roofing contractor"
                  className="w-full rounded border border-[#242B38] bg-[#0B0D10] px-3 py-1.5 text-sm text-white outline-none focus:border-[#F97316]"
                />
              </div>
            </div>
            <button
              onClick={handleCommit}
              disabled={committing}
              className="rounded-md bg-[#F97316] px-5 py-2 text-xs font-semibold text-[#0B0D10] hover:bg-[#FB923C] disabled:opacity-50"
            >
              {committing ? "Importing & Deduplicating..." : "Confirm & Import Batch"}
            </button>
          </div>

          {preview.files.map((file) => (
            <div key={file.filename} className="space-y-3 rounded border border-[#242B38] bg-[#0B0D10] p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-sm font-medium text-white">
                  <FileSpreadsheet className="h-4 w-4 text-[#F97316]" />
                  {file.filename}
                </div>
                <span className="font-mono-tabular text-xs text-[#9CA3AF]">
                  {file.row_count} rows · {file.headers.length} columns · {file.format.toUpperCase()}
                </span>
              </div>

              {/* Column Mapping Grid */}
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {file.headers.map((header) => {
                  const currentVal = mappings[file.filename]?.[header] || `extra:${header}`;
                  return (
                    <div
                      key={header}
                      className="flex items-center justify-between gap-2 rounded border border-[#242B38] bg-[#11141A] px-2.5 py-1.5"
                    >
                      <span className="truncate text-xs text-[#D1D5DB]" title={header}>
                        {header}
                      </span>
                      <select
                        value={currentVal}
                        onChange={(e) => updateMapping(file.filename, header, e.target.value)}
                        className="max-w-[165px] rounded border border-[#242B38] bg-[#0B0D10] px-2 py-1 text-[11px] text-white outline-none focus:border-[#F97316]"
                      >
                        <option value={`extra:${header}`}>Preserve as Extra ({header})</option>
                        <option value="ignore">Raw Only (No Map)</option>
                        {preview.canonical_fields.map((cf) => (
                          <option key={cf} value={cf}>
                            → {cf}
                          </option>
                        ))}
                      </select>
                    </div>
                  );
                })}
              </div>

              {/* Sample Table Preview */}
              {file.sample_rows.length > 0 && (
                <div className="overflow-x-auto rounded border border-[#242B38]">
                  <table className="w-full text-left text-[11px]">
                    <thead className="border-b border-[#242B38] bg-[#11141A] text-[#9CA3AF]">
                      <tr>
                        {file.headers.slice(0, 8).map((h) => (
                          <th key={h} className="whitespace-nowrap px-2.5 py-2">
                            {h}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#242B38]/60">
                      {file.sample_rows.slice(0, 4).map((r, i) => (
                        <tr key={i} className="hover:bg-[#161A22]">
                          {file.headers.slice(0, 8).map((h) => (
                            <td key={h} className="max-w-[180px] truncate px-2.5 py-1.5 text-[#D1D5DB]">
                              {r[h] || "—"}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Batch History */}
      <section className="rounded-md border border-[#242B38] bg-[#11141A]">
        <div className="border-b border-[#242B38] px-4 py-3">
          <h2 className="text-sm font-semibold text-white">Import History</h2>
        </div>
        {batches.length === 0 ? (
          <div className="p-8 text-center text-xs text-[#6B7280]">No import batches recorded yet.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#242B38] text-[11px] uppercase text-[#6B7280]">
                <tr>
                  <th className="px-4 py-2.5">Batch Name</th>
                  <th className="px-3 py-2.5">Files</th>
                  <th className="px-3 py-2.5 text-right">Records</th>
                  <th className="px-3 py-2.5 text-right">Unique</th>
                  <th className="px-3 py-2.5 text-right">Duplicates</th>
                  <th className="px-3 py-2.5 text-right">Contacts</th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-4 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#242B38]/70">
                {batches.map((b) => (
                  <tr key={b.id} className="hover:bg-[#161A22]">
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-white">{b.name}</div>
                      <div className="text-[11px] text-[#6B7280]">
                        {new Date(b.created_at).toLocaleString()}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-[#9CA3AF]">
                      {(b.source_files || []).map((f) => f.filename).join(", ") || "—"}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono-tabular text-white">{b.total_records}</td>
                    <td className="px-3 py-2.5 text-right font-mono-tabular text-white">{b.unique_companies}</td>
                    <td className="px-3 py-2.5 text-right font-mono-tabular text-[#9CA3AF]">{b.duplicate_records}</td>
                    <td className="px-3 py-2.5 text-right font-mono-tabular text-[#D1D5DB]">{b.contacts_found}</td>
                    <td className="px-3 py-2.5">
                      <StatusBadge status={b.status} />
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <div className="inline-flex gap-2">
                        <button
                          onClick={() => startBatchDeepScan(b.id)}
                          className="rounded border border-[#F97316]/40 bg-[#F97316]/10 px-2.5 py-1 text-[11px] font-medium text-[#FB923C] hover:bg-[#F97316]/20"
                        >
                          Deep Scan
                        </button>
                        <Link
                          href={`/leads?batch_id=${b.id}`}
                          className="rounded border border-[#242B38] px-2.5 py-1 text-[11px] text-[#D1D5DB] hover:bg-[#1D232E]"
                        >
                          View Leads
                        </Link>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </AppShell>
  );
}
