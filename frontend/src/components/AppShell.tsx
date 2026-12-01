"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  Building2,
  GitMerge,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  Upload,
  X,
} from "lucide-react";
import { apiFetch, clearStoredToken, getStoredToken } from "@/lib/api";
import { PixelLogo } from "@/components/PixelLogo";
import type { User } from "@/lib/types";

const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/imports", label: "Imports", icon: Upload },
  { href: "/leads", label: "Leads", icon: Building2 },
  { href: "/deduplication", label: "Deduplication", icon: GitMerge },
  { href: "/processing", label: "Processing", icon: Activity },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({
  title,
  subtitle,
  actions,
  children,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      router.replace("/login");
      return;
    }
    apiFetch<User>("/auth/me")
      .then((u) => {
        setUser(u);
        setCheckingAuth(false);
      })
      .catch(() => {
        clearStoredToken();
        router.replace("/login");
      });
  }, [router]);

  const handleLogout = () => {
    clearStoredToken();
    router.replace("/login");
  };

  if (checkingAuth) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#0B0D10] text-sm text-[#9CA3AF]">
        <div className="flex items-center gap-3 rounded border border-[#242B38] bg-[#11141A] px-5 py-3">
          <span className="h-2 w-2 animate-pulse rounded-full bg-[#F97316]" />
          Verifying workspace session...
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen bg-[#0B0D10] text-[#F3F4F6]">
      {/* Desktop Sidebar */}
      <aside className="hidden w-60 shrink-0 flex-col border-r border-[#242B38] bg-[#11141A] lg:flex">
        <div className="flex h-14 items-center gap-2.5 border-b border-[#242B38] px-5">
          <PixelLogo size={28} />
          <div>
            <span className="text-sm font-semibold tracking-tight text-white">ParsLead</span>
            <span className="ml-1.5 rounded border border-[#242B38] bg-[#161A22] px-1.5 py-0.5 text-[10px] font-mono-tabular text-[#9CA3AF]">
              v1.0
            </span>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                  active
                    ? "border border-[#F97316]/30 bg-[#F97316]/12 text-[#FB923C]"
                    : "border border-transparent text-[#9CA3AF] hover:bg-[#161A22] hover:text-[#F3F4F6]"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="border-t border-[#242B38] p-3">
          <div className="mb-2 rounded-md border border-[#242B38] bg-[#161A22] px-3 py-2">
            <p className="truncate text-xs font-medium text-[#F3F4F6]">{user?.full_name || user?.email}</p>
            <p className="truncate text-[11px] text-[#6B7280]">{user?.email}</p>
          </div>
          <button
            onClick={handleLogout}
            className="flex w-full items-center gap-2 rounded-md px-3 py-1.5 text-xs font-medium text-[#9CA3AF] transition-colors hover:bg-[#1D232E] hover:text-white"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-black/70" onClick={() => setMobileOpen(false)} />
          <aside className="relative z-10 flex w-64 flex-col border-r border-[#242B38] bg-[#11141A] p-4">
            <div className="mb-4 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <PixelLogo size={24} />
                <span className="font-semibold text-white">ParsLead</span>
              </div>
              <button onClick={() => setMobileOpen(false)} className="text-[#9CA3AF] hover:text-white">
                <X className="h-5 w-5" />
              </button>
            </div>
            <nav className="space-y-1">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileOpen(false)}
                    className={`flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium ${
                      active ? "bg-[#F97316]/12 text-[#FB923C]" : "text-[#9CA3AF] hover:bg-[#161A22]"
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    {item.label}
                  </Link>
                );
              })}
            </nav>
          </aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex min-h-14 flex-wrap items-center justify-between gap-3 border-b border-[#242B38] bg-[#11141A]/80 px-5 py-3 backdrop-blur">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileOpen(true)}
              className="rounded border border-[#242B38] p-1.5 text-[#9CA3AF] hover:text-white lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div>
              <h1 className="text-base font-semibold text-white">{title}</h1>
              {subtitle && <p className="text-xs text-[#9CA3AF]">{subtitle}</p>}
            </div>
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>

        <main className="flex-1 p-5">{children}</main>
      </div>
    </div>
  );
}
