"use client";

import React, { useCallback, useEffect, useState } from "react";
import { KeyRound, Save, ShieldCheck, Trash2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { StatusBadge } from "@/components/StatusBadges";
import { apiFetch } from "@/lib/api";
import type { ApiIntegrationItem } from "@/lib/types";

interface AppSettingsPayload {
  scoring_weights: Record<string, number>;
  scanner_config: Record<string, number | boolean>;
  provider_preferences: {
    active_search_provider?: string;
    active_ai_provider?: string;
  };
}

interface ComplianceData {
  suppression_list: Array<{
    id: string;
    channel: string;
    value_normalized: string;
    reason: string | null;
    created_at: string;
  }>;
  consent_records: Array<{
    id: string;
    channel: string;
    identifier: string;
    consent_status: string;
    source: string;
    recorded_at: string;
  }>;
}

export default function SettingsPage() {
  const [integrations, setIntegrations] = useState<ApiIntegrationItem[]>([]);
  const [keyDrafts, setKeyDrafts] = useState<Record<string, string>>({});
  const [limitDrafts, setLimitDrafts] = useState<
    Record<string, { rpm: number; daily: number; budget: number; enabled: boolean }>
  >({});

  const [appSettings, setAppSettings] = useState<AppSettingsPayload | null>(null);
  const [compliance, setCompliance] = useState<ComplianceData | null>(null);
  const [supChannel, setSupChannel] = useState("email");
  const [supValue, setSupValue] = useState("");
  const [supReason, setSupReason] = useState("");

  const [loading, setLoading] = useState(true);
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [integs, appCfg, comp] = await Promise.all([
        apiFetch<ApiIntegrationItem[]>("/settings/integrations"),
        apiFetch<AppSettingsPayload>("/settings/app"),
        apiFetch<ComplianceData>("/settings/compliance"),
      ]);
      setIntegrations(integs);
      const drafts: Record<string, { rpm: number; daily: number; budget: number; enabled: boolean }> = {};
      integs.forEach((i) => {
        drafts[i.provider_key] = {
          rpm: i.rate_limit_rpm,
          daily: i.daily_request_limit,
          budget: i.monthly_budget_usd,
          enabled: i.is_enabled,
        };
      });
      setLimitDrafts(drafts);
      setAppSettings(appCfg);
      setCompliance(comp);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load settings");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const saveIntegration = async (providerKey: string, clearKey = false) => {
    setSavingKey(providerKey);
    setError(null);
    setNotice(null);
    try {
      const d = limitDrafts[providerKey];
      const newKey = keyDrafts[providerKey]?.trim();
      await apiFetch(`/settings/integrations/${providerKey}`, {
        method: "PUT",
        body: JSON.stringify({
          api_key: !clearKey && newKey ? newKey : undefined,
          clear_api_key: clearKey,
          is_enabled: clearKey ? false : d?.enabled,
          rate_limit_rpm: d?.rpm,
          daily_request_limit: d?.daily,
          monthly_budget_usd: d?.budget,
        }),
      });
      setKeyDrafts((prev) => ({ ...prev, [providerKey]: "" }));
      setNotice(`Saved server-side configuration for ${providerKey}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update integration");
    } finally {
      setSavingKey(null);
    }
  };

  const saveAppConfig = async () => {
    if (!appSettings) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await apiFetch<AppSettingsPayload>("/settings/app", {
        method: "PUT",
        body: JSON.stringify(appSettings),
      });
      setAppSettings(updated);
      setNotice("Saved scoring weights, scanner configuration, and provider preferences.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save app settings");
    }
  };

  const addSuppression = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supValue.trim()) return;
    setError(null);
    try {
      await apiFetch("/settings/suppression", {
        method: "POST",
        body: JSON.stringify({ channel: supChannel, value: supValue.trim(), reason: supReason || null }),
      });
      setSupValue("");
      setSupReason("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add suppression entry");
    }
  };

  return (
    <AppShell
      title="Settings & Integrations"
      subtitle="Encrypted server-side API credentials, rate limits, scoring weights, and messaging compliance"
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

      {/* Integrations */}
      <section className="mb-6 rounded-md border border-[#242B38] bg-[#11141A] p-4">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
              <KeyRound className="h-4 w-4 text-[#F97316]" />
              External Provider Integrations (Server-Side Encrypted)
            </h2>
            <p className="text-[11px] text-[#6B7280]">
              API keys are encrypted at rest via Fernet and never returned unmasked to the browser.
            </p>
          </div>
        </div>

        {loading && integrations.length === 0 ? (
          <div className="p-6 text-xs text-[#9CA3AF]">Loading integrations...</div>
        ) : (
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {integrations.map((integ) => {
              const draft = limitDrafts[integ.provider_key] || {
                rpm: integ.rate_limit_rpm,
                daily: integ.daily_request_limit,
                budget: integ.monthly_budget_usd,
                enabled: integ.is_enabled,
              };
              return (
                <div
                  key={integ.provider_key}
                  className="flex flex-col justify-between rounded border border-[#242B38] bg-[#0B0D10] p-3.5 text-xs"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <div>
                        <span className="font-semibold text-white">{integ.display_name}</span>
                        <span className="ml-2 rounded bg-[#161A22] px-1.5 py-0.5 text-[10px] uppercase text-[#9CA3AF]">
                          {integ.category}
                        </span>
                      </div>
                      <StatusBadge status={integ.status} />
                    </div>
                    <p className="mt-1 font-mono-tabular text-[11px] text-[#6B7280]">
                      Key: {integ.api_key_masked || "Not configured"} · Today: {integ.requests_today}/
                      {integ.daily_request_limit} · Spend: ${integ.month_spend_usd.toFixed(2)}
                    </p>
                    {integ.last_error && <p className="mt-1 text-[11px] text-red-400">{integ.last_error}</p>}

                    <div className="mt-3 space-y-2">
                      <input
                        type="password"
                        value={keyDrafts[integ.provider_key] || ""}
                        onChange={(e) =>
                          setKeyDrafts((prev) => ({ ...prev, [integ.provider_key]: e.target.value }))
                        }
                        placeholder={integ.has_api_key ? "Enter new key to rotate..." : "Paste API key / token..."}
                        className="w-full rounded border border-[#242B38] bg-[#11141A] px-2.5 py-1.5 font-mono-tabular text-xs text-white"
                      />
                      <div className="grid grid-cols-3 gap-2">
                        <div>
                          <label className="text-[10px] text-[#6B7280]">RPM</label>
                          <input
                            type="number"
                            value={draft.rpm}
                            onChange={(e) =>
                              setLimitDrafts((prev) => ({
                                ...prev,
                                [integ.provider_key]: { ...draft, rpm: Number(e.target.value) },
                              }))
                            }
                            className="w-full rounded border border-[#242B38] bg-[#11141A] px-2 py-1 text-white"
                          />
                        </div>
                        <div>
                          <label className="text-[10px] text-[#6B7280]">Daily Cap</label>
                          <input
                            type="number"
                            value={draft.daily}
                            onChange={(e) =>
                              setLimitDrafts((prev) => ({
                                ...prev,
                                [integ.provider_key]: { ...draft, daily: Number(e.target.value) },
                              }))
                            }
                            className="w-full rounded border border-[#242B38] bg-[#11141A] px-2 py-1 text-white"
                          />
                        </div>
                        <div>
                          <label className="text-[10px] text-[#6B7280]">Budget $</label>
                          <input
                            type="number"
                            step="0.5"
                            value={draft.budget}
                            onChange={(e) =>
                              setLimitDrafts((prev) => ({
                                ...prev,
                                [integ.provider_key]: { ...draft, budget: Number(e.target.value) },
                              }))
                            }
                            className="w-full rounded border border-[#242B38] bg-[#11141A] px-2 py-1 text-white"
                          />
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="mt-3 flex items-center justify-between border-t border-[#242B38] pt-2.5">
                    <label className="flex items-center gap-1.5 text-[#D1D5DB]">
                      <input
                        type="checkbox"
                        checked={draft.enabled}
                        onChange={(e) =>
                          setLimitDrafts((prev) => ({
                            ...prev,
                            [integ.provider_key]: { ...draft, enabled: e.target.checked },
                          }))
                        }
                        className="accent-[#F97316]"
                      />
                      Enabled
                    </label>
                    <div className="flex gap-1.5">
                      {integ.has_api_key && (
                        <button
                          onClick={() => saveIntegration(integ.provider_key, true)}
                          className="rounded border border-red-500/30 px-2 py-1 text-[11px] text-red-400 hover:bg-red-500/10"
                        >
                          Clear
                        </button>
                      )}
                      <button
                        onClick={() => saveIntegration(integ.provider_key, false)}
                        disabled={savingKey === integ.provider_key}
                        className="inline-flex items-center gap-1 rounded bg-[#F97316] px-2.5 py-1 text-[11px] font-semibold text-[#0B0D10]"
                      >
                        <Save className="h-3 w-3" /> Save
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Scoring Weights & Scanner Settings */}
      {appSettings && (
        <section className="mb-6 grid gap-5 lg:grid-cols-2">
          <div className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white">Configurable Lead Score Weights</h2>
              <button
                onClick={saveAppConfig}
                className="inline-flex items-center gap-1 rounded bg-[#F97316] px-3 py-1 text-xs font-semibold text-[#0B0D10]"
              >
                <Save className="h-3.5 w-3.5" /> Save Weights
              </button>
            </div>
            <div className="grid gap-2 sm:grid-cols-2 text-xs">
              {Object.entries(appSettings.scoring_weights).map(([k, v]) => (
                <div
                  key={k}
                  className="flex items-center justify-between rounded border border-[#242B38] bg-[#0B0D10] px-3 py-1.5"
                >
                  <span className="font-mono-tabular text-[#D1D5DB]">{k}</span>
                  <input
                    type="number"
                    value={v}
                    onChange={(e) =>
                      setAppSettings({
                        ...appSettings,
                        scoring_weights: { ...appSettings.scoring_weights, [k]: Number(e.target.value) },
                      })
                    }
                    className="w-16 rounded border border-[#242B38] bg-[#11141A] px-2 py-0.5 text-right font-mono-tabular text-white"
                  />
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white">Provider Preferences &amp; Scanner</h2>
              <button
                onClick={saveAppConfig}
                className="inline-flex items-center gap-1 rounded bg-[#F97316] px-3 py-1 text-xs font-semibold text-[#0B0D10]"
              >
                <Save className="h-3.5 w-3.5" /> Save Config
              </button>
            </div>
            <div className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-[11px] text-[#9CA3AF]">Active Search Provider</label>
                  <select
                    value={appSettings.provider_preferences.active_search_provider || "brave_search"}
                    onChange={(e) =>
                      setAppSettings({
                        ...appSettings,
                        provider_preferences: {
                          ...appSettings.provider_preferences,
                          active_search_provider: e.target.value,
                        },
                      })
                    }
                    className="w-full rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-white"
                  >
                    <option value="brave_search">Brave Search API</option>
                    <option value="serper_search">Serper Search API</option>
                    <option value="tavily_search">Tavily Search API</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-[#9CA3AF]">Active AI Provider</label>
                  <select
                    value={appSettings.provider_preferences.active_ai_provider || "openai_ai"}
                    onChange={(e) =>
                      setAppSettings({
                        ...appSettings,
                        provider_preferences: {
                          ...appSettings.provider_preferences,
                          active_ai_provider: e.target.value,
                        },
                      })
                    }
                    className="w-full rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-white"
                  >
                    <option value="openai_ai">OpenAI</option>
                    <option value="anthropic_ai">Anthropic Claude</option>
                    <option value="gemini_ai">Google Gemini</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-[11px] text-[#9CA3AF]">HTTP Timeout (sec)</label>
                  <input
                    type="number"
                    value={Number(appSettings.scanner_config.timeout_seconds ?? 12)}
                    onChange={(e) =>
                      setAppSettings({
                        ...appSettings,
                        scanner_config: {
                          ...appSettings.scanner_config,
                          timeout_seconds: Number(e.target.value),
                        },
                      })
                    }
                    className="w-full rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-white"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-[#9CA3AF]">Max Pages / Site</label>
                  <input
                    type="number"
                    value={Number(appSettings.scanner_config.max_pages_per_site ?? 6)}
                    onChange={(e) =>
                      setAppSettings({
                        ...appSettings,
                        scanner_config: {
                          ...appSettings.scanner_config,
                          max_pages_per_site: Number(e.target.value),
                        },
                      })
                    }
                    className="w-full rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-white"
                  />
                </div>
              </div>

              <label className="flex items-center gap-2 text-[#D1D5DB]">
                <input
                  type="checkbox"
                  checked={Boolean(appSettings.scanner_config.respect_robots_txt ?? true)}
                  onChange={(e) =>
                    setAppSettings({
                      ...appSettings,
                      scanner_config: {
                        ...appSettings.scanner_config,
                        respect_robots_txt: e.target.checked,
                      },
                    })
                  }
                  className="accent-[#F97316]"
                />
                Respect target website robots.txt rules (SSRF protection is always enforced)
              </label>
            </div>
          </div>
        </section>
      )}

      {/* Suppression List & Consent Compliance */}
      <section className="rounded-md border border-[#242B38] bg-[#11141A] p-4">
        <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
          <ShieldCheck className="h-4 w-4 text-[#F97316]" />
          Suppression List &amp; Opt-Out Compliance
        </h2>

        <form onSubmit={addSuppression} className="mb-4 flex flex-wrap gap-2 text-xs">
          <select
            value={supChannel}
            onChange={(e) => setSupChannel(e.target.value)}
            className="rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-white"
          >
            <option value="email">Email</option>
            <option value="phone">Phone</option>
            <option value="whatsapp">WhatsApp</option>
            <option value="telegram">Telegram</option>
            <option value="viber">Viber</option>
            <option value="domain">Domain</option>
          </select>
          <input
            value={supValue}
            onChange={(e) => setSupValue(e.target.value)}
            placeholder="Contact or domain to suppress..."
            className="min-w-[200px] flex-1 rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-white"
          />
          <input
            value={supReason}
            onChange={(e) => setSupReason(e.target.value)}
            placeholder="Reason (e.g. Unsubscribed)"
            className="min-w-[180px] rounded border border-[#242B38] bg-[#0B0D10] px-2.5 py-1.5 text-white"
          />
          <button
            type="submit"
            className="rounded bg-[#F97316] px-4 py-1.5 font-semibold text-[#0B0D10] hover:bg-[#FB923C]"
          >
            Add Suppression
          </button>
        </form>

        <div className="space-y-1.5 text-xs">
          {!compliance?.suppression_list.length ? (
            <p className="text-[#6B7280]">No suppressed contacts yet.</p>
          ) : (
            compliance.suppression_list.map((entry) => (
              <div
                key={entry.id}
                className="flex items-center justify-between rounded border border-[#242B38] bg-[#0B0D10] px-3 py-2"
              >
                <div>
                  <span className="mr-2 rounded bg-[#161A22] px-1.5 py-0.5 text-[10px] uppercase text-[#FB923C]">
                    {entry.channel}
                  </span>
                  <span className="font-mono-tabular text-white">{entry.value_normalized}</span>
                  {entry.reason && <span className="ml-2 text-[#6B7280]">— {entry.reason}</span>}
                </div>
                <button
                  onClick={async () => {
                    await apiFetch(`/settings/suppression/${entry.id}`, { method: "DELETE" });
                    loadAll();
                  }}
                  className="text-[#6B7280] hover:text-red-400"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))
          )}
        </div>
      </section>
    </AppShell>
  );
}
