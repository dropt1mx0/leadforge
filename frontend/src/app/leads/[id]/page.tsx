"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  Check,
  ExternalLink,
  Globe,
  Mail,
  MessageSquare,
  Phone,
  Plus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ConfidenceBadge, ScoreMeter, StatusBadge } from "@/components/StatusBadges";
import { apiFetch, safeHref } from "@/lib/api";
import type { CompanyDetail } from "@/lib/types";

export default function LeadDetailPage() {
  const params = useParams<{ id: string }>();
  const companyId = params.id;

  const [detail, setDetail] = useState<CompanyDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [rawViewMode, setRawViewMode] = useState<"table" | "json">("table");

  const [editing, setEditing] = useState(false);
  const [editName, setEditName] = useState("");
  const [editWebsite, setEditWebsite] = useState("");
  const [editPhone, setEditPhone] = useState("");
  const [editEmail, setEditEmail] = useState("");
  const [editCity, setEditCity] = useState("");

  const [newContactType, setNewContactType] = useState<"email" | "phone">("email");
  const [newContactVal, setNewContactVal] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<CompanyDetail>(`/companies/${companyId}`);
      setDetail(res);
      setEditName(res.overview.canonical_name || "");
      setEditWebsite(res.overview.website_url || "");
      setEditPhone(res.overview.primary_phone_e164 || res.overview.primary_phone_raw || "");
      setEditEmail(res.overview.primary_email || "");
      setEditCity(res.overview.city || "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load company details");
    } finally {
      setLoading(false);
    }
  }, [companyId]);

  useEffect(() => {
    load();
  }, [load]);

  const runScan = async (mode: "deep_scan" | "quick_scan" | "refresh_scan") => {
    setScanning(true);
    setNotice(null);
    setError(null);
    try {
      const res = await apiFetch<{ lead_score: number; warnings: string[] }>(
        `/companies/${companyId}/scan?mode=${mode}`,
        { method: "POST" }
      );
      setNotice(
        `Scan finished (Score ${res.lead_score}/100)${
          res.warnings?.length ? ` · Notice: ${res.warnings.join("; ")}` : ""
        }`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Scan failed");
    } finally {
      setScanning(false);
    }
  };

  const saveEdit = async () => {
    setError(null);
    try {
      await apiFetch(`/companies/${companyId}`, {
        method: "PATCH",
        body: JSON.stringify({
          canonical_name: editName,
          website_url: editWebsite,
          primary_phone_e164: editPhone || null,
          primary_email: editEmail || null,
          city: editCity || null,
        }),
      });
      setEditing(false);
      setNotice("Normalized fields updated (original raw records preserved).");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update company");
    }
  };

  const updateContactStatus = async (contactId: string, status: "Verified" | "Rejected") => {
    try {
      await apiFetch(`/companies/${companyId}/contacts/${contactId}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update contact");
    }
  };

  const updateSocialStatus = async (socialId: string, status: "Verified" | "Rejected") => {
    try {
      await apiFetch(`/companies/${companyId}/socials/${socialId}`, {
        method: "PATCH",
        body: JSON.stringify({ status, is_official: status === "Verified" }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update social profile");
    }
  };

  const addContact = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newContactVal.trim()) return;
    try {
      await apiFetch(`/companies/${companyId}/contacts`, {
        method: "POST",
        body: JSON.stringify({
          contact_type: newContactType,
          value: newContactVal.trim(),
          status: "Verified",
        }),
      });
      setNewContactVal("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add contact");
    }
  };

  if (loading && !detail) {
    return (
      <AppShell title="Lead Details" subtitle="Loading company dossier...">
        <div className="p-12 text-center text-xs text-[#9CA3AF]">Loading record...</div>
      </AppShell>
    );
  }

  if (!detail) {
    return (
      <AppShell title="Lead Details">
        <div className="rounded border border-red-500/30 bg-red-500/10 p-4 text-xs text-red-300">
          {error || "Company not found"}
        </div>
      </AppShell>
    );
  }

  const ov = detail.overview;
  const webHref = safeHref(ov.website_url);

  return (
    <AppShell
      title={ov.canonical_name}
      subtitle={`${ov.categories.join(", ") || "Uncategorized"} · ${ov.city || ov.address_line || "Unknown Location"}`}
      actions={
        <>
          <Link
            href="/leads"
            className="inline-flex items-center gap-1 rounded-md border border-[#242B38] bg-[#161A22] px-3 py-1.5 text-xs text-[#D1D5DB] hover:border-[#323C4E]"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Leads
          </Link>
          <button
            onClick={() => setEditing((v) => !v)}
            className="rounded-md border border-[#242B38] bg-[#161A22] px-3 py-1.5 text-xs font-medium text-[#D1D5DB] hover:border-[#323C4E]"
          >
            {editing ? "Cancel Edit" : "Edit Fields"}
          </button>
          <button
            onClick={() => runScan("refresh_scan")}
            disabled={scanning}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#242B38] bg-[#161A22] px-3 py-1.5 text-xs font-medium text-white hover:border-[#F97316] disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${scanning ? "animate-spin" : ""}`} />
            Refresh Scan
          </button>
          <button
            onClick={() => runScan("deep_scan")}
            disabled={scanning}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#F97316] px-3.5 py-1.5 text-xs font-semibold text-[#0B0D10] hover:bg-[#FB923C] disabled:opacity-50"
          >
            {scanning ? "Scanning..." : "Run Deep Scan"}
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
        <div className="mb-4 rounded border border-[#F97316]/30 bg-[#F97316]/10 px-4 py-2.5 text-xs text-[#FB923C]">
          {notice}
        </div>
      )}

      {/* Manual Edit Panel */}
      {editing && (
        <div className="mb-5 grid gap-3 rounded-md border border-[#F97316]/40 bg-[#11141A] p-4 sm:grid-cols-2 lg:grid-cols-5">
          <input
            value={editName}
            onChange={(e) => setEditName(e.target.value)}
            placeholder="Company Name"
            className="rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-xs text-white"
          />
          <input
            value={editWebsite}
            onChange={(e) => setEditWebsite(e.target.value)}
            placeholder="Website URL"
            className="rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-xs text-white"
          />
          <input
            value={editPhone}
            onChange={(e) => setEditPhone(e.target.value)}
            placeholder="Phone E.164"
            className="rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-xs text-white"
          />
          <input
            value={editEmail}
            onChange={(e) => setEditEmail(e.target.value)}
            placeholder="Primary Email"
            className="rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-xs text-white"
          />
          <div className="flex gap-2">
            <input
              value={editCity}
              onChange={(e) => setEditCity(e.target.value)}
              placeholder="City"
              className="w-full rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-xs text-white"
            />
            <button
              onClick={saveEdit}
              className="shrink-0 rounded bg-[#F97316] px-3 py-1.5 text-xs font-semibold text-[#0B0D10]"
            >
              Save
            </button>
          </div>
        </div>
      )}

      {/* Section 1: Overview Strip */}
      <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <p className="text-[11px] uppercase text-[#6B7280]">Lead Score</p>
          <div className="mt-2">
            <ScoreMeter score={detail.intelligence.lead_score} />
          </div>
          <p className="mt-1.5 text-[11px] text-[#9CA3AF]">
            Confidence: <ConfidenceBadge level={ov.overall_confidence} />
          </p>
        </div>
        <div className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <p className="text-[11px] uppercase text-[#6B7280]">Website</p>
          <div className="mt-1.5 flex items-center gap-2 text-xs">
            <Globe className="h-3.5 w-3.5 text-[#F97316]" />
            {webHref ? (
              <a href={webHref} target="_blank" rel="noopener noreferrer" className="truncate text-[#FB923C] hover:underline">
                {ov.primary_domain || ov.website_url}
              </a>
            ) : (
              <span className="text-amber-400">No website recorded</span>
            )}
          </div>
          <div className="mt-1.5 flex items-center gap-2">
            <StatusBadge status={ov.website_status} />
            {ov.has_https !== null && (
              <span className="text-[11px] text-[#9CA3AF]">{ov.has_https ? "HTTPS" : "No HTTPS"}</span>
            )}
          </div>
        </div>
        <div className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <p className="text-[11px] uppercase text-[#6B7280]">Reviews &amp; Identifiers</p>
          <p className="mt-1.5 font-mono-tabular text-sm font-semibold text-white">
            {detail.reviews.review_rating !== null ? `★ ${detail.reviews.review_rating.toFixed(1)}` : "No rating"}{" "}
            <span className="text-xs font-normal text-[#9CA3AF]">
              ({detail.reviews.review_count ?? 0} reviews)
            </span>
          </p>
          <p className="mt-1 truncate font-mono-tabular text-[11px] text-[#6B7280]">
            CID: {ov.cid || "—"} · Place: {ov.place_id || "—"}
          </p>
        </div>
        <div className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <p className="text-[11px] uppercase text-[#6B7280]">Address &amp; Status</p>
          <p className="mt-1.5 line-clamp-2 text-xs text-[#D1D5DB]">{ov.address_line || "—"}</p>
          <div className="mt-1.5 flex items-center gap-2">
            <StatusBadge status={ov.processing_status} />
            <span className="text-[11px] text-[#6B7280]">
              {ov.last_checked_at ? `Checked ${new Date(ov.last_checked_at).toLocaleDateString()}` : "Not scanned"}
            </span>
          </div>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        {/* Section 9: Lead Intelligence & AI Summary */}
        <section className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
              <Sparkles className="h-4 w-4 text-[#F97316]" />
              Lead Intelligence
            </h2>
            <span className="rounded border border-[#242B38] bg-[#161A22] px-2 py-0.5 text-[11px] text-[#9CA3AF]">
              {detail.intelligence.ai_analysis?.ai_configured
                ? `AI: ${detail.intelligence.ai_analysis.provider}`
                : "Deterministic Grounded Analysis"}
            </span>
          </div>

          {detail.intelligence.ai_summary && (
            <p className="mb-3 rounded border border-[#242B38] bg-[#0B0D10] p-3 text-xs leading-relaxed text-[#D1D5DB]">
              {detail.intelligence.ai_summary}
            </p>
          )}

          {detail.intelligence.ai_analysis && (
            <div className="mb-4 grid gap-3 sm:grid-cols-2 text-xs">
              <div>
                <p className="mb-1 text-[11px] font-semibold uppercase text-[#9CA3AF]">Observed Website Needs</p>
                <ul className="list-disc space-y-1 pl-4 text-[#D1D5DB]">
                  {detail.intelligence.ai_analysis.website_needs.map((n, i) => (
                    <li key={i}>{n}</li>
                  ))}
                </ul>
              </div>
              <div>
                <p className="mb-1 text-[11px] font-semibold uppercase text-[#9CA3AF]">Recommendations</p>
                <ul className="list-disc space-y-1 pl-4 text-[#D1D5DB]">
                  {detail.intelligence.ai_analysis.recommendations.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          {detail.intelligence.score_breakdown && (
            <div className="space-y-1.5 border-t border-[#242B38] pt-3">
              <p className="text-[11px] font-semibold uppercase text-[#9CA3AF]">Score Signal Breakdown</p>
              {detail.intelligence.score_breakdown.signals.map((sig) => (
                <div key={sig.key} className="flex items-center justify-between text-xs">
                  <span className={sig.triggered ? "text-white" : "text-[#6B7280]"}>{sig.label}</span>
                  <span
                    className={`font-mono-tabular ${
                      sig.triggered ? "font-semibold text-[#F97316]" : "text-[#4B5563]"
                    }`}
                  >
                    {sig.triggered ? `+${sig.points}` : "0"}
                  </span>
                </div>
              ))}
              {detail.intelligence.score_breakdown.disclaimer && (
                <p className="mt-2 flex items-start gap-1.5 text-[11px] text-[#6B7280]">
                  <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  {detail.intelligence.score_breakdown.disclaimer}
                </p>
              )}
            </div>
          )}
        </section>

        {/* Sections 4 & 5: Emails & Phones with Verification Controls */}
        <section className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <h2 className="mb-3 text-sm font-semibold text-white">Verified &amp; Discovered Contacts</h2>

          <form onSubmit={addContact} className="mb-4 flex gap-2">
            <select
              value={newContactType}
              onChange={(e) => setNewContactType(e.target.value as "email" | "phone")}
              className="rounded border border-[#242B38] bg-[#0B0D10] px-2 py-1 text-xs text-white"
            >
              <option value="email">Email</option>
              <option value="phone">Phone</option>
            </select>
            <input
              type="text"
              value={newContactVal}
              onChange={(e) => setNewContactVal(e.target.value)}
              placeholder={`Add ${newContactType}...`}
              className="flex-1 rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1 text-xs text-white"
            />
            <button
              type="submit"
              className="inline-flex items-center gap-1 rounded bg-[#161A22] border border-[#242B38] px-3 py-1 text-xs text-white hover:border-[#F97316]"
            >
              <Plus className="h-3.5 w-3.5" /> Add
            </button>
          </form>

          <div className="space-y-4 text-xs">
            <div>
              <p className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase text-[#9CA3AF]">
                <Mail className="h-3.5 w-3.5" /> Emails ({detail.emails.length})
              </p>
              {detail.emails.length === 0 ? (
                <p className="text-[#6B7280]">No emails found yet.</p>
              ) : (
                <div className="space-y-2">
                  {detail.emails.map((em) => (
                    <div
                      key={em.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#242B38] bg-[#0B0D10] p-2.5"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="font-mono-tabular text-white">{em.value_normalized}</span>
                          <span className="rounded bg-[#161A22] px-1.5 py-0.5 text-[10px] uppercase text-[#9CA3AF]">
                            {em.role}
                          </span>
                        </div>
                        <p className="mt-0.5 truncate text-[11px] text-[#6B7280]">
                          Source: {em.sources[0]?.source_url || em.sources[0]?.source_type || "import"}
                        </p>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <StatusBadge status={em.status} />
                        <ConfidenceBadge level={em.confidence} />
                        <button
                          onClick={() => updateContactStatus(em.id, "Verified")}
                          title="Confirm Verified"
                          className="rounded border border-emerald-500/30 p-1 text-emerald-400 hover:bg-emerald-500/10"
                        >
                          <Check className="h-3 w-3" />
                        </button>
                        <button
                          onClick={() => updateContactStatus(em.id, "Rejected")}
                          title="Reject Contact"
                          className="rounded border border-red-500/30 p-1 text-red-400 hover:bg-red-500/10"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div>
              <p className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase text-[#9CA3AF]">
                <Phone className="h-3.5 w-3.5" /> Phones ({detail.phones.length})
              </p>
              {detail.phones.length === 0 ? (
                <p className="text-[#6B7280]">No phone numbers recorded.</p>
              ) : (
                <div className="space-y-2">
                  {detail.phones.map((ph) => (
                    <div
                      key={ph.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#242B38] bg-[#0B0D10] p-2.5"
                    >
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono-tabular text-white">{ph.value_normalized}</span>
                          <span className="text-[11px] text-[#6B7280]">raw: {ph.value_raw}</span>
                        </div>
                        <p className="mt-0.5 text-[11px] text-[#6B7280]">
                          Source: {ph.sources[0]?.source_url || ph.sources[0]?.source_type || "import"}
                        </p>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <StatusBadge status={ph.status} />
                        <ConfidenceBadge level={ph.confidence} />
                        <button
                          onClick={() => updateContactStatus(ph.id, "Verified")}
                          className="rounded border border-emerald-500/30 p-1 text-emerald-400 hover:bg-emerald-500/10"
                        >
                          <Check className="h-3 w-3" />
                        </button>
                        <button
                          onClick={() => updateContactStatus(ph.id, "Rejected")}
                          className="rounded border border-red-500/30 p-1 text-red-400 hover:bg-red-500/10"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </section>

        {/* Sections 6 & 7: Social Networks & Messengers */}
        <section className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
            <MessageSquare className="h-4 w-4 text-[#F97316]" />
            Social Profiles &amp; Public Messengers
          </h2>

          <div className="space-y-4 text-xs">
            <div>
              <p className="mb-1.5 text-[11px] font-semibold uppercase text-[#9CA3AF]">
                Social Media ({detail.socials.length})
              </p>
              {detail.socials.length === 0 ? (
                <p className="text-[#6B7280]">No social profiles discovered yet.</p>
              ) : (
                <div className="space-y-2">
                  {detail.socials.map((soc) => {
                    const href = safeHref(soc.url);
                    return (
                      <div
                        key={soc.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#242B38] bg-[#0B0D10] p-2.5"
                      >
                        <div className="min-w-0">
                          <span className="mr-2 rounded bg-[#161A22] px-1.5 py-0.5 text-[10px] uppercase text-[#FB923C]">
                            {soc.platform}
                          </span>
                          {href ? (
                            <a
                              href={href}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 text-sky-400 hover:underline"
                            >
                              {soc.handle || soc.url}
                              <ExternalLink className="h-3 w-3" />
                            </a>
                          ) : (
                            <span>{soc.url}</span>
                          )}
                        </div>
                        <div className="flex items-center gap-1.5">
                          <StatusBadge status={soc.status} />
                          <ConfidenceBadge level={soc.confidence} />
                          <button
                            onClick={() => updateSocialStatus(soc.id, "Verified")}
                            className="rounded border border-emerald-500/30 p-1 text-emerald-400"
                          >
                            <Check className="h-3 w-3" />
                          </button>
                          <button
                            onClick={() => updateSocialStatus(soc.id, "Rejected")}
                            className="rounded border border-red-500/30 p-1 text-red-400"
                          >
                            <X className="h-3 w-3" />
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div>
              <p className="mb-1.5 text-[11px] font-semibold uppercase text-[#9CA3AF]">
                Public Messenger Links ({detail.messengers.length})
              </p>
              {detail.messengers.length === 0 ? (
                <p className="text-[#6B7280]">No public Telegram / WhatsApp / Viber links found.</p>
              ) : (
                <div className="space-y-2">
                  {detail.messengers.map((m) => {
                    const href = safeHref(m.public_link);
                    return (
                      <div
                        key={m.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#242B38] bg-[#0B0D10] p-2.5"
                      >
                        <div>
                          <span className="mr-2 rounded bg-[#161A22] px-1.5 py-0.5 text-[10px] uppercase text-emerald-400">
                            {m.platform}
                          </span>
                          {href ? (
                            <a href={href} target="_blank" rel="noopener noreferrer" className="text-emerald-400 hover:underline">
                              {m.public_link}
                            </a>
                          ) : (
                            <span>{m.public_link}</span>
                          )}
                        </div>
                        <div className="flex items-center gap-1.5">
                          <StatusBadge status={m.status} />
                          <ConfidenceBadge level={m.confidence} />
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        </section>

        {/* Section 3: Website Scans */}
        <section className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <h2 className="mb-3 text-sm font-semibold text-white">
            Website Scan Telemetry ({detail.website_scans.length})
          </h2>
          {detail.website_scans.length === 0 ? (
            <p className="text-xs text-[#6B7280]">No website scans executed yet.</p>
          ) : (
            <div className="space-y-3 text-xs">
              {detail.website_scans.slice(0, 3).map((ws) => (
                <div key={ws.id} className="rounded border border-[#242B38] bg-[#0B0D10] p-3">
                  <div className="flex items-center justify-between">
                    <span className="font-mono-tabular text-white">{ws.final_url || ws.url_scanned}</span>
                    <span className="font-mono-tabular text-[#9CA3AF]">
                      HTTP {ws.http_status ?? "ERR"} · {new Date(ws.scanned_at).toLocaleString()}
                    </span>
                  </div>
                  {ws.error_message && <p className="mt-1 text-red-400">{ws.error_message}</p>}
                  <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
                    <span className="rounded border border-[#242B38] px-2 py-0.5">
                      HTTPS: {ws.uses_https ? "Yes" : "No"}
                    </span>
                    <span className="rounded border border-[#242B38] px-2 py-0.5">
                      Contact Page: {ws.has_contact_page ? "Yes" : "No"}
                    </span>
                    <span className="rounded border border-[#242B38] px-2 py-0.5">
                      About Page: {ws.has_about_page ? "Yes" : "No"}
                    </span>
                    <span className="rounded border border-[#242B38] px-2 py-0.5">
                      Services Page: {ws.has_services_page ? "Yes" : "No"}
                    </span>
                    <span className="rounded border border-[#242B38] px-2 py-0.5">
                      Contact Form: {ws.has_contact_form ? "Yes" : "No"}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Section 2: Original Lossless Raw Records */}
      <section className="mt-5 rounded-md border border-[#242B38] bg-[#11141A] p-4">
        <div className="mb-3 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-white">
              Original Imported Records ({detail.raw_records.length})
            </h2>
            <p className="text-[11px] text-[#6B7280]">
              Immutable lossless JSONB source snapshots (all 37 canonical fields + custom columns)
            </p>
          </div>
          <div className="flex rounded border border-[#242B38] bg-[#0B0D10] p-0.5 text-[11px]">
            <button
              onClick={() => setRawViewMode("table")}
              className={`rounded px-2.5 py-1 ${rawViewMode === "table" ? "bg-[#161A22] text-white" : "text-[#9CA3AF]"}`}
            >
              Field Table
            </button>
            <button
              onClick={() => setRawViewMode("json")}
              className={`rounded px-2.5 py-1 ${rawViewMode === "json" ? "bg-[#161A22] text-white" : "text-[#9CA3AF]"}`}
            >
              Raw JSON
            </button>
          </div>
        </div>

        <div className="space-y-3">
          {detail.raw_records.map((rec) => (
            <div key={rec.id} className="rounded border border-[#242B38] bg-[#0B0D10] p-3">
              <div className="mb-2 flex items-center justify-between text-xs text-[#9CA3AF]">
                <span>
                  File: <strong className="text-white">{rec.source_filename}</strong> (row #{rec.row_number})
                </span>
                <span className="font-mono-tabular">{new Date(rec.created_at).toLocaleString()}</span>
              </div>
              {rawViewMode === "json" ? (
                <pre className="max-h-72 overflow-auto rounded bg-[#11141A] p-3 font-mono-tabular text-[11px] text-[#D1D5DB]">
                  {JSON.stringify(rec.raw_payload, null, 2)}
                </pre>
              ) : (
                <div className="grid max-h-72 gap-1.5 overflow-y-auto sm:grid-cols-2 lg:grid-cols-3">
                  {Object.entries(rec.raw_payload).map(([k, v]) => (
                    <div key={k} className="rounded border border-[#242B38]/60 bg-[#11141A] px-2.5 py-1.5 text-[11px]">
                      <div className="font-mono-tabular text-[#6B7280]">{k}</div>
                      <div className="truncate text-[#E5E7EB]" title={String(v ?? "")}>
                        {v !== null && v !== undefined && String(v) !== "" ? String(v) : "—"}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </section>

      {/* Sections 10, 11, 12: Sources & Verification / Change History */}
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <section className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <h2 className="mb-3 text-sm font-semibold text-white">
            Contact Sources &amp; Evidence ({detail.sources.length})
          </h2>
          <div className="max-h-64 space-y-2 overflow-y-auto text-xs">
            {detail.sources.length === 0 ? (
              <p className="text-[#6B7280]">No source logs recorded.</p>
            ) : (
              detail.sources.map((s) => (
                <div key={s.id} className="rounded border border-[#242B38] bg-[#0B0D10] p-2.5">
                  <div className="flex items-center justify-between text-[11px] text-[#9CA3AF]">
                    <span className="uppercase text-[#FB923C]">{s.source_type}</span>
                    <span>{new Date(s.discovered_at).toLocaleString()}</span>
                  </div>
                  {s.source_url && <p className="mt-1 truncate font-mono-tabular text-sky-400">{s.source_url}</p>}
                  {s.evidence_snippet && <p className="mt-0.5 text-[#D1D5DB]">{s.evidence_snippet}</p>}
                </div>
              ))
            )}
          </div>
        </section>

        <section className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
          <h2 className="mb-3 text-sm font-semibold text-white">
            Verification &amp; Change History ({detail.verification_history.length})
          </h2>
          <div className="max-h-64 space-y-2 overflow-y-auto text-xs">
            {detail.verification_history.length === 0 ? (
              <p className="text-[#6B7280]">No verification events yet.</p>
            ) : (
              detail.verification_history.map((log) => (
                <div key={log.id} className="rounded border border-[#242B38] bg-[#0B0D10] p-2.5">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-semibold text-white">{log.action}</span>
                    <span className="text-[#6B7280]">
                      {log.actor} · {new Date(log.created_at).toLocaleString()}
                    </span>
                  </div>
                  {log.notes && <p className="mt-1 text-[#9CA3AF]">{log.notes}</p>}
                </div>
              ))
            )}
          </div>
        </section>
      </div>
    </AppShell>
  );
}
