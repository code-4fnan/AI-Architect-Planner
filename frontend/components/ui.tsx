"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, getToken, setToken } from "@/lib/api";
import type { Job, Scores } from "@/lib/types";

export function Logo({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <defs>
        <linearGradient id="lg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#FCD34D" />
          <stop offset="1" stopColor="#E8992F" />
        </linearGradient>
      </defs>
      <path d="M4 15 16 5l12 10v12a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1z" fill="url(#lg)" />
      <path d="M12 28v-8h8v8" fill="#0D0F12" />
    </svg>
  );
}

export function Nav() {
  const path = usePathname();
  const [user, setUser] = useState<{ email: string; name: string; is_guest: boolean } | null>(null);
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    if (getToken()) api("/auth/me").then(setUser).catch(() => setUser(null));
  }, [path]);
  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 8);
    on();
    window.addEventListener("scroll", on);
    return () => window.removeEventListener("scroll", on);
  }, []);
  const link = (href: string, label: string) => (
    <Link href={href} className={`rounded-full px-3 py-1.5 transition ${path?.startsWith(href) ? "bg-white/10 text-white" : "text-white/60 hover:text-white"}`}>
      {label}
    </Link>
  );
  return (
    <header className={`sticky top-0 z-40 transition ${scrolled || path !== "/" ? "border-b border-white/[0.06] bg-night-900/70 backdrop-blur-xl" : ""}`}>
      <div className="mx-auto flex max-w-7xl items-center justify-between px-5 py-3">
        <Link href="/" className="flex items-center gap-2.5">
          <Logo className="h-7 w-7" />
          <span className="font-display text-xl tracking-tight text-white">AI House Planner</span>
        </Link>
        <nav className="flex items-center gap-1 text-sm">
          {link("/projects", "My homes")}
          {link("/rates", "Rates")}
          {user ? (
            <button className="ml-2 flex items-center gap-2 rounded-full border border-white/10 py-1 pl-1 pr-3 text-white/70 transition hover:border-white/25 hover:text-white"
              onClick={() => { setToken(null); location.href = "/login"; }} title="Sign out">
              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-gradient-to-br from-ember-300 to-ember-500 text-[11px] font-bold text-night-950">
                {(user.is_guest ? "G" : (user.name || user.email)[0]).toUpperCase()}
              </span>
              <span className="hidden sm:inline">{user.is_guest ? "Guest" : user.name || user.email}</span>
              <span className="text-white/30">· Sign out</span>
            </button>
          ) : (
            <Link href="/login" className="btn-ghost ml-2 py-1.5">Sign in</Link>
          )}
        </nav>
      </div>
    </header>
  );
}

/** Ensures a session exists; sends people to sign in (or continue as guest) otherwise. */
export function useAuth() {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!getToken()) {
      location.href = `/login?next=${encodeURIComponent(location.pathname)}`;
      return;
    }
    setReady(true);
  }, []);
  return ready;
}

const SCORE_ROWS: [keyof Scores, string, string][] = [
  ["quality", "Design quality", "✦"],
  ["vastu", "Vastu", "◈"],
  ["light", "Natural light", "☀"],
  ["efficiency", "Space efficiency", "▦"],
  ["privacy", "Privacy", "◐"],
  ["stacking", "Stacked plumbing", "≋"],
];

export function ScoreBars({ scores, compact }: { scores: Scores; compact?: boolean }) {
  return (
    <div className={compact ? "space-y-1.5" : "space-y-3"}>
      {SCORE_ROWS.filter(([k]) => typeof scores[k] === "number").map(([k, label, icon]) => {
        const v = scores[k] as number;
        return (
          <div key={k} className="flex items-center gap-3 text-xs">
            {!compact && <span className="w-4 text-center text-white/40">{icon}</span>}
            <span className={`${compact ? "w-24" : "w-32"} shrink-0 text-white/55`}>{label}</span>
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/[0.06]">
              <div className="h-full rounded-full bg-gradient-to-r from-ember-500 to-ember-300 transition-all duration-700" style={{ width: `${Math.max(2, v)}%` }} />
            </div>
            <span className="w-7 text-right tabular-nums text-white/80">{v}</span>
          </div>
        );
      })}
    </div>
  );
}

/** Circular score badge. */
export function ScoreRing({ value, size = 64, label }: { value: number; size?: number; label?: string }) {
  const r = size / 2 - 5, c = 2 * Math.PI * r;
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} stroke="rgba(255,255,255,0.08)" strokeWidth={4} fill="none" />
        <circle cx={size / 2} cy={size / 2} r={r} stroke="url(#ring)" strokeWidth={4} fill="none" strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={c * (1 - value / 100)} className="transition-all duration-1000" />
        <defs>
          <linearGradient id="ring"><stop offset="0" stopColor="#E8992F" /><stop offset="1" stopColor="#FCD34D" /></linearGradient>
        </defs>
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="font-display text-xl leading-none text-white" style={{ fontSize: size * 0.32 }}>{value}</span>
        {label && <span className="text-[9px] uppercase tracking-wider text-white/40">{label}</span>}
      </div>
    </div>
  );
}

export function JobBar({ job }: { job: Job | null }) {
  if (!job) return null;
  const pct = Math.max(3, job.progress * 100);
  return (
    <div className="overflow-hidden rounded-2xl border border-ember-400/20 bg-ember-400/[0.06] p-4 text-sm">
      <div className="mb-2.5 flex items-center justify-between text-ember-300">
        <span className="flex items-center gap-2">
          <span className="relative flex h-2 w-2"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-ember-300 opacity-75" /><span className="relative inline-flex h-2 w-2 rounded-full bg-ember-300" /></span>
          {job.message}
        </span>
        <span className="tabular-nums">{Math.round(job.progress * 100)}%</span>
      </div>
      <div className="h-1 overflow-hidden rounded-full bg-white/10">
        <div className="h-full rounded-full bg-gradient-to-r from-ember-500 to-ember-300 transition-all duration-500" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export function ErrorNote({ msg }: { msg: string | null }) {
  if (!msg) return null;
  return <div className="rounded-2xl border border-red-400/25 bg-red-500/10 p-3.5 text-sm text-red-200">{msg}</div>;
}

export function Disclaimer() {
  return (
    <p className="mx-auto max-w-3xl text-center text-xs leading-relaxed text-white/35">
      Draft plans for discussion only. They are not structural designs or approval drawings; a licensed architect or
      engineer must review the plan, design the structure and sign anything submitted for approval. Bylaw values are
      illustrative. Verify them against the current official rules.
    </p>
  );
}

export function Page({ children, wide }: { children: React.ReactNode; wide?: boolean }) {
  return <div className={`mx-auto ${wide ? "max-w-[1500px]" : "max-w-6xl"} px-5 py-10`}>{children}</div>;
}
