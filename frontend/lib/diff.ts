import type { Plan, RoomGeom } from "./types";
import { floorName, sqft } from "./units";

export type ChangeKind = "added" | "removed" | "moved" | "resized" | "floor";
export interface RoomChange {
  id: string;
  label: string;
  kinds: ChangeKind[];
  text: string;
  beforeFloor?: number;
  afterFloor?: number;
}

const MOVE_MM = 600; // centre shift that counts as "moved"
const AREA_M2 = 0.5; // area change that counts as "resized" (about 5 sq ft)

function byId(plan: Plan): Map<string, RoomGeom> {
  const m = new Map<string, RoomGeom>();
  for (const f of plan.floors) for (const r of f.rooms) if (r.type !== "stair") m.set(r.id, r);
  return m;
}

const area = (r: RoomGeom) => (r.w * r.h) / 1e6;

/** What changed between two versions of a plan, room by room. */
export function diffPlans(before: Plan, after: Plan): RoomChange[] {
  const a = byId(before), b = byId(after);
  const out: RoomChange[] = [];
  for (const [id, r] of b) {
    const o = a.get(id);
    if (!o) {
      out.push({ id, label: r.label, kinds: ["added"], text: `${r.label} added on the ${floorName(r.floor).toLowerCase()} (${sqft(area(r))} ft²)`, afterFloor: r.floor });
      continue;
    }
    const kinds: ChangeKind[] = [];
    const parts: string[] = [];
    if (o.floor !== r.floor) {
      kinds.push("floor");
      parts.push(`moved to the ${floorName(r.floor).toLowerCase()}`);
    } else if (Math.hypot(o.x + o.w / 2 - (r.x + r.w / 2), o.y + o.h / 2 - (r.y + r.h / 2)) >= MOVE_MM) {
      kinds.push("moved");
      parts.push("moved");
    }
    if (Math.abs(area(r) - area(o)) >= AREA_M2) {
      kinds.push("resized");
      parts.push(`${sqft(area(o))} → ${sqft(area(r))} ft²`);
    }
    if (kinds.length) out.push({ id, label: r.label, kinds, text: `${r.label}: ${parts.join(", ")}`, beforeFloor: o.floor, afterFloor: r.floor });
  }
  for (const [id, o] of a) {
    if (!b.has(id)) out.push({ id, label: o.label, kinds: ["removed"], text: `${o.label} removed`, beforeFloor: o.floor });
  }
  // the most noticeable changes first
  const rank = (c: RoomChange) => (c.kinds.includes("added") || c.kinds.includes("removed") ? 0 : c.kinds.includes("floor") ? 1 : c.kinds.includes("resized") ? 2 : 3);
  return out.sort((x, y) => rank(x) - rank(y));
}

export type Highlight = "added" | "changed" | "removed";

/** Room id -> highlight, for drawing one side of the comparison. */
export function highlights(changes: RoomChange[], side: "before" | "after"): Record<string, Highlight> {
  const h: Record<string, Highlight> = {};
  for (const c of changes) {
    if (c.kinds.includes("added")) {
      if (side === "after") h[c.id] = "added";
    } else if (c.kinds.includes("removed")) {
      if (side === "before") h[c.id] = "removed";
    } else {
      h[c.id] = "changed";
    }
  }
  return h;
}

export const HIGHLIGHT_COLOR: Record<Highlight, string> = { added: "#16A34A", changed: "#E8992F", removed: "#DC2626" };
