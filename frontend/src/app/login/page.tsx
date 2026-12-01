"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ShieldCheck } from "lucide-react";
import { apiFetch, setStoredToken } from "@/lib/api";
import type { User } from "@/lib/types";

interface AuthResponse {
  access_token: string;
  user: User;
}

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [bootstrapHint, setBootstrapHint] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<{ has_users: boolean; bootstrap_admin_email: string | null }>("/auth/status", {
      skipAuthRedirect: true,
    })
      .then((res) => {
        if (res.bootstrap_admin_email) {
          setBootstrapHint(res.bootstrap_admin_email);
        }
        if (!res.has_users) {
          setMode("register");
        }
      })
      .catch(() => undefined);
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const endpoint = mode === "login" ? "/auth/login" : "/auth/register";
      const payload =
        mode === "login"
          ? { email, password }
          : { email, password, full_name: fullName || undefined };
      const res = await apiFetch<AuthResponse>(endpoint, {
        method: "POST",
        body: JSON.stringify(payload),
        skipAuthRedirect: true,
      });
      setStoredToken(res.access_token);
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#0B0D10] px-4">
      <div className="w-full max-w-md rounded-lg border border-[#242B38] bg-[#11141A] p-7">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded bg-[#F97316] text-sm font-bold text-[#0B0D10]">
            LF
          </div>
          <div>
            <h1 className="text-lg font-semibold text-white">LeadForge</h1>
            <p className="text-xs text-[#9CA3AF]">B2B Lead Intelligence &amp; Enrichment Platform</p>
          </div>
        </div>

        <div className="mb-5 grid grid-cols-2 rounded-md border border-[#242B38] bg-[#0B0D10] p-1 text-xs font-medium">
          <button
            type="button"
            onClick={() => setMode("login")}
            className={`rounded py-1.5 transition-colors ${
              mode === "login" ? "bg-[#161A22] text-white" : "text-[#9CA3AF] hover:text-white"
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => setMode("register")}
            className={`rounded py-1.5 transition-colors ${
              mode === "register" ? "bg-[#161A22] text-white" : "text-[#9CA3AF] hover:text-white"
            }`}
          >
            Create Account
          </button>
        </div>

        {bootstrapHint && mode === "login" && (
          <div className="mb-4 flex items-start gap-2 rounded border border-[#242B38] bg-[#161A22] px-3 py-2 text-xs text-[#9CA3AF]">
            <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#F97316]" />
            <span>
              Dev bootstrap account available: <code className="text-white">{bootstrapHint}</code>
            </span>
          </div>
        )}

        {error && (
          <div className="mb-4 rounded border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-300">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === "register" && (
            <div>
              <label className="mb-1.5 block text-xs font-medium text-[#9CA3AF]">Full Name</label>
              <input
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Alex Mercer"
                className="w-full rounded-md border border-[#242B38] bg-[#0B0D10] px-3 py-2 text-sm text-white outline-none focus:border-[#F97316]"
              />
            </div>
          )}

          <div>
            <label className="mb-1.5 block text-xs font-medium text-[#9CA3AF]">Email</label>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="operator@company.com"
              className="w-full rounded-md border border-[#242B38] bg-[#0B0D10] px-3 py-2 text-sm text-white outline-none focus:border-[#F97316]"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-[#9CA3AF]">Password</label>
            <input
              type="password"
              required
              minLength={8}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Minimum 8 characters"
              className="w-full rounded-md border border-[#242B38] bg-[#0B0D10] px-3 py-2 text-sm text-white outline-none focus:border-[#F97316]"
            />
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-md bg-[#F97316] px-4 py-2 text-sm font-semibold text-[#0B0D10] transition-colors hover:bg-[#FB923C] disabled:opacity-50"
          >
            {loading ? "Authenticating..." : mode === "login" ? "Sign In" : "Create Workspace Account"}
          </button>
        </form>
      </div>
    </div>
  );
}
