"use client";
import { useState } from "react";
import type { PlotT } from "@/lib/types";
import { FT } from "@/lib/units";

export default function PlotForm({ initial, onChange }: { initial?: Partial<PlotT>; onChange: (p: PlotT) => void }) {
  const [unit, setUnit] = useState<"ft" | "m">("ft");
  const k = unit === "ft" ? FT : 1000;
  const [w, setW] = useState(initial?.width_mm ? +(initial.width_mm / FT).toFixed(1) : 30);
  const [d, setD] = useState(initial?.depth_mm ? +(initial.depth_mm / FT).toFixed(1) : 40);
  const [facing, setFacing] = useState<PlotT["facing"]>(initial?.facing || "E");
  const [road, setRoad] = useState(initial?.road_width_mm ? initial.road_width_mm / 1000 : 9);
  const [corner, setCorner] = useState(!!initial?.corner);

  const emit = (p: Partial<{ w: number; d: number; facing: PlotT["facing"]; road: number; corner: boolean; unit: "ft" | "m" }>) => {
    const kk = (p.unit ?? unit) === "ft" ? FT : 1000;
    onChange({
      width_mm: Math.round((p.w ?? w) * kk), depth_mm: Math.round((p.d ?? d) * kk), facing: p.facing ?? facing,
      road_width_mm: Math.round((p.road ?? road) * 1000), corner: p.corner ?? corner, city: "bengaluru",
    });
  };
  const switchUnit = (u: "ft" | "m") => {
    if (u === unit) return;
    const nk = u === "ft" ? FT : 1000;
    const nw = +((w * k) / nk).toFixed(1), nd = +((d * k) / nk).toFixed(1);
    setUnit(u);
    setW(nw);
    setD(nd);
    emit({ unit: u, w: nw, d: nd });
  };

  return (
    <div className="grid gap-4">
      <div>
        <span className="label">Plot size</span>
        <div className="flex items-center gap-2">
          <input type="number" className="input min-w-0 text-center" min={10} value={w} aria-label="Plot width"
            onChange={(e) => { setW(+e.target.value); emit({ w: +e.target.value }); }} />
          <span className="text-ink-500">×</span>
          <input type="number" className="input min-w-0 text-center" min={10} value={d} aria-label="Plot depth"
            onChange={(e) => { setD(+e.target.value); emit({ d: +e.target.value }); }} />
          <div className="flex">
            {(["ft", "m"] as const).map((u) => (
              <button key={u} type="button" className={unit === u ? "chip-on" : "chip"} onClick={() => switchUnit(u)}>{u}</button>
            ))}
          </div>
        </div>
        <p className="mt-1 text-xs text-ink-500">Width along the road × depth from the road.</p>
      </div>
      <div>
        <span className="label">Road side (facing)</span>
        <div className="grid grid-cols-4 gap-1.5">
          {(["N", "E", "S", "W"] as const).map((f) => (
            <button key={f} type="button" className={facing === f ? "chip-on" : "chip"} onClick={() => { setFacing(f); emit({ facing: f }); }}>
              {{ N: "North", E: "East", S: "South", W: "West" }[f]}
            </button>
          ))}
        </div>
      </div>
      <div className="grid grid-cols-2 items-end gap-4">
      <div>
        <span className="label">Road width (m)</span>
        <input type="number" className="input" min={3} step={0.5} value={road}
          onChange={(e) => { setRoad(+e.target.value); emit({ road: +e.target.value }); }} />
      </div>
      <div className="flex flex-col gap-1 pb-1">
        <label className="flex items-center gap-2 text-sm text-white/75">
          <input type="checkbox" checked={corner} onChange={(e) => { setCorner(e.target.checked); emit({ corner: e.target.checked }); }} />
          Corner plot
        </label>
        <span className="text-xs text-white/40">City: Bengaluru</span>
      </div>
      </div>
    </div>
  );
}
