"use client";
import type { Envelope, PlotT, Requirements } from "@/lib/types";
import { FACING_NAME, FT, floorName, sqft } from "@/lib/units";
import { compassLabelPositions } from "@/lib/compass";

const ZONES = ["", "N", "NE", "E", "SE", "S", "SW", "W", "NW"];

/** Program summary + per-room table (advanced). Changes are returned as a whole Requirements object. */
export function RoomTable({ req, onChange }: { req: Requirements; onChange: (r: Requirements) => void }) {
  const set = (id: string, patch: Partial<Requirements["rooms"][number]>) =>
    onChange({ ...req, rooms: req.rooms.map((r) => (r.id === id ? { ...r, ...patch } : r)) });
  return (
    <div className="overflow-x-auto rounded-2xl border border-white/[0.07]">
      <table className="w-full text-sm">
        <thead>
          <tr className="bg-white/[0.03] text-left text-[11px] uppercase tracking-wider text-white/40">
            <th className="px-4 py-2.5 font-medium">Room</th><th className="font-medium">Floor</th><th className="font-medium">Min area (ft²)</th><th className="font-medium">Vastu zone</th>
          </tr>
        </thead>
        <tbody>
          {req.rooms.map((r) => (
            <tr key={r.id} className="border-t border-white/[0.05]">
              <td className="px-4 py-2 text-white/85">{r.label}{r.unit === "rental" && <span className="ml-1 text-xs text-white/40">(rental)</span>}</td>
              <td>
                {r.type === "stair" ? <span className="text-white/40">All</span> : (
                  <select value={r.floor} onChange={(e) => set(r.id, { floor: +e.target.value })}>
                    {Array.from({ length: req.floors }, (_, i) => <option key={i} value={i}>{floorName(i)}</option>)}
                  </select>
                )}
              </td>
              <td>
                <input type="number" className="w-24 rounded-lg border border-white/10 bg-white/[0.04] px-2 py-1 text-white" value={sqft(r.min_area_m2)}
                  onChange={(e) => set(r.id, { min_area_m2: Math.max(1, +e.target.value / 10.764), max_area_m2: Math.max(+e.target.value / 10.764 * 1.4, r.max_area_m2 || 0) })} />
              </td>
              <td>
                <select value={r.zone || ""} onChange={(e) => set(r.id, { zone: e.target.value || null })}>
                  {ZONES.map((z) => <option key={z} value={z}>{z || "any"}</option>)}
                </select>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Top-down sketch of the plot: road, compass, dimensions and (when known) the buildable area inside the setbacks. */
export function PlotDiagram({ plot, env, className = "" }: { plot: Pick<PlotT, "width_mm" | "depth_mm" | "facing" | "road_width_mm" | "corner">; env?: Envelope | null; className?: string }) {
  const W = Math.max(1000, plot.width_mm), D = Math.max(1000, plot.depth_mm);
  const road = Math.min(Math.max(plot.road_width_mm || 9000, 4000), 12000) * 0.5;
  const pad = Math.max(W, D) * 0.16;
  const vbW = W + pad * 2, vbH = D + pad * 2 + road;
  const Y = (y: number) => pad + D - y; // road side at the bottom
  const comp = compassLabelPositions(plot.facing);
  const fs = Math.max(W, D) * 0.06;
  return (
    <svg viewBox={`0 0 ${vbW} ${vbH}`} className={className} role="img" aria-label="Plot diagram">
      <defs>
        <pattern id="hatch" width={fs * 0.8} height={fs * 0.8} patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <line x1="0" y1="0" x2="0" y2={fs * 0.8} stroke="rgba(245,181,68,0.25)" strokeWidth={fs * 0.12} />
        </pattern>
      </defs>
      {/* road */}
      <rect x={0} y={pad + D + pad * 0.25} width={vbW} height={road} fill="rgba(255,255,255,0.05)" />
      <line x1={0} x2={vbW} y1={pad + D + pad * 0.25 + road / 2} y2={pad + D + pad * 0.25 + road / 2} stroke="rgba(255,255,255,0.25)" strokeWidth={fs * 0.08} strokeDasharray={`${fs} ${fs * 0.8}`} />
      <text x={vbW / 2} y={pad + D + pad * 0.25 + road / 2 - fs * 0.35} textAnchor="middle" fontSize={fs * 0.75} fill="rgba(255,255,255,0.45)" letterSpacing={fs * 0.1}>
        ROAD · {(plot.road_width_mm / 1000).toFixed(1)} m
      </text>
      {/* plot */}
      <rect x={pad} y={pad} width={W} height={D} rx={fs * 0.2} fill="rgba(255,255,255,0.025)" stroke="rgba(255,255,255,0.35)" strokeWidth={fs * 0.08} strokeDasharray={`${fs * 0.5} ${fs * 0.3}`} />
      {env && (
        <>
          <rect x={pad + env.x0} y={Y(env.y0 + env.depth)} width={env.width} height={env.depth} fill="url(#hatch)" stroke="#F5B544" strokeWidth={fs * 0.1} rx={fs * 0.1} />
          <text x={pad + env.x0 + env.width / 2} y={Y(env.y0 + env.depth / 2)} textAnchor="middle" fontSize={fs * 0.85} fill="#FCD34D">buildable</text>
          <text x={pad + env.x0 + env.width / 2} y={Y(env.y0 + env.depth / 2) + fs * 1.1} textAnchor="middle" fontSize={fs * 0.7} fill="rgba(252,211,77,0.7)">
            {(env.width / 1000).toFixed(1)} × {(env.depth / 1000).toFixed(1)} m
          </text>
        </>
      )}
      {/* dimensions */}
      <text x={pad + W / 2} y={pad - fs * 0.6} textAnchor="middle" fontSize={fs} fill="white">{Math.round(W / FT)} ft</text>
      <text x={pad + W + fs * 0.6} y={pad + D / 2} fontSize={fs} fill="white" dominantBaseline="middle">{Math.round(D / FT)} ft</text>
      {/* compass */}
      <g transform={`translate(${pad * 0.5} ${pad * 0.55})`}>
        <circle r={pad * 0.34} fill="rgba(255,255,255,0.04)" stroke="rgba(255,255,255,0.2)" strokeWidth={fs * 0.05} />
        {comp.map(({ d, x, y }) => (
          <text key={d} x={x * pad * 0.24} y={y * pad * 0.24} textAnchor="middle" dominantBaseline="middle" fontSize={fs * 0.55}
            fill={d === "N" ? "#FCD34D" : "rgba(255,255,255,0.5)"} fontWeight={d === "N" ? 700 : 400}>{d}</text>
        ))}
      </g>
      <text x={pad + W / 2} y={pad + D - fs * 0.6} textAnchor="middle" fontSize={fs * 0.6} fill="rgba(255,255,255,0.4)">
        {FACING_NAME[plot.facing]}-facing{plot.corner ? " · corner" : ""}
      </text>
    </svg>
  );
}

export function EnvelopeCard({ env, problems }: { env: Envelope; problems: string[] }) {
  const m = (v: number) => (v / 1000).toFixed(2);
  return (
    <div className="space-y-4 text-sm">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Stat k="Front setback" v={`${m(env.setbacks.front)} m`} />
        <Stat k="Rear setback" v={`${m(env.setbacks.rear)} m`} />
        <Stat k="Side setbacks" v={`${m(env.setbacks.left)} / ${m(env.setbacks.right)} m`} />
        <Stat k="Buildable area" v={`${m(env.width)} × ${m(env.depth)} m`} />
        <Stat k="Max per floor" v={`${sqft(env.max_footprint_m2)} ft²`} />
        <Stat k="Max built-up (FAR)" v={`${sqft(env.max_builtup_m2)} ft²`} />
        <Stat k="FAR / coverage" v={`${env.far} / ${Math.round(env.coverage * 100)}%`} />
        <Stat k="Max floors" v={env.max_floors === 1 ? "Ground" : `G+${env.max_floors - 1}`} />
      </div>
      {problems.length > 0 && (
        <ul className="list-disc space-y-1 rounded-2xl border border-amber-400/20 bg-amber-400/[0.07] p-4 pl-8 text-amber-100">
          {problems.map((p, i) => <li key={i}>{p}</li>)}
        </ul>
      )}
      <details className="group text-xs text-white/45">
        <summary className="cursor-pointer transition hover:text-white/80">Rules applied <span className="inline-block transition group-open:rotate-90">›</span></summary>
        <ul className="mt-2 list-disc space-y-0.5 pl-5">{env.sources.map((s, i) => <li key={i}>{s}</li>)}</ul>
      </details>
    </div>
  );
}

function Stat({ k, v }: { k: string; v: string }) {
  return (
    <div className="rounded-xl border border-white/[0.06] bg-white/[0.03] px-3 py-2.5">
      <div className="text-[10px] uppercase tracking-wider text-white/40">{k}</div>
      <div className="mt-0.5 font-medium tabular-nums text-white">{v}</div>
    </div>
  );
}
