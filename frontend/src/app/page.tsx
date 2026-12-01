"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Play, RefreshCw, Upload } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { StatusBadge } from "@/components/StatusBadges";
import { apiFetch } from "@/lib/api";
import type { DashboardSummary } from "@/lib/types";

export default function DashboardPage() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [launchingScan, setLaunchingScan] = useState(false);
  const [scanMsg, setScanMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<DashboardSummary>("/dashboard/summary");
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const startUnprocessedScan = async () => {
    setLaunchingScan(true);
    setScanMsg(null);
    try {
      const job = await apiFetch<{ id: string; total_items: number }>("/jobs/scan", {
        method: "POST",
        body: JSON.stringify({ job_type: "deep_scan", only_unprocessed: true }),
      });
      setScanMsg(`Deep Scan queued for ${job.total_items} companies.`);
      load();
    } catch (err) {
      setScanMsg(err instanceof Error ? err.message : "Unable to start scan");
    } finally {
      setLaunchingScan(false);
    }
  };

  const kpis = data?.kpis;
  const kpiCards = kpis
    ? [
        { label: "Total Raw Records", value: kpis.total_companies, accent: false },
        { label: "Unique Companies", value: kpis.unique_companies, accent: true },
        { label: "Without Website", value: kpis.companies_without_website, accent: false },
        { label: "Websites Found / OK", value: kpis.discovered_websites, accent: false },
        { label: "Emails Extracted", value: kpis.discovered_emails, accent: false },
        { label: "Phones Recorded", value: kpis.discovered_phones, accent: false },
        { label: "Social Profiles", value: kpis.discovered_socials, accent: false },
        { label: "Messenger Links", value: kpis.discovered_messengers, accent: false },
        { label: "Processed", value: kpis.processed_companies, accent: false },
        { label: "In Queue", value: kpis.queued_companies, accent: false },
        { label: "Errors", value: kpis.failed_companies, accent: false },
      ]
    : [];

  return (
    <AppShell
      title="Dashboard"
      subtitle="Pipeline telemetry, import batches, and enrichment coverage"
      actions={
        <>
          <button
            onClick={load}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#242B38] bg-[#161A22] px-3 py-1.5 text-xs font-medium text-[#F3F4F6] hover:border-[#323C4E] disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
          <Link
            href="/imports"
            className="inline-flex items-center gap-1.5 rounded-md border border-[#242B38] bg-[#161A22] px-3 py-1.5 text-xs font-medium text-[#F3F4F6] hover:border-[#323C4E]"
          >
            <Upload className="h-3.5 w-3.5" />
            Import Files
          </Link>
          <button
            onClick={startUnprocessedScan}
            disabled={launchingScan || !kpis || kpis.unique_companies === 0}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#F97316] px-3.5 py-1.5 text-xs font-semibold text-[#0B0D10] hover:bg-[#FB923C] disabled:opacity-40"
          >
            <Play className="h-3.5 w-3.5" />
            {launchingScan ? "Queuing..." : "Run Deep Scan"}
          </button>
        </>
      }
    >
      {error && (
        <div className="mb-4 rounded border border-red-500/30 bg-red-500/10 px-4 py-3 text-xs text-red-300">
          {error}
        </div>
      )}
      {scanMsg && (
        <div className="mb-4 flex items-center justify-between rounded border border-[#F97316]/30 bg-[#F97316]/10 px-4 py-2.5 text-xs text-[#FB923C]">
          <span>{scanMsg}</span>
          <Link href="/processing" className="underline">
            View Processing Queue
          </Link>
        </div>
      )}

      {/* 11 KPI Telemetry Grid */}
      <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
        {loading && !data
          ? Array.from({ length: 11 }).map((_, idx) => (
              <div key={idx} className="h-20 animate-pulse rounded-md border border-[#242B38] bg-[#11141A]" />
            ))
          : kpiCards.map((card) => (
              <div
                key={card.label}
                className={`rounded-md border p-3.5 ${
                  card.accent
                    ? "border-[#F97316]/40 bg-[#161A22]"
                    : "border-[#242B38] bg-[#11141A]"
                }`}
              >
                <p className="text-[11px] font-medium uppercase tracking-wider text-[#9CA3AF]">
                  {card.label}
                </p>
                <p
                  className={`mt-1.5 font-mono-tabular text-2xl font-semibold ${
                    card.accent ? "text-[#F97316]" : "text-white"
                  }`}
                >
                  {card.value.toLocaleString()}
                </p>
              </div>
            ))}
        {kpis && (
          <div className="rounded-md border border-[#242B38] bg-[#11141A] p-3.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-[#9CA3AF]">
              Monthly API Spend
            </p>
            <p className="mt-1.5 font-mono-tabular text-2xl font-semibold text-white">
              ${data?.api_usage.estimated_cost_usd_this_month.toFixed(2)}
            </p>
          </div>
        )}
      </div>

      {kpis && kpis.pending_dedup_candidates > 0 && (
        <div className="mb-6 flex items-center justify-between rounded-md border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          <span>
            <strong>{kpis.pending_dedup_candidates}</strong> medium-confidence merge candidate(s) (such as phone-only matches) require manual review.
          </span>
          <Link
            href="/deduplication"
            className="inline-flex items-center gap-1 font-semibold text-[#FB923C] hover:underline"
          >
            Review Candidates <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        {/* Recent Import Batches */}
        <section className="rounded-md border border-[#242B38] bg-[#11141A]">
          <div className="flex items-center justify-between border-b border-[#242B38] px-4 py-3">
            <h2 className="text-sm font-semibold text-white">Import Batches</h2>
            <Link href="/imports" className="text-xs text-[#F97316] hover:underline">
              Manage Imports
            </Link>
          </div>
          {data?.recent_batches.length ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#242B38] text-[11px] uppercase text-[#6B7280]">
                  <tr>
                    <th className="px-4 py-2.5">Batch</th>
                    <th className="px-3 py-2.5 text-right">Rows</th>
                    <th className="px-3 py-2.5 text-right">Unique</th>
                    <th className="px-3 py-2.5 text-right">Dupes</th>
                    <th className="px-4 py-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#242B38]/70">
                  {data.recent_batches.map((b) => (
                    <tr key={b.id} className="hover:bg-[#161A22]">
                      <td className="px-4 py-2.5">
                        <div className="font-medium text-white">{b.name}</div>
                        <div className="text-[11px] text-[#6B7280]">{b.default_category || "Mixed"}</div>
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono-tabular text-[#D1D5DB]">
                        {b.total_records}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono-tabular text-white">
                        {b.unique_companies}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono-tabular text-[#9CA3AF]">
                        {b.duplicate_records}
                      </td>
                      <td className="px-4 py-2.5">
                        <StatusBadge status={b.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="p-8 text-center text-xs text-[#6B7280]">
              No imports yet. Upload CSV or XLSX tables to populate LeadForge.
            </div>
          )}
        </section>

        {/* Recent Processing Jobs */}
        <section className="rounded-md border border-[#242B38] bg-[#11141A]">
          <div className="flex items-center justify-between border-b border-[#242B38] px-4 py-3">
            <h2 className="text-sm font-semibold text-white">Processing History</h2>
            <Link href="/processing" className="text-xs text-[#F97316] hover:underline">
              Open Queue Monitor
            </Link>
          </div>
          {data?.recent_jobs.length ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#242B38] text-[11px] uppercase text-[#6B7280]">
                  <tr>
                    <th className="px-4 py-2.5">Mode</th>
                    <th className="px-3 py-2.5 text-right">Progress</th>
                    <th className="px-3 py-2.5 text-right">Failed</th>
                    <th className="px-4 py-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#242B38]/70">
                  {data.recent_jobs.map((j) => (
                    <tr key={j.id} className="hover:bg-[#161A22]">
                      <td className="px-4 py-2.5 font-medium text-white">{j.job_type}</td>
                      <td className="px-3 py-2.5 text-right font-mono-tabular text-[#D1D5DB]">
                        {j.processed_items}/{j.total_items}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono-tabular text-red-400">
                        {j.failed_items}
                      </td>
                      <td className="px-4 py-2.5">
                        <StatusBadge status={j.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="p-8 text-center text-xs text-[#6B7280]">
              No background scan jobs launched yet.
            </div>
          )}
        </section>
      </div>
    </AppShell>
  );
}
