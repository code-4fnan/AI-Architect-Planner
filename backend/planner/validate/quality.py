"""Architectural quality audit.

The hard checks (checks.py) prove that a plan is legal: setbacks, FAR, no overlaps,
every room reachable. This module asks the next question an architect would ask:
is it a *good* house to live in? Each rule below is a common Indian residential
design practice. Defects are "major" (the room or plan doesn't really work) or
"minor" (it works, but a designer would fix it).

The audit feeds the score, decides which generated options are shown, and is
used by ``eval/quality_eval.py`` to measure the generator.
"""
from __future__ import annotations

from planner.schemas import FloorPlan, Plan, Requirements

# practical minimum clear widths (mm) and maximum proportions (long side / short side)
MIN_WIDTH = {"bedroom": 2700, "living": 3000, "kitchen": 2100, "dining": 2400, "bath": 1200, "toilet": 1000, "study": 2100}
MAX_RATIO_MAJOR = {"bedroom": 2.0, "living": 2.0, "kitchen": 2.2, "dining": 2.2, "study": 2.2, "pooja": 2.0}
MAX_RATIO_MINOR = {"bedroom": 1.6, "living": 1.7, "kitchen": 1.8, "dining": 1.8, "study": 1.8}
KEY_FURNITURE = {"bedroom": "bed", "living": "sofa", "kitchen": "counter", "dining": "dining_table"}
WET = {"bath", "toilet"}


def _touch(a, b, min_len: int = 300) -> bool:
    """True when rooms a and b share a wall of at least ``min_len`` mm."""
    if a.x + a.w == b.x or b.x + b.w == a.x:
        return min(a.y + a.h, b.y + b.h) - max(a.y, b.y) >= min_len
    if a.y + a.h == b.y or b.y + b.h == a.y:
        return min(a.x + a.w, b.x + b.w) - max(a.x, b.x) >= min_len
    return False


def _doors(fp: FloorPlan):
    return [o for o in fp.openings if o.type in ("door", "opening", "entrance")]


def audit_floor(fp: FloorPlan, req: Requirements) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    reqs = {r.id: r for r in req.rooms}
    rooms = {r.id: r for r in fp.rooms}
    furn: dict[str, set[str]] = {}
    for it in fp.furniture or []:
        furn.setdefault(it["room"], set()).add(it["type"])
    doors = _doors(fp)
    windows = [o for o in fp.openings if o.type == "window"]
    where = "" if fp.level == 0 else f" (floor {fp.level})"

    for r in fp.rooms:
        short, long_ = min(r.w, r.h), max(r.w, r.h)
        ratio = long_ / short if short else 99
        t = r.type
        # proportions
        if t in MAX_RATIO_MAJOR and ratio > MAX_RATIO_MAJOR[t]:
            out.append(("major", f"{r.label}{where} is a corridor-like {ratio:.1f}:1 room"))
        elif t in MAX_RATIO_MINOR and ratio > MAX_RATIO_MINOR[t]:
            out.append(("minor", f"{r.label}{where} is long and narrow ({ratio:.1f}:1)"))
        # practical width
        if t in MIN_WIDTH and short < MIN_WIDTH[t]:
            sev = "major" if short < MIN_WIDTH[t] - 300 else "minor"
            out.append((sev, f"{r.label}{where} is only {short / 304.8:.1f} ft wide"))
        # usable: key furniture fits
        key = KEY_FURNITURE.get(t)
        if t == "living" and "dining" in r.label.lower():
            key = "sofa"
        if key and key not in furn.get(r.id, set()):
            out.append(("major", f"{r.label}{where}: a {key.replace('_', ' ')} doesn't fit (doors or size get in the way)"))
        # daylight
        if t in ("bedroom", "living", "kitchen") and not any(r.id in o.rooms for o in windows):
            out.append(("major", f"{r.label}{where} has no window"))
        # attached bath belongs to its bedroom
        rq = reqs.get(r.id)
        if rq and rq.attached_to:
            owner = rooms.get(rq.attached_to)
            if owner is None or not _touch(r, owner):
                out.append(("major", f"{r.label}{where} is not next to {owner.label if owner else rq.attached_to}"))
            elif not any(set(o.rooms) == {r.id, owner.id} for o in doors):
                out.append(("major", f"{r.label}{where} doesn't open from {owner.label}"))
        # where toilets open
        if t in WET and not (rq and rq.attached_to):
            into = [rooms[x] for o in doors if r.id in o.rooms for x in o.rooms if x != r.id and x in rooms]
            for q in into:
                if q.type == "kitchen":
                    out.append(("major", f"{r.label}{where} opens into the kitchen"))
                elif q.type == "living":
                    out.append(("minor", f"{r.label}{where} opens straight into the living room"))
        # corridor-like dining
        if t == "dining":
            n = sum(1 for o in doors if r.id in o.rooms)
            if n >= 5:
                out.append(("minor", f"{r.label}{where} has {n} doors and works as a corridor"))

    # walls the pooja / kitchen should not share
    for a in fp.rooms:
        for b in fp.rooms:
            if a.id >= b.id or not _touch(a, b, 300):
                continue
            pair = {a.type, b.type}
            if "pooja" in pair and pair & WET:
                p = a if a.type == "pooja" else b
                w = b if p is a else a
                out.append(("major" if req.vastu != "none" else "minor", f"{p.label}{where} shares a wall with {w.label}"))
            if "kitchen" in pair and pair & WET:
                k = a if a.type == "kitchen" else b
                w = b if k is a else a
                out.append(("minor", f"{k.label}{where} shares a wall with {w.label}"))

    # master bedroom should be the biggest bedroom
    beds = [r for r in fp.rooms if r.type == "bedroom"]
    master = next((r for r in beds if r.id == "master_bed"), None)
    if master and any(b.w * b.h > master.w * master.h * 1.05 for b in beds if b is not master):
        out.append(("minor", f"Master bedroom{where} is smaller than another bedroom"))
    return out


def audit(plan: Plan, req: Requirements) -> dict:
    defects: list[tuple[str, str]] = []
    for fp in plan.floors:
        defects += audit_floor(fp, req)
    major = [d for s, d in defects if s == "major"]
    minor = [d for s, d in defects if s == "minor"]
    score = max(0, 100 - 22 * len(major) - 6 * len(minor))
    return {"score": score, "major": major, "minor": minor}
