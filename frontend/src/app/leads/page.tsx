"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  BookmarkPlus,
  Columns,
  Download,
  ExternalLink,
  Play,
  Search,
  SlidersHorizontal,
  Trash2,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ConfidenceBadge, ScoreMeter, StatusBadge } from "@/components/StatusBadges";
import { apiDownload, apiFetch, safeHref } from "@/lib/api";
import type { CompanyListResponse, CompanyRow } from "@/lib/types";

const ALL_COLUMNS = [
  { key: "business", label: "Business" },
  { key: "category", label: "Category" },
  { key: "location", label: "Location" },
  { key: "website", label: "Website" },
  { key: "phone", label: "Phone" },
  { key: "email", label: "Email" },
  { key: "instagram", label: "Instagram" },
  { key: "facebook", label: "Facebook" },
  { key: "linkedin", label: "LinkedIn" },
  { key: "tiktok", label: "TikTok" },
  { key: "telegram", label: "Telegram" },
  { key: "whatsapp", label: "WhatsApp" },
  { key: "viber", label: "Viber" },
  { key: "lead_score", label: "Lead Score" },
  { key: "confidence", label: "Confidence" },
  { key: "sources", label: "Sources" },
];

interface SavedFilterItem {
  id: string;
  name: string;
  filter_payload: Record<string, string>;
}

interface ExportPresetItem {
  id: string;
  name: string;
  format: "csv" | "xlsx" | "json";
  options: { include_normalized: boolean; include_original: boolean; include_provenance: boolean };
}

function LeadsContent() {
  const searchParams = useSearchParams();
  const initialBatchId = searchParams.get("batch_id") || "";

  const [data, setData] = useState<CompanyListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [q, setQ] = useState("");
  const [websiteFilter, setWebsiteFilter] = useState("all");
  const [emailFilter, setEmailFilter] = useState("all");
  const [phoneFilter, setPhoneFilter] = useState("all");
  const [socialFilter, setSocialFilter] = useState("all");
  const [category, setCategory] = useState("");
  const [country, setCountry] = useState("");
  const [minRating, setMinRating] = useState("");
  const [minScore, setMinScore] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [batchId, setBatchId] = useState(initialBatchId);
  const [sortBy, setSortBy] = useState("created_at");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);

  const [facets, setFacets] = useState<{ categories: string[]; countries: string[] }>({
    categories: [],
    countries: [],
  });
  const [visibleCols, setVisibleCols] = useState<Set<string>>(
    () => new Set(ALL_COLUMNS.map((c) => c.key))
  );
  const [showColMenu, setShowColMenu] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  const [savedFilters, setSavedFilters] = useState<SavedFilterItem[]>([]);
  const [newFilterName, setNewFilterName] = useState("");

  const [showExportPanel, setShowExportPanel] = useState(false);
  const [exportFormat, setExportFormat] = useState<"csv" | "xlsx" | "json">("csv");
  const [incNormalized, setIncNormalized] = useState(true);
  const [incOriginal, setIncOriginal] = useState(false);
  const [incProvenance, setIncProvenance] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [presets, setPresets] = useState<ExportPresetItem[]>([]);
  const [presetName, setPresetName] = useState("");

  const buildQueryString = useCallback(() => {
    const p = new URLSearchParams();
    p.set("page", String(page));
    p.set("page_size", "25");
    p.set("sort_by", sortBy);
    p.set("sort_dir", sortDir);
    if (q.trim()) p.set("q", q.trim());
    if (websiteFilter !== "all") p.set("website_filter", websiteFilter);
    if (emailFilter !== "all") p.set("email_filter", emailFilter);
    if (phoneFilter !== "all") p.set("phone_filter", phoneFilter);
    if (socialFilter !== "all") p.set("social_filter", socialFilter);
    if (category) p.set("category", category);
    if (country) p.set("country", country);
    if (minRating) p.set("min_rating", minRating);
    if (minScore) p.set("min_score", minScore);
    if (statusFilter) p.set("processing_status", statusFilter);
    if (batchId) p.set("batch_id", batchId);
    return p.toString();
  }, [
    page,
    sortBy,
    sortDir,
    q,
    websiteFilter,
    emailFilter,
    phoneFilter,
    socialFilter,
    category,
    country,
    minRating,
    minScore,
    statusFilter,
    batchId,
  ]);

  const loadCompanies = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<CompanyListResponse>(`/companies?${buildQueryString()}`);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load leads");
    } finally {
      setLoading(false);
    }
  }, [buildQueryString]);

  useEffect(() => {
    loadCompanies();
  }, [loadCompanies]);

  useEffect(() => {
    apiFetch<{ categories: string[]; countries: string[] }>("/companies/meta/facets")
      .then(setFacets)
      .catch(() => undefined);
    apiFetch<SavedFilterItem[]>("/companies/filters/saved")
      .then(setSavedFilters)
      .catch(() => undefined);
    apiFetch<ExportPresetItem[]>("/exports/presets")
      .then(setPresets)
      .catch(() => undefined);
  }, []);

  const toggleCol = (key: string) => {
    setVisibleCols((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const toggleSelectAll = () => {
    if (!data?.items.length) return;
    if (selectedIds.size === data.items.length) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(data.items.map((i) => i.id)));
    }
  };

  const toggleSelectOne = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const launchBulkScan = async (mode: "deep_scan" | "quick_scan" | "refresh_scan") => {
    setNotice(null);
    setError(null);
    try {
      const payload: Record<string, unknown> = { job_type: mode };
      if (selectedIds.size > 0) {
        payload.company_ids = Array.from(selectedIds);
      } else if (batchId) {
        payload.batch_id = batchId;
      }
      const res = await apiFetch<{ id: string; total_items: number }>("/jobs/scan", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setNotice(`Queued ${mode} for ${res.total_items} company(ies).`);
      setSelectedIds(new Set());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to queue scan");
    }
  };

  const handleSaveFilter = async () => {
    if (!newFilterName.trim()) return;
    try {
      const created = await apiFetch<SavedFilterItem>("/companies/filters/saved", {
        method: "POST",
        body: JSON.stringify({
          name: newFilterName.trim(),
          filter_payload: {
            q,
            websiteFilter,
            emailFilter,
            phoneFilter,
            socialFilter,
            category,
            country,
            minRating,
            minScore,
            statusFilter,
          },
        }),
      });
      setSavedFilters((prev) => [created, ...prev]);
      setNewFilterName("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save filter");
    }
  };

  const applySavedFilter = (fp: Record<string, string>) => {
    setQ(fp.q || "");
    setWebsiteFilter(fp.websiteFilter || "all");
    setEmailFilter(fp.emailFilter || "all");
    setPhoneFilter(fp.phoneFilter || "all");
    setSocialFilter(fp.socialFilter || "all");
    setCategory(fp.category || "");
    setCountry(fp.country || "");
    setMinRating(fp.minRating || "");
    setMinScore(fp.minScore || "");
    setStatusFilter(fp.statusFilter || "");
    setPage(1);
  };

  const handleExport = async () => {
    setExporting(true);
    setError(null);
    try {
      await apiDownload(
        "/exports/download",
        {
          format: exportFormat,
          include_normalized: incNormalized,
          include_original: incOriginal,
          include_provenance: incProvenance,
          q: q.trim() || null,
          website_filter: websiteFilter !== "all" ? websiteFilter : null,
          email_filter: emailFilter !== "all" ? emailFilter : null,
          phone_filter: phoneFilter !== "all" ? phoneFilter : null,
          social_filter: socialFilter !== "all" ? socialFilter : null,
          category: category || null,
          country: country || null,
          min_rating: minRating ? Number(minRating) : null,
          min_score: minScore ? Number(minScore) : null,
          processing_status: statusFilter || null,
          batch_id: batchId || null,
        },
        `leadforge_export.${exportFormat}`
      );
      setNotice(`Exported ${exportFormat.toUpperCase()} file.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed");
    } finally {
      setExporting(false);
    }
  };

  const saveExportPreset = async () => {
    if (!presetName.trim()) return;
    try {
      const created = await apiFetch<ExportPresetItem>("/exports/presets", {
        method: "POST",
        body: JSON.stringify({
          name: presetName.trim(),
          format: exportFormat,
          options: {
            include_normalized: incNormalized,
            include_original: incOriginal,
            include_provenance: incProvenance,
          },
        }),
      });
      setPresets((prev) => [created, ...prev]);
      setPresetName("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save preset");
    }
  };

  const renderSocialCell = (row: CompanyRow, platform: string) => {
    const items = row.socials?.[platform] || [];
    if (!items.length) return <span className="text-[#4B5563]">—</span>;
    const href = safeHref(items[0].url);
    return href ? (
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex items-center gap-1 text-sky-400 hover:underline"
      >
        {items[0].handle || platform}
        <ExternalLink className="h-3 w-3" />
      </a>
    ) : (
      <span>{items[0].handle || platform}</span>
    );
  };

  const renderMessengerCell = (row: CompanyRow, platform: string) => {
    const items = row.messengers?.[platform] || [];
    if (!items.length) return <span className="text-[#4B5563]">—</span>;
    const href = safeHref(items[0].public_link);
    return href ? (
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex items-center gap-1 text-emerald-400 hover:underline"
        title={items[0].status}
      >
        {items[0].identifier || "Link"}
        <ExternalLink className="h-3 w-3" />
      </a>
    ) : (
      <span className="text-emerald-400">{items[0].identifier || "Found"}</span>
    );
  };

  return (
    <AppShell
      title="Leads"
      subtitle={`${data?.total ?? 0} unique companies matching active filters`}
      actions={
        <>
          <div className="relative">
            <button
              onClick={() => setShowColMenu((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#242B38] bg-[#161A22] px-3 py-1.5 text-xs font-medium text-[#D1D5DB] hover:border-[#323C4E]"
            >
              <Columns className="h-3.5 w-3.5" />
              Columns
            </button>
            {showColMenu && (
              <div className="absolute right-0 z-30 mt-1.5 w-48 rounded-md border border-[#242B38] bg-[#11141A] p-2 shadow-xl">
                {ALL_COLUMNS.map((c) => (
                  <label
                    key={c.key}
                    className="flex cursor-pointer items-center gap-2 rounded px-2 py-1 text-xs text-[#D1D5DB] hover:bg-[#161A22]"
                  >
                    <input
                      type="checkbox"
                      checked={visibleCols.has(c.key)}
                      onChange={() => toggleCol(c.key)}
                      className="accent-[#F97316]"
                    />
                    {c.label}
                  </label>
                ))}
              </div>
            )}
          </div>
          <button
            onClick={() => setShowExportPanel((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#242B38] bg-[#161A22] px-3 py-1.5 text-xs font-medium text-[#D1D5DB] hover:border-[#323C4E]"
          >
            <Download className="h-3.5 w-3.5" />
            Export
          </button>
          <button
            onClick={() => launchBulkScan("deep_scan")}
            disabled={!data?.total}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#F97316] px-3.5 py-1.5 text-xs font-semibold text-[#0B0D10] hover:bg-[#FB923C] disabled:opacity-40"
          >
            <Play className="h-3.5 w-3.5" />
            {selectedIds.size > 0 ? `Deep Scan (${selectedIds.size})` : "Deep Scan All"}
          </button>
        </>
      }
    >
      {error && (
        <div className="mb-4 rounded border border-red-500/30 bg-red-500/10 px-4 py-2.5 text-xs text-red-300">
          {error}
        </div>
      )}
      {notice && (
        <div className="mb-4 flex items-center justify-between rounded border border-[#F97316]/30 bg-[#F97316]/10 px-4 py-2.5 text-xs text-[#FB923C]">
          <span>{notice}</span>
          <Link href="/processing" className="underline">
            Monitor Progress
          </Link>
        </div>
      )}

      {/* Export Config Drawer */}
      {showExportPanel && (
        <div className="mb-4 rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-white">
              Export Filtered Dataset ({data?.total ?? 0} companies)
            </h3>
            {presets.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] text-[#6B7280]">Presets:</span>
                {presets.map((pr) => (
                  <button
                    key={pr.id}
                    onClick={() => {
                      setExportFormat(pr.format);
                      setIncNormalized(Boolean(pr.options?.include_normalized ?? true));
                      setIncOriginal(Boolean(pr.options?.include_original ?? false));
                      setIncProvenance(Boolean(pr.options?.include_provenance ?? true));
                    }}
                    className="rounded border border-[#242B38] bg-[#161A22] px-2 py-0.5 text-[11px] text-[#D1D5DB] hover:border-[#F97316]"
                  >
                    {pr.name}
                  </button>
                ))}
              </div>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-4 text-xs">
            <select
              value={exportFormat}
              onChange={(e) => setExportFormat(e.target.value as "csv" | "xlsx" | "json")}
              className="rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-white"
            >
              <option value="csv">CSV (.csv)</option>
              <option value="xlsx">Excel (.xlsx)</option>
              <option value="json">JSON (.json)</option>
            </select>
            <label className="flex items-center gap-1.5 text-[#D1D5DB]">
              <input
                type="checkbox"
                checked={incNormalized}
                onChange={(e) => setIncNormalized(e.target.checked)}
                className="accent-[#F97316]"
              />
              Normalized Fields
            </label>
            <label className="flex items-center gap-1.5 text-[#D1D5DB]">
              <input
                type="checkbox"
                checked={incOriginal}
                onChange={(e) => setIncOriginal(e.target.checked)}
                className="accent-[#F97316]"
              />
              Original 37+ Fields
            </label>
            <label className="flex items-center gap-1.5 text-[#D1D5DB]">
              <input
                type="checkbox"
                checked={incProvenance}
                onChange={(e) => setIncProvenance(e.target.checked)}
                className="accent-[#F97316]"
              />
              Source, Status, Confidence &amp; Score
            </label>
            <button
              onClick={handleExport}
              disabled={exporting}
              className="rounded bg-[#F97316] px-4 py-1.5 font-semibold text-[#0B0D10] hover:bg-[#FB923C] disabled:opacity-50"
            >
              {exporting ? "Generating..." : `Download ${exportFormat.toUpperCase()}`}
            </button>
            <div className="ml-auto flex items-center gap-1.5">
              <input
                type="text"
                placeholder="Save preset name"
                value={presetName}
                onChange={(e) => setPresetName(e.target.value)}
                className="w-36 rounded border border-[#242B38] bg-[#0B0D10] px-2 py-1 text-xs text-white"
              />
              <button
                onClick={saveExportPreset}
                className="rounded border border-[#242B38] px-2.5 py-1 text-xs text-[#D1D5DB] hover:border-[#F97316]"
              >
                Save Preset
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Filter Bar */}
      <div className="mb-4 space-y-3 rounded-md border border-[#242B38] bg-[#11141A] p-3.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative min-w-[220px] flex-1">
            <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-[#6B7280]" />
            <input
              type="text"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setPage(1);
              }}
              placeholder="Search business, domain, phone, email, city..."
              className="w-full rounded border border-[#242B38] bg-[#0B0D10] py-1.5 pl-8 pr-3 text-xs text-white outline-none focus:border-[#F97316]"
            />
          </div>

          <select
            value={websiteFilter}
            onChange={(e) => {
              setWebsiteFilter(e.target.value);
              setPage(1);
            }}
            className="rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-xs text-[#D1D5DB]"
          >
            <option value="all">Website: All</option>
            <option value="missing">Without Website</option>
            <option value="has_website">With Website</option>
          </select>

          <select
            value={emailFilter}
            onChange={(e) => {
              setEmailFilter(e.target.value);
              setPage(1);
            }}
            className="rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-xs text-[#D1D5DB]"
          >
            <option value="all">Email: All</option>
            <option value="has_email">With Email</option>
            <option value="missing">Without Email</option>
          </select>

          <select
            value={phoneFilter}
            onChange={(e) => {
              setPhoneFilter(e.target.value);
              setPage(1);
            }}
            className="rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-xs text-[#D1D5DB]"
          >
            <option value="all">Phone: All</option>
            <option value="has_phone">With Phone</option>
            <option value="missing">Without Phone</option>
          </select>

          <select
            value={socialFilter}
            onChange={(e) => {
              setSocialFilter(e.target.value);
              setPage(1);
            }}
            className="rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-xs text-[#D1D5DB]"
          >
            <option value="all">Channels: All</option>
            <option value="has_socials">Has Social Profiles</option>
            <option value="multi_channel">Multi-Channel (Email+Phone+Social)</option>
          </select>

          <select
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setPage(1);
            }}
            className="max-w-[160px] rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-xs text-[#D1D5DB]"
          >
            <option value="">Category: All</option>
            {facets.categories.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <select
            value={country}
            onChange={(e) => {
              setCountry(e.target.value);
              setPage(1);
            }}
            className="rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-xs text-[#D1D5DB]"
          >
            <option value="">Country: All</option>
            {facets.countries.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <input
            type="number"
            placeholder="Min Score"
            value={minScore}
            onChange={(e) => {
              setMinScore(e.target.value);
              setPage(1);
            }}
            className="w-24 rounded border border-[#242B38] bg-[#0B0D10] px-2 py-1.5 text-xs text-white"
          />

          <input
            type="number"
            step="0.1"
            placeholder="Min Rating"
            value={minRating}
            onChange={(e) => {
              setMinRating(e.target.value);
              setPage(1);
            }}
            className="w-24 rounded border border-[#242B38] bg-[#0B0D10] px-2 py-1.5 text-xs text-white"
          />

          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-xs text-[#D1D5DB]"
          >
            <option value="">Status: All</option>
            <option value="imported">Imported</option>
            <option value="queued">Queued</option>
            <option value="scanning">Scanning</option>
            <option value="enriched">Enriched</option>
            <option value="failed">Failed</option>
          </select>
        </div>

        {/* Saved Filters + Sort */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#242B38]/70 pt-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            <SlidersHorizontal className="h-3.5 w-3.5 text-[#6B7280]" />
            <span className="text-[11px] text-[#6B7280]">Saved Filters:</span>
            {savedFilters.map((sf) => (
              <span
                key={sf.id}
                className="inline-flex items-center gap-1 rounded border border-[#242B38] bg-[#161A22] px-2 py-0.5 text-[11px] text-[#D1D5DB]"
              >
                <button onClick={() => applySavedFilter(sf.filter_payload)} className="hover:text-[#F97316]">
                  {sf.name}
                </button>
                <button
                  onClick={async () => {
                    await apiFetch(`/companies/filters/saved/${sf.id}`, { method: "DELETE" });
                    setSavedFilters((prev) => prev.filter((x) => x.id !== sf.id));
                  }}
                  className="text-[#6B7280] hover:text-red-400"
                >
                  <Trash2 className="h-2.5 w-2.5" />
                </button>
              </span>
            ))}
            <input
              type="text"
              placeholder="Save filter as..."
              value={newFilterName}
              onChange={(e) => setNewFilterName(e.target.value)}
              className="w-32 rounded border border-[#242B38] bg-[#0B0D10] px-2 py-0.5 text-[11px] text-white"
            />
            <button
              onClick={handleSaveFilter}
              className="inline-flex items-center gap-1 rounded border border-[#242B38] px-2 py-0.5 text-[11px] text-[#9CA3AF] hover:border-[#F97316] hover:text-white"
            >
              <BookmarkPlus className="h-3 w-3" /> Save
            </button>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[11px] text-[#6B7280]">Sort:</span>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              className="rounded border border-[#242B38] bg-[#0B0D10] px-2 py-0.5 text-[11px] text-white"
            >
              <option value="created_at">Created Date</option>
              <option value="lead_score">Lead Score</option>
              <option value="canonical_name">Business Name</option>
              <option value="review_rating">Rating</option>
              <option value="review_count">Reviews</option>
              <option value="last_checked_at">Last Checked</option>
            </select>
            <button
              onClick={() => setSortDir((d) => (d === "desc" ? "asc" : "desc"))}
              className="rounded border border-[#242B38] px-2 py-0.5 font-mono-tabular text-[11px] text-[#D1D5DB]"
            >
              {sortDir.toUpperCase()}
            </button>
          </div>
        </div>
      </div>

      {/* Main Leads Data Table */}
      <div className="overflow-hidden rounded-md border border-[#242B38] bg-[#11141A]">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[#242B38] bg-[#161A22] text-[11px] uppercase tracking-wider text-[#9CA3AF]">
              <tr>
                <th className="w-9 px-3 py-2.5">
                  <input
                    type="checkbox"
                    checked={Boolean(data?.items.length && selectedIds.size === data.items.length)}
                    onChange={toggleSelectAll}
                    className="accent-[#F97316]"
                  />
                </th>
                {ALL_COLUMNS.filter((c) => visibleCols.has(c.key)).map((c) => (
                  <th key={c.key} className="whitespace-nowrap px-3 py-2.5">
                    {c.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[#242B38]/70">
              {loading && !data ? (
                <tr>
                  <td colSpan={17} className="p-10 text-center text-[#9CA3AF]">
                    Loading companies...
                  </td>
                </tr>
              ) : !data?.items.length ? (
                <tr>
                  <td colSpan={17} className="p-10 text-center text-[#6B7280]">
                    No companies match your filters.{" "}
                    <Link href="/imports" className="text-[#F97316] underline">
                      Import CSV / XLSX
                    </Link>{" "}
                    to get started.
                  </td>
                </tr>
              ) : (
                data.items.map((row) => {
                  const webHref = safeHref(row.website_url);
                  return (
                    <tr key={row.id} className="hover:bg-[#161A22]/80">
                      <td className="px-3 py-2.5">
                        <input
                          type="checkbox"
                          checked={selectedIds.has(row.id)}
                          onChange={() => toggleSelectOne(row.id)}
                          className="accent-[#F97316]"
                        />
                      </td>
                      {visibleCols.has("business") && (
                        <td className="max-w-[220px] px-3 py-2.5">
                          <Link
                            href={`/leads/${row.id}`}
                            className="block truncate font-medium text-white hover:text-[#FB923C]"
                          >
                            {row.canonical_name}
                          </Link>
                          <div className="mt-0.5 flex items-center gap-1.5">
                            <StatusBadge status={row.processing_status} />
                            {row.review_rating !== null && (
                              <span className="font-mono-tabular text-[11px] text-[#9CA3AF]">
                                ★ {row.review_rating.toFixed(1)} ({row.review_count || 0})
                              </span>
                            )}
                          </div>
                        </td>
                      )}
                      {visibleCols.has("category") && (
                        <td className="max-w-[150px] truncate px-3 py-2.5 text-[#D1D5DB]">
                          {row.categories.join(", ") || "—"}
                        </td>
                      )}
                      {visibleCols.has("location") && (
                        <td className="max-w-[160px] truncate px-3 py-2.5 text-[#9CA3AF]">
                          {row.location || "—"}
                        </td>
                      )}
                      {visibleCols.has("website") && (
                        <td className="max-w-[170px] px-3 py-2.5">
                          {webHref ? (
                            <a
                              href={webHref}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex max-w-full items-center gap-1 truncate font-mono-tabular text-[#FB923C] hover:underline"
                            >
                              <span className="truncate">{row.primary_domain || row.website_url}</span>
                              <ExternalLink className="h-3 w-3 shrink-0" />
                            </a>
                          ) : (
                            <span className="text-[11px] text-amber-400/80">No website</span>
                          )}
                        </td>
                      )}
                      {visibleCols.has("phone") && (
                        <td className="whitespace-nowrap px-3 py-2.5 font-mono-tabular text-[#D1D5DB]">
                          {row.primary_phone || "—"}
                        </td>
                      )}
                      {visibleCols.has("email") && (
                        <td className="max-w-[180px] truncate px-3 py-2.5 font-mono-tabular text-[#D1D5DB]">
                          {row.primary_email || "—"}
                        </td>
                      )}
                      {visibleCols.has("instagram") && (
                        <td className="whitespace-nowrap px-3 py-2.5">{renderSocialCell(row, "instagram")}</td>
                      )}
                      {visibleCols.has("facebook") && (
                        <td className="whitespace-nowrap px-3 py-2.5">{renderSocialCell(row, "facebook")}</td>
                      )}
                      {visibleCols.has("linkedin") && (
                        <td className="whitespace-nowrap px-3 py-2.5">{renderSocialCell(row, "linkedin")}</td>
                      )}
                      {visibleCols.has("tiktok") && (
                        <td className="whitespace-nowrap px-3 py-2.5">{renderSocialCell(row, "tiktok")}</td>
                      )}
                      {visibleCols.has("telegram") && (
                        <td className="whitespace-nowrap px-3 py-2.5">{renderMessengerCell(row, "telegram")}</td>
                      )}
                      {visibleCols.has("whatsapp") && (
                        <td className="whitespace-nowrap px-3 py-2.5">{renderMessengerCell(row, "whatsapp")}</td>
                      )}
                      {visibleCols.has("viber") && (
                        <td className="whitespace-nowrap px-3 py-2.5">{renderMessengerCell(row, "viber")}</td>
                      )}
                      {visibleCols.has("lead_score") && (
                        <td className="whitespace-nowrap px-3 py-2.5">
                          <ScoreMeter score={row.lead_score} />
                        </td>
                      )}
                      {visibleCols.has("confidence") && (
                        <td className="whitespace-nowrap px-3 py-2.5">
                          <ConfidenceBadge level={row.overall_confidence} />
                        </td>
                      )}
                      {visibleCols.has("sources") && (
                        <td className="whitespace-nowrap px-3 py-2.5 font-mono-tabular text-[#9CA3AF]">
                          {row.sources_count}
                        </td>
                      )}
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {data && data.total > 0 && (
          <div className="flex items-center justify-between border-t border-[#242B38] px-4 py-2.5 text-xs text-[#9CA3AF]">
            <span>
              Page <strong className="text-white">{data.page}</strong> of{" "}
              <strong className="text-white">{data.total_pages}</strong> ({data.total} total)
            </span>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page <= 1}
                className="rounded border border-[#242B38] px-2.5 py-1 hover:border-[#323C4E] disabled:opacity-40"
              >
                Previous
              </button>
              <button
                onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
                disabled={page >= data.total_pages}
                className="rounded border border-[#242B38] px-2.5 py-1 hover:border-[#323C4E] disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}

export default function LeadsPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[#0B0D10] text-xs text-[#9CA3AF]">
          Loading Leads view...
        </div>
      }
    >
      <LeadsContent />
    </Suspense>
  );
}
