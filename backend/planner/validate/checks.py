"""Validator and scorer.

Hard checks (pass/fail) decide whether a plan is compliant; soft scores
(0-100) rank compliant plans. Every failure is reported with a reason so the
pipeline can retry with an extra constraint and the UI can explain it.
"""
from __future__ import annotations

from collections import defaultdict, deque

from planner.layout.openings import exterior_segments
from planner.layout.solver import local_axes, zone_of, zone_matches
from planner.schemas import (
    CIRCULATION_TYPES, HABITABLE_TYPES, WET_TYPES, Envelope, FloorPlan, Plan, Requirements, RoomGeom,
)

DEFAULT_WEIGHTS = {"vastu": 0.25, "light": 0.25, "efficiency": 0.2, "privacy": 0.15, "stacking": 0.15}


def _door_graph(fp: FloorPlan):
    g = defaultdict(set)
    entries = set()
    for o in fp.openings:
        if o.type in ("door", "opening"):
            if len(o.rooms) == 2:
                a, b = o.rooms
                g[a].add(b)
                g[b].add(a)
        elif o.type == "entrance":
            for r in o.rooms:
                entries.add(r)
            if len(o.rooms) == 2:
                a, b = o.rooms
                g[a].add(b)
                g[b].add(a)
    if fp.level == 0:
        entries |= {r.id for r in fp.rooms if r.type == "parking"}
    else:
        entries |= {r.id for r in fp.rooms if r.type == "stair"}
    return g, entries


def _bfs(g, starts, blocked=frozenset()):
    dist = {s: 0 for s in starts}
    q = deque(starts)
    while q:
        u = q.popleft()
        if u in blocked and u not in starts:
            continue
        for v in g[u]:
            if v not in dist:
                dist[v] = dist[u] + 1
                q.append(v)
    return dist


def hard_checks(plan: Plan, req: Requirements, env: Envelope) -> dict:
    issues: list[str] = []
    bx0, by0, bx1, by1 = env.x0, env.y0, env.x0 + env.width, env.y0 + env.depth
    total_builtup = 0.0
    stair_rects = set()
    for fp in plan.floors:
        area = 0.0
        rooms = fp.rooms
        for r in rooms:
            if r.x < bx0 or r.y < by0 or r.x2 > bx1 or r.y2 > by1:
                issues.append(f"Floor {fp.level}: {r.label} extends outside the buildable area (setbacks)")
            mins = env.room_minimums.get(r.type)
            rq = req.room(r.id)
            if mins and rq and (rq.min_width_mm < mins["width"] or rq.min_area_m2 < mins["area"]):
                mins = {"area": rq.min_area_m2, "width": rq.min_width_mm}  # explicit program override (straight stair)
            if mins:
                if r.area_m2 + 1e-6 < mins["area"]:
                    issues.append(f"{r.label}: {r.area_m2:.1f} m2 is below the {mins['area']} m2 minimum")
                if min(r.w, r.h) + 1 < mins["width"]:
                    issues.append(f"{r.label}: least width {min(r.w, r.h)} mm is below {int(mins['width'])} mm")
            area += r.area_m2
            if r.type == "stair":
                stair_rects.add((r.x, r.y, r.w, r.h))
        for i, a in enumerate(rooms):
            for b in rooms[i + 1:]:
                if a.x < b.x2 and b.x < a.x2 and a.y < b.y2 and b.y < a.y2:
                    issues.append(f"Floor {fp.level}: {a.label} overlaps {b.label}")
        if area > env.max_footprint_m2 + 0.01:
            issues.append(f"Floor {fp.level}: built area {area:.1f} m2 exceeds {env.max_footprint_m2} m2")
        total_builtup += area

        # circulation
        g, entries = _door_graph(fp)
        dist = _bfs(g, list(entries))
        for r in rooms:
            if r.id not in dist:
                issues.append(f"Floor {fp.level}: {r.label} cannot be reached from the entrance")
        # no room reachable only through a bedroom (attached baths excepted)
        bedrooms = {r.id for r in rooms if r.type == "bedroom"}
        attached = {q.id for q in req.rooms if q.attached_to}
        dist_nb = _bfs(g, list(entries), blocked=frozenset(bedrooms))
        for r in rooms:
            if r.id in dist and r.id not in dist_nb and r.id not in bedrooms and r.id not in attached:
                issues.append(f"Floor {fp.level}: {r.label} is only reachable through a bedroom")

    if total_builtup > env.max_builtup_m2 + 0.01:
        issues.append(f"Total built-up {total_builtup:.1f} m2 exceeds FAR limit {env.max_builtup_m2} m2")
    if len(plan.floors) > env.max_floors:
        issues.append(f"{len(plan.floors)} floors exceed the allowed {env.max_floors}")
    if len(stair_rects) > 1:
        issues.append("Staircase is not in the same place on every floor")

    present = {r.id: r for r in plan.all_rooms()}
    covered = sum(1 for q in req.rooms if q.id in present and present[q.id].area_m2 + 1e-6 >= q.min_area_m2)
    coverage = covered / max(1, len(req.rooms))
    if coverage < 1:
        issues.append(f"Only {covered} of {len(req.rooms)} requested rooms meet their size")
    return {
        "compliant": not issues, "issues": issues, "requirement_coverage": round(coverage, 3),
        "total_builtup_m2": round(total_builtup, 2),
    }


VASTU_RULES = [
    # (room type or id, preferred zones, acceptable zones, avoid zones, points)
    ("kitchen", ["SE"], ["NW", "E", "S"], ["NE"], 15),
    ("master_bed", ["SW"], ["S", "W"], ["NE", "SE"], 15),
    ("pooja", ["NE"], ["N", "E"], ["S", "SW"], 12),
    ("living", ["NE", "N", "E"], ["NW", "C"], ["SW"], 10),
    ("toilet", ["NW", "W"], ["S", "SE"], ["NE", "C"], 8),
    ("bath", ["NW", "W", "S"], ["SE"], ["NE", "C"], 4),
    ("stair", ["SW", "S", "W"], ["NW", "SE"], ["NE", "C"], 10),
    ("parking", ["SE", "NW"], ["E", "N"], ["SW"], 4),
]


def vastu_score(plan: Plan, req: Requirements, env: Envelope) -> tuple[int, list[str]]:
    W, D, facing = env.plot.width_mm, env.plot.depth_mm, env.plot.facing
    got = total = 0.0
    notes = []
    for fp in plan.floors:
        for r in fp.rooms:
            if r.type == "stair" and fp.level > 0:
                continue
            z = zone_of(r.x + r.w / 2, r.y + r.h / 2, W, D, facing)
            for key, pref, ok, avoid, pts in VASTU_RULES:
                if key not in (r.id, r.type) or (key == "bath" and r.id == "master_bath" and False):
                    continue
                if key == "living" and r.unit == "rental":
                    continue
                total += pts
                if z in pref:
                    got += pts
                elif z in avoid:
                    notes.append(f"{r.label} in {z} (avoid per Vastu; ideal {'/'.join(pref)})")
                elif any(zone_matches(z, p) for p in pref):
                    got += pts * 0.75
                elif z in ok or any(zone_matches(z, p) for p in ok):
                    got += pts * 0.5
                    notes.append(f"{r.label} in {z} (acceptable; ideal {'/'.join(pref)})")
                else:
                    got += pts * 0.25
                break
    # main entrance direction: N or E facing preferred
    total += 12
    got += 12 if facing in ("N", "E") else 6
    return (round(100 * got / total) if total else 100), notes


def light_score(plan: Plan) -> tuple[int, list[str]]:
    hab = good = 0
    notes = []
    for fp in plan.floors:
        win = defaultdict(float)
        for o in fp.openings:
            if o.type == "window":
                for r in o.rooms:
                    win[r] += o.width * 1200 / 1e6  # 1.2 m tall windows
        for r in fp.rooms:
            if r.type not in HABITABLE_TYPES:
                continue
            hab += 1
            if win[r.id] >= 0.10 * r.area_m2:
                good += 1
            elif win[r.id] > 0:
                good += 0.5
                notes.append(f"{r.label}: window area below 10% of floor area")
            else:
                notes.append(f"{r.label}: no window (no exterior wall)")
    return (round(100 * good / hab) if hab else 100), notes


def efficiency(plan: Plan, env: Envelope) -> dict:
    carpet = sum(max(0, r.w - 115) * max(0, r.h - 115) / 1e6 for r in plan.all_rooms() if r.type != "parking")
    room_area = sum(r.area_m2 for r in plan.all_rooms() if r.type != "parking")
    ext = sum(w.length for fp in plan.floors for w in fp.walls if w.exterior) * 115 / 1e6
    builtup = room_area + ext
    usage = sum(r.area_m2 for r in plan.all_rooms()) / (env.max_footprint_m2 * len(plan.floors))
    return {"carpet_m2": round(carpet, 1), "builtup_m2": round(builtup, 1),
            "carpet_ratio": round(carpet / builtup, 3) if builtup else 0, "footprint_use": round(usage, 3)}


def privacy_score(plan: Plan) -> int:
    scores = []
    for fp in plan.floors:
        g, entries = _door_graph(fp)
        dist = _bfs(g, list(entries))
        for r in fp.rooms:
            if r.type == "bedroom" and r.id in dist:
                d = dist[r.id]
                scores.append(100 if d >= 3 else 75 if d == 2 else 40)
    return round(sum(scores) / len(scores)) if scores else 100


def stacking_score(plan: Plan) -> int:
    hits = total = 0
    for lower, upper in zip(plan.floors, plan.floors[1:]):
        for r in upper.rooms:
            if r.type not in WET_TYPES:
                continue
            total += 1
            if any(q.type in WET_TYPES and r.x < q.x2 and q.x < r.x2 and r.y < q.y2 and q.y < r.y2 for q in lower.rooms):
                hits += 1
    return round(100 * hits / total) if total else 100


def score_plan(plan: Plan, req: Requirements, env: Envelope) -> Plan:
    checks = hard_checks(plan, req, env)
    v, vnotes = vastu_score(plan, req, env)
    lt, lnotes = light_score(plan)
    eff = efficiency(plan, env)
    pv = privacy_score(plan)
    st = stacking_score(plan)
    eff_score = round(min(100, 100 * (0.5 * eff["carpet_ratio"] / 0.85 + 0.5 * min(1, eff["footprint_use"] / 0.85))))
    weights = dict(DEFAULT_WEIGHTS)
    if req.vastu == "none":
        weights["vastu"] = 0.0
    for k, w in (req.priorities or {}).items():
        if k in weights:
            weights[k] = float(w)
    parts = {"vastu": v, "light": lt, "efficiency": eff_score, "privacy": pv, "stacking": st}
    wsum = sum(weights.values()) or 1
    overall = sum(parts[k] * weights[k] for k in parts) / wsum
    # design quality (planner.validate.quality) counts as much as everything above together:
    # a legal plan with a toilet opening into the kitchen is not a good plan
    from planner.validate.quality import audit
    q = audit(plan, req)
    overall = 0.5 * overall + 0.5 * q["score"]
    if not checks["compliant"]:
        overall *= 0.5
    plan.checks = checks
    plan.scores = {**parts, "quality": q["score"], "overall": round(overall), "compliance": checks["compliant"],
                   "design_issues": q["major"], "design_notes": q["minor"],
                   "efficiency_detail": eff, "notes": [f"Fix: {d}" for d in q["major"]] + q["minor"] + vnotes + lnotes}
    return plan


def rank_plans(plans: list[Plan]) -> list[Plan]:
    return sorted(plans, key=lambda p: (not p.scores.get("compliance"), len(p.scores.get("design_issues") or []),
                                        -p.scores.get("overall", 0)))
