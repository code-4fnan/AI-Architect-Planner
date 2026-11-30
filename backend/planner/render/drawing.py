"""Renderer-independent drawing of a floor plan.

``floor_primitives`` turns a floor into simple primitives (rect, line, arc,
text, polyline) in millimetres, plot coordinates (y = 0 at the road). The SVG,
PDF and DXF writers all draw from the same list, so they always agree.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from planner.layout.solver import local_axes
from planner.schemas import FloorPlan, Opening, Plan

ROOM_COLORS = {
    "living": "#F6E7C8", "dining": "#F3DDB3", "kitchen": "#F7D2C4", "bedroom": "#D6E6F5",
    "bath": "#CDEBE6", "toilet": "#CDEBE6", "pooja": "#F9E3A1", "parking": "#E2E2E2",
    "stair": "#DCD6EC", "lobby": "#EFEAE0", "study": "#DDEBD3", "utility": "#E4EEDC", "foyer": "#EFEAE0",
}
WALL = "#2B2B2B"


@dataclass
class Prim:
    kind: str  # rect | line | arc | text | poly
    data: dict = field(default_factory=dict)


def ft_in(mm: float) -> str:
    inches = round(mm / 25.4)
    return f"{inches // 12}'{inches % 12}\""


def _wall_gaps(fp: FloorPlan):
    return [o for o in fp.openings if o.type in ("door", "entrance", "opening", "window", "ventilator")]


def _split(a, b, gaps):
    """Split interval [a,b] removing gaps (list of (lo,hi))."""
    pieces = [(a, b)]
    for lo, hi in gaps:
        new = []
        for s, e in pieces:
            if hi <= s or lo >= e:
                new.append((s, e))
                continue
            if lo > s:
                new.append((s, lo))
            if hi < e:
                new.append((hi, e))
        pieces = new
    return [p for p in pieces if p[1] - p[0] > 1]


def floor_primitives(plan: Plan, level: int, *, title: str = "") -> list[Prim]:
    fp = plan.floors[level]
    env = plan.envelope
    W, D = env.plot.width_mm, env.plot.depth_mm
    P: list[Prim] = []
    # plot boundary and setback line
    P.append(Prim("rect", {"x": 0, "y": 0, "w": W, "h": D, "fill": "none", "stroke": "#888", "dash": True, "sw": 25}))
    P.append(Prim("rect", {"x": env.x0, "y": env.y0, "w": env.width, "h": env.depth, "fill": "none",
                           "stroke": "#B0B0B0", "dash": True, "sw": 12}))
    # rooms
    for r in fp.rooms:
        P.append(Prim("rect", {"x": r.x, "y": r.y, "w": r.w, "h": r.h, "fill": ROOM_COLORS.get(r.type, "#EEE"),
                               "stroke": "none", "sw": 0, "room": r.id}))
    # leftover space
    for v in fp.voids:
        fill = {"shaft": "#FFFFFF", "terrace": "#EEF3E6", "open": "#F7F7F2"}.get(v["kind"], "#FFF")
        P.append(Prim("rect", {"x": v["x"], "y": v["y"], "w": v["w"], "h": v["h"], "fill": fill,
                               "stroke": "#C8C8C8", "sw": 10, "dash": True, "void": v["kind"]}))
        if v["kind"] == "shaft":
            P.append(Prim("line", {"x1": v["x"], "y1": v["y"], "x2": v["x"] + v["w"], "y2": v["y"] + v["h"], "sw": 8, "stroke": "#BBBBBB"}))
            P.append(Prim("line", {"x1": v["x"], "y1": v["y"] + v["h"], "x2": v["x"] + v["w"], "y2": v["y"], "sw": 8, "stroke": "#BBBBBB"}))
        if v["label"]:
            size = _fit(v["label"], v["w"], 200)
            P.append(Prim("text", {"x": v["x"] + v["w"] / 2, "y": v["y"] + v["h"] / 2 - size / 3, "text": v["label"],
                                   "size": size, "fill": "#777"}))
    # walls with gaps for openings
    for w in fp.walls:
        horiz = w.y1 == w.y2
        gaps = []
        for o in _wall_gaps(fp):
            if horiz and o.y1 == o.y2 == w.y1:
                gaps.append((min(o.x1, o.x2), max(o.x1, o.x2)))
            elif not horiz and o.x1 == o.x2 == w.x1:
                gaps.append((min(o.y1, o.y2), max(o.y1, o.y2)))
        lo, hi = (min(w.x1, w.x2), max(w.x1, w.x2)) if horiz else (min(w.y1, w.y2), max(w.y1, w.y2))
        for a, b in _split(lo, hi, gaps):
            if horiz:
                P.append(Prim("line", {"x1": a, "y1": w.y1, "x2": b, "y2": w.y1, "sw": w.thickness, "stroke": WALL}))
            else:
                P.append(Prim("line", {"x1": w.x1, "y1": a, "x2": w.x1, "y2": b, "sw": w.thickness, "stroke": WALL}))
    # openings
    for o in fp.openings:
        P += _opening_prims(o, fp)
    # furniture (thin outlines so the plan stays readable)
    for it in fp.furniture:
        P += _furniture_prims(it)
    # stair treads
    for r in fp.rooms:
        if r.type == "stair":
            steps = 10
            horiz = r.w >= r.h
            for i in range(1, steps):
                if horiz:
                    x = r.x + r.w * i / steps
                    P.append(Prim("line", {"x1": x, "y1": r.y, "x2": x, "y2": r.y + r.h, "sw": 15, "stroke": "#7A6FA0"}))
                else:
                    y = r.y + r.h * i / steps
                    P.append(Prim("line", {"x1": r.x, "y1": y, "x2": r.x + r.w, "y2": y, "sw": 15, "stroke": "#7A6FA0"}))
    # labels
    for r in fp.rooms:
        size = _fit(r.label, r.w - 250, 260 if min(r.w, r.h) >= 2400 else 190, bold=True)
        cx, cy = label_spot(r, fp.furniture, max(len(r.label) * 0.62, 9 * 0.5) * size, size * 3.2)
        dims = f"{ft_in(r.w)} x {ft_in(r.h)}"
        P.append(Prim("text", {"x": cx, "y": cy + size * 0.6, "text": r.label, "size": size, "weight": "bold"}))
        P.append(Prim("text", {"x": cx, "y": cy - size * 0.7, "text": dims, "size": _fit(dims, r.w - 250, size * 0.8)}))
        if min(r.w, r.h) >= 2100:
            P.append(Prim("text", {"x": cx, "y": cy - size * 1.75, "text": f"{r.area_m2 * 10.764:.0f} sq ft",
                                   "size": size * 0.7, "fill": "#555"}))
    # overall dimensions
    P.append(Prim("text", {"x": W / 2, "y": -650, "text": f"ROAD ({env.plot.road_width_mm / 1000:.0f} m)  —  plot {ft_in(W)} wide",
                           "size": 280, "weight": "bold"}))
    P.append(Prim("text", {"x": W + 650, "y": D / 2, "text": f"{ft_in(D)} deep", "size": 260, "rotate": -90}))
    # north arrow (world north in local coordinates)
    xdir, ydir = local_axes(env.plot.facing)
    nx, ny = xdir[1], ydir[1]  # local components of world north (0,1)
    ax, ay = W + 900, D - 900
    L = 700
    P.append(Prim("line", {"x1": ax - nx * L / 2, "y1": ay - ny * L / 2, "x2": ax + nx * L / 2, "y2": ay + ny * L / 2,
                           "sw": 40, "stroke": "#000", "arrow": True}))
    P.append(Prim("text", {"x": ax + nx * (L / 2 + 250), "y": ay + ny * (L / 2 + 250) - 100, "text": "N", "size": 280, "weight": "bold"}))
    # scale bar 1 m
    P.append(Prim("line", {"x1": 0, "y1": -1300, "x2": 1000, "y2": -1300, "sw": 50, "stroke": "#000"}))
    P.append(Prim("text", {"x": 500, "y": -1650, "text": "1 m", "size": 200}))
    floor_name = {0: "Ground floor", 1: "First floor", 2: "Second floor"}.get(level, f"Floor {level}")
    P.append(Prim("text", {"x": W / 2, "y": D + 700, "text": title or floor_name, "size": 340, "weight": "bold"}))
    return P


FURN_FILL = {"bed": "#FFFFFF", "wardrobe": "#E9E4DA", "sofa": "#FFFFFF", "car": "#F4F4F4", "counter": "#F1ECE6",
             "shower": "#EAF4F7"}


def _furniture_prims(it: dict) -> list[Prim]:
    x, y, w, h, t = it["x"], it["y"], it["w"], it["h"], it["type"]
    out = [Prim("rect", {"x": x, "y": y, "w": w, "h": h, "fill": FURN_FILL.get(t, "#FFFFFF"), "stroke": "#8C8C8C",
                         "sw": 12, "furniture": t})]
    if t == "bed":  # pillow line near the headboard wall
        side = it.get("against", "back")
        if side == "back":
            out.append(Prim("line", {"x1": x, "y1": y + h - 450, "x2": x + w, "y2": y + h - 450, "sw": 10, "stroke": "#B5B5B5"}))
        elif side == "front":
            out.append(Prim("line", {"x1": x, "y1": y + 450, "x2": x + w, "y2": y + 450, "sw": 10, "stroke": "#B5B5B5"}))
        elif side == "left":
            out.append(Prim("line", {"x1": x + 450, "y1": y, "x2": x + 450, "y2": y + h, "sw": 10, "stroke": "#B5B5B5"}))
        else:
            out.append(Prim("line", {"x1": x + w - 450, "y1": y, "x2": x + w - 450, "y2": y + h, "sw": 10, "stroke": "#B5B5B5"}))
    elif t in ("wc", "basin", "sink", "hob"):
        r = min(w, h) * 0.32
        cx, cy = x + w / 2, y + h / 2
        out.append(Prim("arc", {"cx": cx, "cy": cy, "r": r, "a0": 0, "a1": 360, "sw": 10, "stroke": "#8C8C8C", "solid": True}))
    elif t == "shower":
        out.append(Prim("line", {"x1": x, "y1": y, "x2": x + w, "y2": y + h, "sw": 8, "stroke": "#B8CDD4"}))
    elif t == "car":
        out.append(Prim("rect", {"x": x + w * 0.15, "y": y + h * 0.25, "w": w * 0.7, "h": h * 0.45, "fill": "none",
                                 "stroke": "#A8A8A8", "sw": 10}))
    return out


def label_spot(r, furniture: list[dict], tw: float, th: float) -> tuple[float, float]:
    """Centre for a room's label block (tw x th mm) that avoids furniture where possible."""
    items = [f for f in furniture if f["room"] == r.id]
    cx0, cy0 = r.x + r.w / 2, r.y + r.h / 2
    best, best_hit = (cx0, cy0), None
    for fy in (0.5, 0.35, 0.65, 0.22, 0.78):
        for fx in (0.5, 0.33, 0.67, 0.25, 0.75):
            cx, cy = r.x + r.w * fx, r.y + r.h * fy
            x0, x1, y0, y1 = cx - tw / 2, cx + tw / 2, cy - th * 0.6, cy + th * 0.4
            if x0 < r.x + 100 or x1 > r.x2 - 100 or y0 < r.y + 100 or y1 > r.y2 - 100:
                continue
            hit = sum(max(0, min(x1, f["x"] + f["w"]) - max(x0, f["x"])) * max(0, min(y1, f["y"] + f["h"]) - max(y0, f["y"]))
                      for f in items)
            if best_hit is None or hit < best_hit - 1e3:
                best, best_hit = (cx, cy), hit
            if hit == 0:
                return best
    return best


def _fit(text: str, width: float, size: float, bold: bool = False) -> float:
    """Largest font size (<= size) at which text fits in width (mm)."""
    per_char = 0.62 if bold else 0.56
    return max(110.0, min(size, width / max(1, len(text) * per_char)))


def _opening_prims(o: Opening, fp: FloorPlan) -> list[Prim]:
    out = []
    horiz = o.y1 == o.y2
    if o.type in ("window", "ventilator"):
        thick = 230
        for k in (-1, 0, 1):
            off = k * thick / 3
            if horiz:
                out.append(Prim("line", {"x1": o.x1, "y1": o.y1 + off, "x2": o.x2, "y2": o.y1 + off, "sw": 12, "stroke": "#3A78B5"}))
            else:
                out.append(Prim("line", {"x1": o.x1 + off, "y1": o.y1, "x2": o.x1 + off, "y2": o.y2, "sw": 12, "stroke": "#3A78B5"}))
        return out
    if o.type == "opening":
        return out
    # door: leaf + swing arc into the first listed room
    rooms = {r.id: r for r in fp.rooms}
    into = rooms.get(o.rooms[0]) if o.rooms else None
    w = o.width
    if horiz:
        hx, hy = min(o.x1, o.x2), o.y1
        sign = 1 if (into and into.y + into.h / 2 > hy) else -1
        leaf = (hx, hy, hx, hy + sign * w)
        start, end = (0, 90) if sign > 0 else (270, 360)
    else:
        hx, hy = o.x1, min(o.y1, o.y2)
        sign = 1 if (into and into.x + into.w / 2 > hx) else -1
        leaf = (hx, hy, hx + sign * w, hy)
        start, end = (0, 90) if sign > 0 else (90, 180)
    col = "#B0412E" if o.type == "entrance" else "#555"
    out.append(Prim("line", {"x1": leaf[0], "y1": leaf[1], "x2": leaf[2], "y2": leaf[3], "sw": 20, "stroke": col}))
    out.append(Prim("arc", {"cx": hx, "cy": hy, "r": w, "a0": start, "a1": end, "sw": 10, "stroke": col}))
    return out


def arc_points(cx, cy, r, a0, a1, n=16):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
