"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Check, GitMerge, RefreshCw, X } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ConfidenceBadge } from "@/components/StatusBadges";
import { apiFetch } from "@/lib/api";

interface Snapshot {
  id: string;
  canonical_name: string;
  primary_domain: string | null;
  website_url: string | null;
  primary_phone_e164: string | null;
  primary_email: string | null;
  address_line: string | null;
  city: string | null;
  country_code: string | null;
  place_id: string | null;
  cid: string | null;
}

interface DedupCandidate {
  id: string;
  confidence: string;
  match_reasons: string[];
  status: string;
  created_at: string;
  company_a: Snapshot;
  company_b: Snapshot;
}

export default function DeduplicationPage() {
  const [candidates, setCandidates] = useState<DedupCandidate[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [manualTargetId, setManualTargetId] = useState("");
  const [manualSourceId, setManualSourceId] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<DedupCandidate[]>("/dedup/candidates?status=pending");
      setCandidates(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dedup candidates");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const approve = async (candidateId: string, keepId: string) => {
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/dedup/candidates/${candidateId}/approve?keep_company_id=${keepId}`, {
        method: "POST",
      });
      setNotice("Companies merged cleanly with full raw record preservation.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Merge failed");
    }
  };

  const reject = async (candidateId: string) => {
    setError(null);
    try {
      await apiFetch(`/dedup/candidates/${candidateId}/reject`, { method: "POST" });
      setNotice("Candidate dismissed — companies kept separate.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reject candidate");
    }
  };

  const runManualMerge = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualTargetId.trim() || !manualSourceId.trim()) return;
    setError(null);
    setNotice(null);
    try {
      await apiFetch("/dedup/merge", {
        method: "POST",
        body: JSON.stringify({
          target_company_id: manualTargetId.trim(),
          source_company_ids: [manualSourceId.trim()],
        }),
      });
      setManualTargetId("");
      setManualSourceId("");
      setNotice("Manual merge completed.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Manual merge failed");
    }
  };

  return (
    <AppShell
      title="Deduplication Review"
      subtitle="Medium-confidence match suggestions (including phone-only collisions requiring confirmation)"
      actions={
        <button
          onClick={load}
          className="inline-flex items-center gap-1.5 rounded-md border border-[#242B38] bg-[#161A22] px-3 py-1.5 text-xs text-white"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      }
    >
      {error && (
        <div className="mb-4 rounded border border-red-500/30 bg-red-500/10 px-4 py-2.5 text-xs text-red-300">
          {error}
        </div>
      )}
      {notice && (
        <div className="mb-4 rounded border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-300">
          {notice}
        </div>
      )}

      {/* Manual Merge by ID */}
      <form
        onSubmit={runManualMerge}
        className="mb-6 flex flex-wrap items-end gap-3 rounded-md border border-[#242B38] bg-[#11141A] p-4"
      >
        <div className="min-w-[220px] flex-1">
          <label className="mb-1 block text-[11px] text-[#9CA3AF]">Keep Target Company UUID</label>
          <input
            value={manualTargetId}
            onChange={(e) => setManualTargetId(e.target.value)}
            placeholder="Target company UUID..."
            className="w-full rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 font-mono-tabular text-xs text-white"
          />
        </div>
        <div className="min-w-[220px] flex-1">
          <label className="mb-1 block text-[11px] text-[#9CA3AF]">Merge Source Company UUID</label>
          <input
            value={manualSourceId}
            onChange={(e) => setManualSourceId(e.target.value)}
            placeholder="Source company UUID to merge into target..."
            className="w-full rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 font-mono-tabular text-xs text-white"
          />
        </div>
        <button
          type="submit"
          className="inline-flex items-center gap-1.5 rounded bg-[#F97316] px-4 py-1.5 text-xs font-semibold text-[#0B0D10] hover:bg-[#FB923C]"
        >
          <GitMerge className="h-3.5 w-3.5" />
          Manual Merge
        </button>
      </form>

      {loading ? (
        <div className="p-8 text-center text-xs text-[#9CA3AF]">Loading candidates...</div>
      ) : candidates.length === 0 ? (
        <div className="rounded-md border border-[#242B38] bg-[#11141A] p-10 text-center text-xs text-[#6B7280]">
          No pending merge candidates. All high-confidence duplicates were auto-merged cleanly during import.
        </div>
      ) : (
        <div className="space-y-4">
          {candidates.map((cand) => (
            <div key={cand.id} className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-[#242B38] pb-2.5">
                <div className="flex items-center gap-2 text-xs">
                  <ConfidenceBadge level={cand.confidence} />
                  <span className="font-mono-tabular text-[#FB923C]">
                    Reasons: {cand.match_reasons.join(", ")}
                  </span>
                </div>
                <button
                  onClick={() => reject(cand.id)}
                  className="inline-flex items-center gap-1 rounded border border-red-500/30 px-2.5 py-1 text-xs text-red-400 hover:bg-red-500/10"
                >
                  <X className="h-3.5 w-3.5" /> Keep Separate
                </button>
              </div>

              <div className="grid gap-4 md:grid-cols-2">
                {[cand.company_a, cand.company_b].map((side) => (
                  <div key={side.id} className="rounded border border-[#242B38] bg-[#0B0D10] p-3 text-xs">
                    <div className="mb-2 flex items-center justify-between">
                      <Link href={`/leads/${side.id}`} className="font-semibold text-white hover:text-[#FB923C]">
                        {side.canonical_name}
                      </Link>
                      <button
                        onClick={() => approve(cand.id, side.id)}
                        className="inline-flex items-center gap-1 rounded bg-[#F97316] px-2.5 py-1 text-[11px] font-semibold text-[#0B0D10] hover:bg-[#FB923C]"
                      >
                        <Check className="h-3 w-3" /> Keep This &amp; Merge
                      </button>
                    </div>
                    <dl className="space-y-1 text-[11px]">
                      <div className="flex justify-between">
                        <dt className="text-[#6B7280]">Domain</dt>
                        <dd className="font-mono-tabular text-[#D1D5DB]">{side.primary_domain || "—"}</dd>
                      </div>
                      <div className="flex justify-between">
                        <dt className="text-[#6B7280]">Phone</dt>
                        <dd className="font-mono-tabular text-[#D1D5DB]">{side.primary_phone_e164 || "—"}</dd>
                      </div>
                      <div className="flex justify-between">
                        <dt className="text-[#6B7280]">Address</dt>
                        <dd className="truncate pl-4 text-[#D1D5DB]">{side.address_line || "—"}</dd>
                      </div>
                      <div className="flex justify-between">
                        <dt className="text-[#6B7280]">Place ID</dt>
                        <dd className="font-mono-tabular text-[#9CA3AF]">{side.place_id || "—"}</dd>
                      </div>
                    </dl>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </AppShell>
  );
}
