import React from "react";

export function ConfidenceBadge({ level }: { level: string }) {
  const styles: Record<string, string> = {
    High: "border-emerald-500/30 bg-emerald-500/10 text-emerald-400",
    Medium: "border-amber-500/30 bg-amber-500/10 text-amber-300",
    Low: "border-zinc-500/30 bg-zinc-500/10 text-zinc-400",
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-medium ${
        styles[level] || styles.Low
      }`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          level === "High" ? "bg-emerald-400" : level === "Medium" ? "bg-amber-400" : "bg-zinc-400"
        }`}
      />
      {level}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const map: Record<string, string> = {
    Verified: "border-emerald-500/30 bg-emerald-500/10 text-emerald-400",
    "Public Link Found": "border-emerald-500/30 bg-emerald-500/10 text-emerald-400",
    "Link Available": "border-sky-500/30 bg-sky-500/10 text-sky-400",
    Discovered: "border-sky-500/30 bg-sky-500/10 text-sky-400",
    Unverified: "border-amber-500/30 bg-amber-500/10 text-amber-300",
    "Manual Verification Required": "border-amber-500/30 bg-amber-500/10 text-amber-300",
    "Unable to Verify": "border-zinc-500/30 bg-zinc-500/10 text-zinc-400",
    "Not Found": "border-zinc-700 bg-zinc-800/40 text-zinc-500",
    Unavailable: "border-red-500/30 bg-red-500/10 text-red-400",
    Rejected: "border-red-500/30 bg-red-500/10 text-red-400",
    enriched: "border-emerald-500/30 bg-emerald-500/10 text-emerald-400",
    completed: "border-emerald-500/30 bg-emerald-500/10 text-emerald-400",
    active: "border-emerald-500/30 bg-emerald-500/10 text-emerald-400",
    running: "border-[#F97316]/40 bg-[#F97316]/12 text-[#FB923C]",
    scanning: "border-[#F97316]/40 bg-[#F97316]/12 text-[#FB923C]",
    queued: "border-sky-500/30 bg-sky-500/10 text-sky-300",
    paused: "border-amber-500/30 bg-amber-500/10 text-amber-300",
    failed: "border-red-500/30 bg-red-500/10 text-red-400",
    paused_auth_error: "border-red-500/30 bg-red-500/10 text-red-400",
    not_configured: "border-zinc-700 bg-zinc-800/50 text-zinc-400",
    imported: "border-zinc-600/40 bg-zinc-700/20 text-zinc-300",
  };
  return (
    <span
      className={`inline-flex items-center rounded border px-2 py-0.5 text-[11px] font-medium ${
        map[status] || "border-[#242B38] bg-[#161A22] text-[#9CA3AF]"
      }`}
    >
      {status}
    </span>
  );
}

export function ScoreMeter({ score }: { score: number }) {
  const clamped = Math.max(0, Math.min(100, score));
  const barColor =
    clamped >= 70 ? "bg-[#F97316]" : clamped >= 40 ? "bg-amber-400" : "bg-zinc-500";
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-14 overflow-hidden rounded-full bg-[#242B38]">
        <div className={`h-full ${barColor}`} style={{ width: `${clamped}%` }} />
      </div>
      <span className="font-mono-tabular text-xs font-semibold text-white">{clamped}</span>
    </div>
  );
}
