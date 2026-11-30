"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Job } from "@/lib/types";

const STEPS = [
  { at: 0, label: "Applying the bylaws" },
  { at: 0.08, label: "Sketching room layouts" },
  { at: 0.25, label: "Solving walls, doors and stairs" },
  { at: 0.75, label: "Checking every rule" },
  { at: 0.92, label: "Furnishing and scoring" },
];

type Rect = { x: number; y: number; w: number; h: number };

function rng(seed: number) {
  let s = seed >>> 0 || 1;
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
}

/** Splits the plot into room-like rectangles, like a quick architect's sketch. */
function sketch(W: number, D: number, seed: number): Rect[] {
  const r = rng(seed);
  const out: Rect[] = [];
  const split = (q: Rect, depth: number) => {
    const big = q.w * q.h > (W * D) / 7;
    if (depth > 3 || (!big && (depth > 1 && r() < 0.45))) {
      out.push(q);
      return;
    }
    const vertical = q.w > q.h ? r() < 0.75 : r() < 0.25;
    const k = 0.35 + r() * 0.3;
    if (vertical) {
      const a = Math.round(q.w * k);
      split({ x: q.x, y: q.y, w: a, h: q.h }, depth + 1);
      split({ x: q.x + a, y: q.y, w: q.w - a, h: q.h }, depth + 1);
    } else {
      const a = Math.round(q.h * k);
      split({ x: q.x, y: q.y, w: q.w, h: a }, depth + 1);
      split({ x: q.x, y: q.y + a, w: q.w, h: q.h - a }, depth + 1);
    }
  };
  split({ x: 0, y: 0, w: W, h: D }, 0);
  return out;
}

const FILLS = ["#F6E7C8", "#D6E6F5", "#F7D2C4", "#CDEBE6", "#DDEBD3", "#F9E3A1", "#DCD6EC", "#EFEAE0"];

/** Animated "the AI is drawing your plan" card shown while a plan job runs. */
export default function GeneratingCard({ job, title = "Designing your home", aspect = 0.75 }: { job: Job; title?: string; aspect?: number }) {
  const [cycle, setCycle] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { box.current?.scrollIntoView({ behavior: "smooth", block: "center" }); }, []);
  useEffect(() => {
    const a = setInterval(() => setCycle((c) => c + 1), 2600);
    const t0 = Date.now();
    const b = setInterval(() => setElapsed(Math.round((Date.now() - t0) / 1000)), 1000);
    return () => { clearInterval(a); clearInterval(b); };
  }, []);
  const W = 300, D = Math.round(300 / Math.max(0.4, Math.min(1.6, aspect)));
  const rooms = useMemo(() => sketch(W, D, 7 + cycle * 101), [W, D, cycle]);
  const p = job.progress;
  const active = STEPS.reduce((k, s, i) => (p >= s.at ? i : k), 0);

  return (
    <div ref={box} className="card animate-rise grid items-center gap-6 overflow-hidden p-6 md:grid-cols-[220px_1fr]">
      <div className="relative mx-auto w-full max-w-[220px]">
        <svg viewBox={`-12 -12 ${W + 24} ${D + 24}`} className="w-full">
          <defs>
            <linearGradient id="scan" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" stopColor="#F5B544" stopOpacity="0" />
              <stop offset="1" stopColor="#F5B544" stopOpacity="0.35" />
            </linearGradient>
            <pattern id="grid" width="15" height="15" patternUnits="userSpaceOnUse">
              <path d="M15 0H0V15" fill="none" stroke="rgba(255,255,255,0.05)" strokeWidth="1" />
            </pattern>
          </defs>
          <rect x={-12} y={-12} width={W + 24} height={D + 24} rx={10} fill="rgba(255,255,255,0.02)" />
          <rect x={0} y={0} width={W} height={D} fill="url(#grid)" stroke="rgba(255,255,255,0.25)" strokeDasharray="6 5" />
          <g key={cycle}>
            {rooms.map((q, i) => {
              const len = 2 * (q.w + q.h);
              return (
                <g key={i}>
                  <rect x={q.x + 3} y={q.y + 3} width={q.w - 6} height={q.h - 6} rx={3} fill={FILLS[i % FILLS.length]}
                    className="bp-fill" style={{ animationDelay: `${0.25 + i * 0.12}s` }} />
                  <rect x={q.x} y={q.y} width={q.w} height={q.h} fill="none" stroke="#F4EFE6" strokeWidth={3}
                    className="bp-draw" style={{ strokeDasharray: len, strokeDashoffset: len, animationDelay: `${i * 0.12}s` }} />
                </g>
              );
            })}
          </g>
          <rect x={0} width={W} height={40} fill="url(#scan)" className="bp-scan" style={{ ["--h" as string]: `${D}px` }} />
        </svg>
      </div>
      <div className="space-y-4">
        <div className="flex items-baseline justify-between gap-3">
          <div className="font-display text-3xl text-white">{title}</div>
          <div className="text-xs tabular-nums text-white/40">{elapsed}s</div>
        </div>
        <ol className="space-y-2">
          {STEPS.map((s, i) => (
            <li key={s.label} className={`flex items-center gap-3 text-sm transition ${i < active ? "text-white/45" : i === active ? "text-white" : "text-white/25"}`}>
              <span className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[10px] ${i < active ? "bg-ember-400 text-night-950" : i === active ? "border border-ember-300 text-ember-300" : "border border-white/15"}`}>
                {i < active ? "✓" : i === active ? <span className="h-1.5 w-1.5 animate-ping rounded-full bg-ember-300" /> : ""}
              </span>
              {i === active && job.message ? job.message : s.label}
            </li>
          ))}
        </ol>
        <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
          <div className="h-full rounded-full bg-gradient-to-r from-ember-500 to-ember-300 transition-all duration-700" style={{ width: `${Math.max(4, p * 100)}%` }} />
        </div>
      </div>
    </div>
  );
}
