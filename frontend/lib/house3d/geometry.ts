import type { FloorPlan, Furniture, Opening, RoomGeom } from "@/lib/types";

/**
 * Pure geometry for the 3D house: wall pieces with door/window cut-outs, furniture orientation,
 * collision boxes for walking, and the guided-tour camera path.
 *
 * Plan coordinates are mm with y = 0 at the road. World coordinates are metres:
 * plan x -> X, height -> Y, plan y -> -Z (so the road faces the default camera).
 */

export const FLOOR_H = 3.0; // floor-to-floor
export const WALL_H = 2.85; // floor to ceiling
export const SLAB = 0.15;
export const EYE = 1.6;

export const wx = (mm: number) => mm / 1000;
export const wz = (mm: number) => -mm / 1000;

export interface WallPiece {
  // footprint in plan mm
  x0: number; y0: number; x1: number; y1: number;
  // heights in metres above the floor
  z0: number; z1: number;
  exterior: boolean;
}

export interface OpeningInfo {
  o: Opening;
  horiz: boolean;
  lo: number; // along-wall start (mm)
  hi: number;
  at: number; // wall line (mm)
  mid: [number, number]; // plan mm
  z0: number; // bottom of the hole (m)
  z1: number; // top of the hole (m)
}

export function openingHeights(type: string): [number, number] {
  if (type === "door" || type === "entrance") return [0, 2.1];
  if (type === "opening") return [0, 2.4];
  if (type === "window") return [0.9, 2.1];
  return [2.0, 2.5]; // ventilator
}

export function openingInfo(o: Opening): OpeningInfo {
  const horiz = o.y1 === o.y2;
  const lo = horiz ? Math.min(o.x1, o.x2) : Math.min(o.y1, o.y2);
  const hi = horiz ? Math.max(o.x1, o.x2) : Math.max(o.y1, o.y2);
  const [z0, z1] = openingHeights(o.type);
  return { o, horiz, lo, hi, at: horiz ? o.y1 : o.x1, mid: [(o.x1 + o.x2) / 2, (o.y1 + o.y2) / 2], z0, z1 };
}

/** Splits every wall into solid pieces around its openings (same rule as the backend GLB export). */
export function wallPieces(fp: FloorPlan, height = WALL_H): WallPiece[] {
  const out: WallPiece[] = [];
  const infos = fp.openings.map(openingInfo);
  for (const w of fp.walls) {
    const horiz = w.y1 === w.y2;
    const t = w.thickness;
    const lo = horiz ? Math.min(w.x1, w.x2) : Math.min(w.y1, w.y2);
    const hi = horiz ? Math.max(w.x1, w.x2) : Math.max(w.y1, w.y2);
    const at = horiz ? w.y1 : w.x1;
    const cuts: [number, number, number, number][] = [];
    for (const oi of infos) {
      if (oi.horiz !== horiz || oi.at !== at) continue;
      const a = Math.max(oi.lo, lo), b = Math.min(oi.hi, hi);
      if (b <= a) continue;
      cuts.push([a, b, oi.z0, Math.min(oi.z1, height)]);
    }
    const pts = Array.from(new Set([lo, hi, ...cuts.flatMap((c) => [c[0], c[1]])])).sort((p, q) => p - q);
    for (let i = 0; i < pts.length - 1; i++) {
      const a = pts[i], b = pts[i + 1];
      const mid = (a + b) / 2;
      const cut = cuts.find((c) => c[0] <= mid && mid <= c[1]);
      const spans: [number, number][] = cut ? [[0, cut[2]], [cut[3], height]] : [[0, height]];
      for (const [s0, s1] of spans) {
        if (s1 - s0 < 0.01) continue;
        if (horiz) out.push({ x0: a, x1: b, y0: at - t / 2, y1: at + t / 2, z0: s0, z1: s1, exterior: w.exterior });
        else out.push({ x0: at - t / 2, x1: at + t / 2, y0: a, y1: b, z0: s0, z1: s1, exterior: w.exterior });
      }
    }
  }
  return out;
}

/** 2D boxes (plan mm) that block walking: every wall piece that starts at the floor. */
export function collisionBoxes(fp: FloorPlan) {
  return wallPieces(fp).filter((p) => p.z0 < 0.05).map((p) => [p.x0, p.y0, p.x1, p.y1] as const);
}

// ------------------------------------------------------------------ furniture orientation

/** World-space facing of an item: the direction its front points (away from the wall it backs onto). */
export function furnitureFacing(it: Furniture, room: RoomGeom | undefined, items: Furniture[]): { fx: number; fz: number; len: number; dep: number } {
  const cx = it.x + it.w / 2, cy = it.y + it.h / 2;
  const asSide = (side: string) => {
    switch (side) {
      case "left": return { fx: 1, fz: 0, len: it.h, dep: it.w };
      case "right": return { fx: -1, fz: 0, len: it.h, dep: it.w };
      case "front": return { fx: 0, fz: -1, len: it.w, dep: it.h };
      default: return { fx: 0, fz: 1, len: it.w, dep: it.h }; // back
    }
  };
  if (it.type === "chair") {
    const table = items.find((t) => t.room === it.room && t.type === "dining_table");
    if (table) {
      const dx = table.x + table.w / 2 - cx, dy = table.y + table.h / 2 - cy;
      if (Math.abs(dx) > Math.abs(dy)) return { fx: Math.sign(dx), fz: 0, len: it.h, dep: it.w };
      return { fx: 0, fz: -Math.sign(dy), len: it.w, dep: it.h };
    }
  }
  if (it.type === "car" || it.type === "bike") {
    // nose towards the road (plan y = 0)
    return it.h >= it.w ? { fx: 0, fz: 1, len: it.w, dep: it.h } : { fx: 1, fz: 0, len: it.h, dep: it.w };
  }
  if (it.against) return asSide(it.against);
  if (!room) return asSide("back");
  const d = {
    left: it.x - room.x,
    right: room.x + room.w - (it.x + it.w),
    front: it.y - room.y,
    back: room.y + room.h - (it.y + it.h),
  };
  const side = (Object.keys(d) as (keyof typeof d)[]).reduce((a, b) => (d[a] <= d[b] ? a : b));
  return asSide(side);
}

// ------------------------------------------------------------------ guided tour

export type V3 = [number, number, number];

export interface TourStop {
  roomId: string;
  label: string;
  type: string;
  path: V3[]; // world points from the previous stop to this one (eye height)
  look: V3; // what the camera looks at when it arrives
  area_m2: number;
}

const STOP_ORDER = ["foyer", "living", "dining", "kitchen", "pooja", "study", "bedroom", "utility", "lobby", "bath", "toilet"];
const PASS_ONLY = new Set(["stair", "parking"]);

function roomCenter(r: RoomGeom): [number, number] {
  return [r.x + r.w / 2, r.y + r.h / 2];
}

/** Unit normal (plan) pointing from the opening into the room. */
function intoRoom(oi: OpeningInfo, r: RoomGeom): [number, number] {
  const [cx, cy] = roomCenter(r);
  return oi.horiz ? [0, cy > oi.at ? 1 : -1] : [cx > oi.at ? 1 : -1, 0];
}

function clampIn(r: RoomGeom, p: [number, number], margin = 350): [number, number] {
  const m = Math.min(margin, r.w / 2 - 50, r.h / 2 - 50);
  return [Math.min(Math.max(p[0], r.x + m), r.x + r.w - m), Math.min(Math.max(p[1], r.y + m), r.y + r.h - m)];
}

function inside(r: RoomGeom, oi: OpeningInfo, depth: number): [number, number] {
  const n = intoRoom(oi, r);
  return clampIn(r, [oi.mid[0] + n[0] * depth, oi.mid[1] + n[1] * depth]);
}

/**
 * Builds a walk through the rooms of one floor: starts outside the entrance (ground floor) or at the stair,
 * visits rooms in a natural order and routes the camera through the actual doorways.
 */
export function buildTour(fp: FloorPlan): TourStop[] {
  const rooms = new Map(fp.rooms.map((r) => [r.id, r]));
  const lvl = fp.level * FLOOR_H;
  const P = (p: [number, number], h = EYE): V3 => [wx(p[0]), lvl + h, wz(p[1])];

  // graph: room id (or "outside") -> [neighbour, opening]
  const adj = new Map<string, { to: string; oi: OpeningInfo }[]>();
  const link = (a: string, b: string, oi: OpeningInfo) => {
    if (!adj.has(a)) adj.set(a, []);
    adj.get(a)!.push({ to: b, oi });
  };
  for (const o of fp.openings) {
    if (!["door", "opening", "entrance"].includes(o.type)) continue;
    const oi = openingInfo(o);
    const rs = o.rooms.filter((id) => rooms.has(id));
    if (rs.length === 2) {
      link(rs[0], rs[1], oi);
      link(rs[1], rs[0], oi);
    } else if (rs.length === 1 && (o.type === "entrance" || o.type === "opening")) {
      link("outside", rs[0], oi);
      link(rs[0], "outside", oi);
    }
  }
  const prio = (id: string) => {
    const t = rooms.get(id)?.type || "";
    const k = STOP_ORDER.indexOf(t);
    return k < 0 ? 50 : k;
  };
  // entrance first when there is one
  const outsideLinks = (adj.get("outside") || []).sort((a, b) =>
    (a.oi.o.type === "entrance" ? 0 : 1) - (b.oi.o.type === "entrance" ? 0 : 1));
  if (outsideLinks.length) adj.set("outside", outsideLinks);
  const stair = fp.rooms.find((r) => r.type === "stair");
  const start = fp.level === 0 && adj.has("outside") ? "outside" : stair?.id || fp.rooms[0]?.id;
  if (!start) return [];

  // visiting order: depth-first, preferring the more "public" rooms first
  const order: string[] = [];
  const seen = new Set<string>([start]);
  const dfs = (id: string) => {
    const ns = (adj.get(id) || []).map((e) => e.to).filter((n) => !seen.has(n) && n !== "outside").sort((a, b) => prio(a) - prio(b));
    for (const n of ns) {
      if (seen.has(n)) continue;
      seen.add(n);
      if (!PASS_ONLY.has(rooms.get(n)!.type)) order.push(n);
      dfs(n);
    }
  };
  dfs(start);
  // rooms not reachable through doors (shouldn't happen) are skipped

  const shortest = (a: string, b: string) => {
    const prev = new Map<string, { from: string; oi: OpeningInfo }>();
    const q = [a];
    const vis = new Set([a]);
    while (q.length) {
      const c = q.shift()!;
      if (c === b) break;
      for (const e of adj.get(c) || []) {
        if (vis.has(e.to) || e.to === "outside") continue;
        vis.add(e.to);
        prev.set(e.to, { from: c, oi: e.oi });
        q.push(e.to);
      }
    }
    if (!vis.has(b)) return null;
    const hops: { from: string; to: string; oi: OpeningInfo }[] = [];
    let c = b;
    while (c !== a) {
      const p = prev.get(c)!;
      hops.unshift({ from: p.from, to: c, oi: p.oi });
      c = p.from;
    }
    return hops;
  };

  const stops: TourStop[] = [];
  let cur = start;
  // starting camera position
  let curPos: V3;
  if (start === "outside") {
    const e = outsideLinks[0];
    const r = rooms.get(e.to)!;
    const n = intoRoom(e.oi, r);
    curPos = P([e.oi.mid[0] - n[0] * 5200, e.oi.mid[1] - n[1] * 5200], 1.7);
  } else {
    curPos = P(roomCenter(rooms.get(start)!));
  }

  for (const target of order) {
    const hops = shortest(cur, target);
    if (!hops) continue;
    const pts: V3[] = [curPos];
    for (const h of hops) {
      const toR = rooms.get(h.to)!;
      if (h.from === "outside") {
        const n = intoRoom(h.oi, toR);
        pts.push(P([h.oi.mid[0] - n[0] * 1200, h.oi.mid[1] - n[1] * 1200]));
      } else {
        pts.push(P(inside(rooms.get(h.from)!, h.oi, 700)));
      }
      pts.push(P(h.oi.mid));
      pts.push(P(inside(toR, h.oi, h.to === target ? Math.min(700, (h.oi.horiz ? toR.h : toR.w) * 0.22) : 700)));
    }
    const r = rooms.get(target)!;
    // frame the room like a property photo: from just inside the door, towards the far corner
    const endPos = pts[pts.length - 1];
    const ex = endPos[0] * 1000, ey = -endPos[2] * 1000;
    const inset = 350;
    const corners: [number, number][] = [
      [r.x + inset, r.y + inset], [r.x + r.w - inset, r.y + inset], [r.x + inset, r.y + r.h - inset], [r.x + r.w - inset, r.y + r.h - inset],
    ];
    const far = corners.reduce((a, b) => (Math.hypot(b[0] - ex, b[1] - ey) > Math.hypot(a[0] - ex, a[1] - ey) ? b : a));
    // aim between the far corner and the room centre so both walls and the floor are in view
    const [cx, cy] = roomCenter(r);
    const aim: [number, number] = [far[0] * 0.6 + cx * 0.4, far[1] * 0.6 + cy * 0.4];
    const clean = pts.filter((p, i) => i === 0 || dist(p, pts[i - 1]) > 0.15);
    stops.push({ roomId: target, label: r.label, type: r.type, path: clean, look: P(aim, 1.0), area_m2: (r.w * r.h) / 1e6 });
    cur = target;
    curPos = clean[clean.length - 1];
  }
  return stops;
}

export function dist(a: V3, b: V3) {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}
