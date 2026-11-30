"use client";
import { useMemo, useRef, useState } from "react";
import type { Envelope, FloorPlan, Furniture, Opening, RoomGeom } from "@/lib/types";
import { ROOM_COLORS, ftIn, sqft } from "@/lib/units";
import { HIGHLIGHT_COLOR, type Highlight } from "@/lib/diff";

const GRID = 300;
const MARGIN = 1400;

type Drag = { id: string; mode: "move" | "l" | "r" | "t" | "b"; sx: number; sy: number; orig: RoomGeom } | null;

interface Props {
  floor: FloorPlan;
  envelope: Envelope;
  editable?: boolean;
  compact?: boolean;
  selected?: string | null;
  onSelect?: (id: string | null) => void;
  onRectChange?: (roomId: string, rect: [number, number, number, number]) => void;
  className?: string;
  showFurniture?: boolean;
  /** rooms to outline (before/after comparison) */
  highlight?: Record<string, Highlight>;
}

/** Interactive 2D floor plan. Plot coordinates are mm with y = 0 at the road (drawn at the bottom). */
export default function PlanSvg({ floor, envelope, editable, compact, selected, onSelect, onRectChange, className, showFurniture = true, highlight }: Props) {
  const W = envelope.plot.width_mm;
  const D = envelope.plot.depth_mm;
  const svgRef = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<Drag>(null);
  const [preview, setPreview] = useState<RoomGeom | null>(null);
  const Y = (y: number) => D - y;
  const m = compact ? 400 : MARGIN;

  const toPlot = (e: React.PointerEvent) => {
    const svg = svgRef.current!;
    const pt = svg.createSVGPoint();
    pt.x = e.clientX;
    pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM()!.inverse());
    return { x: p.x, y: D - p.y };
  };
  const snap = (v: number) => Math.round(v / GRID) * GRID;

  const onDown = (e: React.PointerEvent, r: RoomGeom, mode: NonNullable<Drag>["mode"]) => {
    if (!editable) return;
    e.stopPropagation();
    (e.target as Element).setPointerCapture?.(e.pointerId);
    const p = toPlot(e);
    onSelect?.(r.id);
    setDrag({ id: r.id, mode, sx: p.x, sy: p.y, orig: r });
    setPreview(r);
  };

  const onMove = (e: React.PointerEvent) => {
    if (!drag) return;
    const p = toPlot(e);
    const dx = snap(p.x - drag.sx);
    const dy = snap(p.y - drag.sy);
    const o = drag.orig;
    let { x, y, w, h } = o;
    if (drag.mode === "move") {
      x += dx;
      y += dy;
    } else if (drag.mode === "l") {
      x += dx;
      w -= dx;
    } else if (drag.mode === "r") w += dx;
    else if (drag.mode === "b") {
      y += dy;
      h -= dy;
    } else if (drag.mode === "t") h += dy;
    const bx0 = envelope.x0, by0 = envelope.y0, bx1 = envelope.x0 + envelope.width, by1 = envelope.y0 + envelope.depth;
    w = Math.max(900, w);
    h = Math.max(900, h);
    x = Math.min(Math.max(x, bx0), bx1 - w);
    y = Math.min(Math.max(y, by0), by1 - h);
    w = Math.min(w, bx1 - x);
    h = Math.min(h, by1 - y);
    setPreview({ ...o, x, y, w, h });
  };

  const onUp = () => {
    if (drag && preview) {
      const o = drag.orig;
      if (preview.x !== o.x || preview.y !== o.y || preview.w !== o.w || preview.h !== o.h) {
        onRectChange?.(preview.id, [preview.x, preview.y, preview.w, preview.h]);
      }
    }
    setDrag(null);
    setPreview(null);
  };

  const rooms = useMemo(() => floor.rooms.map((r) => (preview && r.id === preview.id ? preview : r)), [floor.rooms, preview]);
  const gaps = useMemo(() => floor.openings.filter((o) => o.type !== "ventilator" || true), [floor.openings]);

  return (
    <svg
      ref={svgRef}
      viewBox={`${-m} ${-m} ${W + 2 * m} ${D + 2 * m}`}
      className={className}
      onPointerMove={onMove}
      onPointerUp={onUp}
      onPointerLeave={onUp}
      onClick={() => editable && onSelect?.(null)}
      style={{ touchAction: "none", userSelect: "none" }}
      role="img"
      aria-label={`Floor ${floor.level} plan`}
    >
      <rect x={0} y={0} width={W} height={D} fill="#FFFFFF" stroke="#9AA19C" strokeWidth={25} strokeDasharray="120 80" />
      <rect x={envelope.x0} y={Y(envelope.y0 + envelope.depth)} width={envelope.width} height={envelope.depth}
        fill="none" stroke="#C9CEC9" strokeWidth={12} strokeDasharray="60 60" />
      {floor.voids?.map((v, i) => (
        <g key={`v${i}`}>
          <rect x={v.x} y={Y(v.y + v.h)} width={v.w} height={v.h} fill={v.kind === "terrace" ? "#EEF3E6" : v.kind === "shaft" ? "#FFFFFF" : "#F7F7F2"}
            stroke="#D0D0D0" strokeWidth={10} strokeDasharray="60 40" />
          {v.kind === "shaft" && (
            <path d={`M${v.x} ${Y(v.y)}L${v.x + v.w} ${Y(v.y + v.h)}M${v.x} ${Y(v.y + v.h)}L${v.x + v.w} ${Y(v.y)}`} stroke="#C8C8C8" strokeWidth={8} />
          )}
          {!compact && v.label && (
            <text x={v.x + v.w / 2} y={Y(v.y + v.h / 2) + 60} textAnchor="middle" fontSize={Math.min(200, v.w / (v.label.length * 0.6))} fill="#8A918C">
              {v.label}
            </text>
          )}
        </g>
      ))}
      {rooms.map((r) => (
        <rect key={`f-${r.id}`} x={r.x} y={Y(r.y + r.h)} width={r.w} height={r.h} fill={ROOM_COLORS[r.type] || "#EEE"}
          stroke={selected === r.id ? "#D98A2B" : "none"} strokeWidth={selected === r.id ? 60 : 0}
          onPointerDown={(e) => onDown(e, r, "move")} onClick={(e) => { e.stopPropagation(); editable && onSelect?.(r.id); }}
          style={{ cursor: editable ? "move" : "default" }} />
      ))}
      {!preview &&
        floor.walls.map((w, i) => (
          <line key={`w${i}`} x1={w.x1} y1={Y(w.y1)} x2={w.x2} y2={Y(w.y2)} stroke="#2B2B2B" strokeWidth={w.thickness} strokeLinecap="square" />
        ))}
      {preview &&
        rooms.map((r) => (
          <rect key={`o-${r.id}`} x={r.x} y={Y(r.y + r.h)} width={r.w} height={r.h} fill="none" stroke="#2B2B2B" strokeWidth={r.id === preview.id ? 40 : 80} />
        ))}
      {!preview && gaps.map((o, i) => <OpeningMark key={`o${i}`} o={o} Y={Y} rooms={floor.rooms} />)}
      {highlight && rooms.filter((r) => highlight[r.id]).map((r) => (
        <rect key={`hl-${r.id}`} x={r.x + 60} y={Y(r.y + r.h) + 60} width={r.w - 120} height={r.h - 120} rx={80}
          fill={HIGHLIGHT_COLOR[highlight[r.id]]} fillOpacity={0.16} stroke={HIGHLIGHT_COLOR[highlight[r.id]]} strokeWidth={70}
          strokeDasharray={highlight[r.id] === "removed" ? "220 140" : undefined} pointerEvents="none" />
      ))}
      {!preview && !compact && showFurniture && (floor.furniture || []).map((f, i) => <FurnitureMark key={`fu${i}`} f={f} Y={Y} />)}
      {rooms
        .filter((r) => r.type === "stair")
        .map((r) =>
          Array.from({ length: 9 }, (_, i) => {
            const horiz = r.w >= r.h;
            const t = (i + 1) / 10;
            return horiz ? (
              <line key={`s${i}`} x1={r.x + r.w * t} y1={Y(r.y)} x2={r.x + r.w * t} y2={Y(r.y + r.h)} stroke="#7A6FA0" strokeWidth={15} />
            ) : (
              <line key={`s${i}`} x1={r.x} y1={Y(r.y + r.h * t)} x2={r.x + r.w} y2={Y(r.y + r.h * t)} stroke="#7A6FA0" strokeWidth={15} />
            );
          }),
        )}
      {!compact &&
        rooms.map((r) => {
          const size = Math.max(120, Math.min(min(r) >= 2400 ? 260 : 190, (r.w - 250) / (r.label.length * 0.62)));
          const dims = `${ftIn(r.w)} x ${ftIn(r.h)}`;
          const [lx, ly] = preview || !showFurniture ? [r.x + r.w / 2, r.y + r.h / 2]
            : labelSpot(r, floor.furniture || [], Math.max(r.label.length * 0.62, 4.5) * size, size * 3.2);
          return (
            <g key={`t-${r.id}`} pointerEvents="none">
              <text x={lx} y={Y(ly) - size * 0.3} textAnchor="middle" fontSize={size} fontWeight={600} fill="#1C1F1D">
                {r.label}
              </text>
              <text x={lx} y={Y(ly) + size * 0.85} textAnchor="middle"
                fontSize={Math.max(110, Math.min(size * 0.8, (r.w - 250) / (dims.length * 0.56)))} fill="#3B413D">
                {dims}
              </text>
              {min(r) >= 2100 && (
                <text x={lx} y={Y(ly) + size * 1.85} textAnchor="middle" fontSize={size * 0.7} fill="#6B736E">
                  {sqft((r.w * r.h) / 1e6)} sq ft
                </text>
              )}
            </g>
          );
        })}
      {compact &&
        rooms.map((r) => (
          <text key={`c-${r.id}`} x={r.x + r.w / 2} y={Y(r.y + r.h / 2) + 90} textAnchor="middle"
            fontSize={Math.max(140, Math.min(320, (r.w - 150) / (r.label.length * 0.62)))} fill="#3B413D" pointerEvents="none">
            {r.label}
          </text>
        ))}
      {editable &&
        selected &&
        (() => {
          const r = rooms.find((q) => q.id === selected);
          if (!r || r.type === "stair") return null;
          const hs = 260;
          const handles: [NonNullable<Drag>["mode"], number, number, string][] = [
            ["l", r.x, r.y + r.h / 2, "ew-resize"],
            ["r", r.x + r.w, r.y + r.h / 2, "ew-resize"],
            ["b", r.x + r.w / 2, r.y, "ns-resize"],
            ["t", r.x + r.w / 2, r.y + r.h, "ns-resize"],
          ];
          return handles.map(([mode, hx, hy, cur]) => (
            <rect key={mode} x={hx - hs / 2} y={Y(hy) - hs / 2} width={hs} height={hs} rx={60} fill="#D98A2B" stroke="white" strokeWidth={40}
              style={{ cursor: cur }} onPointerDown={(e) => onDown(e, r, mode)} />
          ));
        })()}
      {!compact && <NorthArrow facing={envelope.plot.facing} x={W + 700} y={700} />}
      {!compact && (
        <text x={W / 2} y={D + 800} textAnchor="middle" fontSize={260} fontWeight={600} fill="#3B413D">
          ROAD
        </text>
      )}
    </svg>
  );
}

const min = (r: RoomGeom) => Math.min(r.w, r.h);

/** Label centre (plot mm) that avoids furniture; mirrors planner/render/drawing.py label_spot. */
function labelSpot(r: RoomGeom, furniture: Furniture[], tw: number, th: number): [number, number] {
  const items = furniture.filter((f) => f.room === r.id);
  let best: [number, number] = [r.x + r.w / 2, r.y + r.h / 2];
  let bestHit: number | null = null;
  for (const fy of [0.5, 0.35, 0.65, 0.22, 0.78]) {
    for (const fx of [0.5, 0.33, 0.67, 0.25, 0.75]) {
      const cx = r.x + r.w * fx, cy = r.y + r.h * fy;
      const x0 = cx - tw / 2, x1 = cx + tw / 2, y0 = cy - th * 0.6, y1 = cy + th * 0.4;
      if (x0 < r.x + 100 || x1 > r.x + r.w - 100 || y0 < r.y + 100 || y1 > r.y + r.h - 100) continue;
      const hit = items.reduce((a, f) => a + Math.max(0, Math.min(x1, f.x + f.w) - Math.max(x0, f.x)) * Math.max(0, Math.min(y1, f.y + f.h) - Math.max(y0, f.y)), 0);
      if (bestHit === null || hit < bestHit - 1e3) {
        best = [cx, cy];
        bestHit = hit;
      }
      if (hit === 0) return best;
    }
  }
  return best;
}

const FURN_FILL: Record<string, string> = { wardrobe: "#E9E4DA", counter: "#F1ECE6", car: "#F4F4F4", shower: "#EAF4F7" };

function FurnitureMark({ f, Y }: { f: Furniture; Y: (y: number) => number }) {
  const { x, y, w, h, type } = f;
  const extra: React.ReactNode[] = [];
  if (type === "bed") {
    const s = f.against || "back";
    const [x1, y1, x2, y2] = s === "back" ? [x, y + h - 450, x + w, y + h - 450] : s === "front" ? [x, y + 450, x + w, y + 450]
      : s === "left" ? [x + 450, y, x + 450, y + h] : [x + w - 450, y, x + w - 450, y + h];
    extra.push(<line key="p" x1={x1} y1={Y(y1)} x2={x2} y2={Y(y2)} stroke="#B5B5B5" strokeWidth={10} />);
  } else if (["wc", "basin", "sink", "hob"].includes(type)) {
    extra.push(<circle key="c" cx={x + w / 2} cy={Y(y + h / 2)} r={Math.min(w, h) * 0.32} fill="none" stroke="#8C8C8C" strokeWidth={10} />);
  } else if (type === "shower") {
    extra.push(<line key="s" x1={x} y1={Y(y)} x2={x + w} y2={Y(y + h)} stroke="#B8CDD4" strokeWidth={8} />);
  } else if (type === "car") {
    extra.push(<rect key="cab" x={x + w * 0.15} y={Y(y + h * 0.7)} width={w * 0.7} height={h * 0.45} fill="none" stroke="#A8A8A8" strokeWidth={10} />);
  }
  return (
    <g pointerEvents="none">
      <rect x={x} y={Y(y + h)} width={w} height={h} fill={FURN_FILL[type] || "#FFFFFF"} stroke="#8C8C8C" strokeWidth={12} />
      {extra}
    </g>
  );
}

function OpeningMark({ o, Y, rooms }: { o: Opening; Y: (y: number) => number; rooms: RoomGeom[] }) {
  const horiz = o.y1 === o.y2;
  const erase = <line x1={o.x1} y1={Y(o.y1)} x2={o.x2} y2={Y(o.y2)} stroke="#FFFFFF" strokeWidth={250} />;
  if (o.type === "window" || o.type === "ventilator") {
    const offs = [-75, 0, 75];
    return (
      <g>
        {erase}
        {offs.map((d) =>
          horiz ? (
            <line key={d} x1={o.x1} y1={Y(o.y1) + d} x2={o.x2} y2={Y(o.y2) + d} stroke="#3A78B5" strokeWidth={14} />
          ) : (
            <line key={d} x1={o.x1 + d} y1={Y(o.y1)} x2={o.x2 + d} y2={Y(o.y2)} stroke="#3A78B5" strokeWidth={14} />
          ),
        )}
      </g>
    );
  }
  if (o.type === "opening") return erase;
  const into = rooms.find((r) => r.id === o.rooms[0]);
  const w = Math.abs(o.x2 - o.x1) + Math.abs(o.y2 - o.y1);
  const col = o.type === "entrance" ? "#B0412E" : "#555";
  let leaf: [number, number, number, number];
  let arc: string;
  if (horiz) {
    const hx = Math.min(o.x1, o.x2), hy = o.y1;
    const s = into && into.y + into.h / 2 > hy ? 1 : -1;
    leaf = [hx, hy, hx, hy + s * w];
    arc = `M${hx} ${Y(hy + s * w)} A${w} ${w} 0 0 ${s > 0 ? 1 : 0} ${hx + w} ${Y(hy)}`;
  } else {
    const hx = o.x1, hy = Math.min(o.y1, o.y2);
    const s = into && into.x + into.w / 2 > hx ? 1 : -1;
    leaf = [hx, hy, hx + s * w, hy];
    arc = `M${hx + s * w} ${Y(hy)} A${w} ${w} 0 0 ${s > 0 ? 0 : 1} ${hx} ${Y(hy + w)}`;
  }
  return (
    <g>
      {erase}
      <line x1={leaf[0]} y1={Y(leaf[1])} x2={leaf[2]} y2={Y(leaf[3])} stroke={col} strokeWidth={22} />
      <path d={arc} fill="none" stroke={col} strokeWidth={10} strokeDasharray="40 30" />
    </g>
  );
}

function NorthArrow({ facing, x, y }: { facing: string; x: number; y: number }) {
  // local axes: +y into the plot (opposite of facing), +x to the right of a viewer on the road
  const F: Record<string, [number, number]> = { N: [0, 1], E: [1, 0], S: [0, -1], W: [-1, 0] };
  const [fx, fy] = F[facing] || [1, 0];
  const ydir: [number, number] = [-fx, -fy];
  const xdir: [number, number] = [ydir[1], -ydir[0]];
  const nx = xdir[1], ny = ydir[1]; // local components of world north
  const L = 450;
  return (
    <g>
      <line x1={x - nx * L} y1={y + ny * L} x2={x + nx * L} y2={y - ny * L} stroke="#1C1F1D" strokeWidth={40} markerEnd="url(#n-arrow)" />
      <defs>
        <marker id="n-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" fill="#1C1F1D" />
        </marker>
      </defs>
      <text x={x + nx * (L + 250)} y={y - ny * (L + 250) + 90} textAnchor="middle" fontSize={260} fontWeight={700}>
        N
      </text>
    </g>
  );
}
