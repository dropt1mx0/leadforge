"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Pause, Play, RefreshCw, RotateCcw, Square } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { StatusBadge } from "@/components/StatusBadges";
import { apiFetch } from "@/lib/api";
import type { SearchJobSummary } from "@/lib/types";

interface JobsOverviewResponse {
  jobs: SearchJobSummary[];
  recent_operations: Array<{
    id: string;
    job_id: string;
    company_id: string;
    company_name: string;
    status: string;
    attempts: number;
    last_error: string | null;
    completed_at: string | null;
  }>;
  api_summary: Array<{
    provider_key: string;
    requests: number;
    estimated_cost_usd: number;
  }>;
  totals: {
    processed: number;
    pending: number;
    failed: number;
  };
}

export default function ProcessingPage() {
  const [data, setData] = useState<JobsOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);

  const load = useCallback(async () => {
    try {
      const res = await apiFetch<JobsOverviewResponse>("/jobs");
      setData(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load queue status");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!autoRefresh) return;
    const timer = setInterval(load, 4000);
    return () => clearInterval(timer);
  }, [autoRefresh, load]);

  const jobAction = async (jobId: string, action: "pause" | "resume" | "retry-failed" | "cancel") => {
    setError(null);
    try {
      await apiFetch(`/jobs/${jobId}/${action}`, { method: "POST" });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Action '${action}' failed`);
    }
  };

  const launchScan = async (mode: "deep_scan" | "refresh_scan") => {
    setError(null);
    try {
      await apiFetch("/jobs/scan", {
        method: "POST",
        body: JSON.stringify({
          job_type: mode,
          only_unprocessed: mode === "deep_scan",
          force_refresh: mode === "refresh_scan",
        }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to start scan");
    }
  };

  return (
    <AppShell
      title="Processing Queue"
      subtitle="Background Celery workers with partial saves, rate limits, and pause/resume controls"
      actions={
        <>
          <label className="flex items-center gap-1.5 rounded border border-[#242B38] bg-[#161A22] px-3 py-1.5 text-xs text-[#D1D5DB]">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
              className="accent-[#F97316]"
            />
            Live Poll (4s)
          </label>
          <button
            onClick={load}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#242B38] bg-[#161A22] px-3 py-1.5 text-xs text-white"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> Refresh
          </button>
          <button
            onClick={() => launchScan("refresh_scan")}
            className="rounded-md border border-[#242B38] bg-[#161A22] px-3 py-1.5 text-xs text-[#D1D5DB] hover:border-[#F97316]"
          >
            Refresh All Leads
          </button>
          <button
            onClick={() => launchScan("deep_scan")}
            className="rounded-md bg-[#F97316] px-3.5 py-1.5 text-xs font-semibold text-[#0B0D10] hover:bg-[#FB923C]"
          >
            Deep Scan Unprocessed
          </button>
        </>
      }
    >
      {error && (
        <div className="mb-4 rounded border border-red-500/30 bg-red-500/10 px-4 py-2.5 text-xs text-red-300">
          {error}
        </div>
      )}

      {/* Totals */}
      <div className="mb-5 grid gap-3 sm:grid-cols-3">
        <div className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <p className="text-[11px] uppercase text-[#9CA3AF]">Processed Companies</p>
          <p className="mt-1 font-mono-tabular text-2xl font-semibold text-white">
            {data?.totals.processed ?? 0}
          </p>
        </div>
        <div className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <p className="text-[11px] uppercase text-[#9CA3AF]">Pending Queue Items</p>
          <p className="mt-1 font-mono-tabular text-2xl font-semibold text-[#F97316]">
            {data?.totals.pending ?? 0}
          </p>
        </div>
        <div className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <p className="text-[11px] uppercase text-[#9CA3AF]">Failed Items</p>
          <p className="mt-1 font-mono-tabular text-2xl font-semibold text-red-400">
            {data?.totals.failed ?? 0}
          </p>
        </div>
      </div>

      {/* Active & Past Jobs */}
      <section className="mb-6 rounded-md border border-[#242B38] bg-[#11141A]">
        <div className="border-b border-[#242B38] px-4 py-3">
          <h2 className="text-sm font-semibold text-white">Scan Jobs</h2>
        </div>
        {!data?.jobs.length ? (
          <div className="p-8 text-center text-xs text-[#6B7280]">No background scan jobs yet.</div>
        ) : (
          <div className="divide-y divide-[#242B38]">
            {data.jobs.map((job) => {
              const pct =
                job.total_items > 0 ? Math.round((job.processed_items / job.total_items) * 100) : 0;
              return (
                <div key={job.id} className="flex flex-wrap items-center justify-between gap-4 p-4">
                  <div className="min-w-[220px] flex-1">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-white">{job.job_type}</span>
                      <StatusBadge status={job.status} />
                      <span className="font-mono-tabular text-xs text-[#9CA3AF]">
                        {job.processed_items}/{job.total_items} ({pct}%)
                      </span>
                    </div>
                    <div className="mt-2 h-1.5 w-full max-w-md overflow-hidden rounded-full bg-[#242B38]">
                      <div className="h-full bg-[#F97316] transition-all" style={{ width: `${pct}%` }} />
                    </div>
                    {job.last_error && <p className="mt-1 text-[11px] text-amber-300">{job.last_error}</p>}
                  </div>

                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    {["queued", "running"].includes(job.status) && (
                      <button
                        onClick={() => jobAction(job.id, "pause")}
                        className="inline-flex items-center gap-1 rounded border border-[#242B38] px-2.5 py-1 text-[#D1D5DB] hover:border-amber-400"
                      >
                        <Pause className="h-3 w-3" /> Pause
                      </button>
                    )}
                    {job.status === "paused" && (
                      <button
                        onClick={() => jobAction(job.id, "resume")}
                        className="inline-flex items-center gap-1 rounded bg-[#F97316] px-2.5 py-1 font-semibold text-[#0B0D10]"
                      >
                        <Play className="h-3 w-3" /> Resume
                      </button>
                    )}
                    {job.failed_items > 0 && (
                      <button
                        onClick={() => jobAction(job.id, "retry-failed")}
                        className="inline-flex items-center gap-1 rounded border border-[#F97316]/40 px-2.5 py-1 text-[#FB923C]"
                      >
                        <RotateCcw className="h-3 w-3" /> Retry Failed ({job.failed_items})
                      </button>
                    )}
                    {!["completed", "cancelled"].includes(job.status) && (
                      <button
                        onClick={() => jobAction(job.id, "cancel")}
                        className="inline-flex items-center gap-1 rounded border border-red-500/30 px-2.5 py-1 text-red-400"
                      >
                        <Square className="h-3 w-3" /> Cancel
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      <div className="grid gap-5 lg:grid-cols-2">
        {/* Recent Operations */}
        <section className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <h2 className="mb-3 text-sm font-semibold text-white">Recent Company Operations</h2>
          <div className="max-h-72 space-y-2 overflow-y-auto text-xs">
            {!data?.recent_operations.length ? (
              <p className="text-[#6B7280]">No operations recorded yet.</p>
            ) : (
              data.recent_operations.map((op) => (
                <div
                  key={op.id}
                  className="flex items-center justify-between rounded border border-[#242B38] bg-[#0B0D10] px-3 py-2"
                >
                  <div className="min-w-0">
                    <Link href={`/leads/${op.company_id}`} className="truncate font-medium text-white hover:text-[#FB923C]">
                      {op.company_name}
                    </Link>
                    {op.last_error && <p className="truncate text-[11px] text-red-400">{op.last_error}</p>}
                  </div>
                  <StatusBadge status={op.status} />
                </div>
              ))
            )}
          </div>
        </section>

        {/* API Providers Usage & Cost */}
        <section className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <h2 className="mb-3 text-sm font-semibold text-white">API Usage &amp; Estimated Costs</h2>
          {!data?.api_summary.length ? (
            <p className="text-xs text-[#6B7280]">No external API requests logged yet.</p>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#242B38] text-[11px] uppercase text-[#6B7280]">
                <tr>
                  <th className="py-2">Provider</th>
                  <th className="py-2 text-right">Requests</th>
                  <th className="py-2 text-right">Estimated Cost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#242B38]/60">
                {data.api_summary.map((row) => (
                  <tr key={row.provider_key}>
                    <td className="py-2 font-mono-tabular text-white">{row.provider_key}</td>
                    <td className="py-2 text-right font-mono-tabular text-[#D1D5DB]">{row.requests}</td>
                    <td className="py-2 text-right font-mono-tabular text-[#F97316]">
                      ${row.estimated_cost_usd.toFixed(4)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>
    </AppShell>
  );
}
