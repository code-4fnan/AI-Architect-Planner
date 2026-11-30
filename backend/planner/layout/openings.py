"""Walls, doors and windows derived from room rectangles.

* Walls: every room edge is split into the parts shared with another room
  (interior, 115 mm) and the parts on the outside (exterior, 230 mm).
* Doors: a door tree per floor and unit, so every room is entered from a
  circulation space (attached baths from their bedroom, kitchen via dining).
* Windows: habitable rooms get a window on each exterior edge long enough;
  baths and toilets get a high ventilator.
"""
from __future__ import annotations

from collections import defaultdict

from planner.schemas import CIRCULATION_TYPES, FloorPlan, Opening, Requirements, RoomGeom, Wall

EXT_T, INT_T = 230, 115
MIN_DOOR_WALL = 900


def _edges(r: RoomGeom):
    """(orientation, fixed coord, start, end, side) for the four edges."""
    return [
        ("h", r.y, r.x, r.x2, "front"),
        ("h", r.y2, r.x, r.x2, "back"),
        ("v", r.x, r.y, r.y2, "left"),
        ("v", r.x2, r.y, r.y2, "right"),
    ]


def shared_segment(a: RoomGeom, b: RoomGeom):
    """Shared wall between two rooms as (x1, y1, x2, y2) or None."""
    if a.x2 == b.x or b.x2 == a.x:
        x = b.x if a.x2 == b.x else a.x
        lo, hi = max(a.y, b.y), min(a.y2, b.y2)
        if hi - lo > 0:
            return (x, lo, x, hi)
    if a.y2 == b.y or b.y2 == a.y:
        y = b.y if a.y2 == b.y else a.y
        lo, hi = max(a.x, b.x), min(a.x2, b.x2)
        if hi - lo > 0:
            return (lo, y, hi, y)
    return None


def _subtract(intervals: list[tuple[int, int]], lo: int, hi: int) -> list[tuple[int, int]]:
    out = []
    for a, b in intervals:
        if hi <= a or lo >= b:
            out.append((a, b))
            continue
        if lo > a:
            out.append((a, lo))
        if hi < b:
            out.append((hi, b))
    return out


def build_walls(fp: FloorPlan) -> list[Wall]:
    walls: list[Wall] = []
    seen_shared: set = set()
    for i, r in enumerate(fp.rooms):
        for orient, c, s, e, _ in _edges(r):
            free = [(s, e)]
            for j, q in enumerate(fp.rooms):
                if q is r:
                    continue
                for o2, c2, s2, e2, _ in _edges(q):
                    if o2 == orient and c2 == c:
                        lo, hi = max(s, s2), min(e, e2)
                        if hi > lo:
                            free = _subtract(free, lo, hi)
                            key = (orient, c, lo, hi)
                            if key not in seen_shared:
                                seen_shared.add(key)
                                if orient == "h":
                                    walls.append(Wall(floor=fp.level, x1=lo, y1=c, x2=hi, y2=c, thickness=INT_T, exterior=False))
                                else:
                                    walls.append(Wall(floor=fp.level, x1=c, y1=lo, x2=c, y2=hi, thickness=INT_T, exterior=False))
            for a, b in free:
                if b - a <= 0:
                    continue
                if orient == "h":
                    walls.append(Wall(floor=fp.level, x1=a, y1=c, x2=b, y2=c, thickness=EXT_T, exterior=True))
                else:
                    walls.append(Wall(floor=fp.level, x1=c, y1=a, x2=c, y2=b, thickness=EXT_T, exterior=True))
    return walls


def _door_on(seg, width: int, kind="door", floor=0, rooms=()):
    x1, y1, x2, y2 = seg
    length = abs(x2 - x1) + abs(y2 - y1)
    width = min(width, max(600, length - 200))
    off = 150 if length - width >= 300 else (length - width) // 2
    if y1 == y2:
        a = min(x1, x2) + off
        return Opening(type=kind, floor=floor, x1=a, y1=y1, x2=a + width, y2=y1, rooms=list(rooms))
    a = min(y1, y2) + off
    return Opening(type=kind, floor=floor, x1=x1, y1=a, x2=x1, y2=a + width, rooms=list(rooms))


def _seg_len(seg):
    return abs(seg[2] - seg[0]) + abs(seg[3] - seg[1])


def exterior_segments(r: RoomGeom, fp: FloorPlan):
    """Exterior parts of a room's edges: list of (x1,y1,x2,y2,side)."""
    out = []
    for orient, c, s, e, side in _edges(r):
        free = [(s, e)]
        for q in fp.rooms:
            if q is r:
                continue
            for o2, c2, s2, e2, _ in _edges(q):
                if o2 == orient and c2 == c:
                    free = _subtract(free, max(s, s2), min(e, e2)) if min(e, e2) > max(s, s2) else free
        for a, b in free:
            if orient == "h":
                out.append((a, c, b, c, side))
            else:
                out.append((c, a, c, b, side))
    return out


def build_openings(fp: FloorPlan, req: Requirements, env_front_y: int) -> list[Opening]:
    rooms = {r.id: r for r in fp.rooms}
    reqs = {r.id: r for r in req.rooms}
    ops: list[Opening] = []
    lvl = fp.level

    def unit_of(rid):
        return rooms[rid].unit if rid in rooms else "owner"

    # adjacency graph with usable shared walls (same unit only)
    nbrs = defaultdict(dict)
    ids = list(rooms)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if unit_of(a) != unit_of(b) and "stair" not in (rooms[a].type, rooms[b].type):
                continue
            seg = shared_segment(rooms[a], rooms[b])
            if seg and _seg_len(seg) >= MIN_DOOR_WALL:
                nbrs[a][b] = seg
                nbrs[b][a] = seg

    connected: set = set()
    doors: list[tuple[str, str]] = []

    def connect(a, b, width=900, kind="door"):
        seg = nbrs[a].get(b)
        if not seg:
            return False
        ops.append(_door_on(seg, width, kind, lvl, (a, b)))
        doors.append((a, b))
        connected.update((a, b))
        return True

    # Entrances (an external staircase gets its own door from the front)
    ext_stair = bool(req.params.get("external_stair"))
    for r in fp.rooms:
        if lvl != 0:
            break
        ground_has_living = any(q.type == "living" and q.unit == "owner" for q in fp.rooms)
        is_entry_room = (r.type == "living") or (r.type == "stair" and (req.rental_unit or not ground_has_living or ext_stair))
        if not is_entry_room:
            continue
        front = [s for s in exterior_segments(r, fp) if s[4] == "front" and _seg_len(s) >= 1100]
        if front:
            x1, y1, x2, y2, _ = max(front, key=_seg_len)
            ops.append(_door_on((x1, y1, x2, y2), 1050, "entrance", lvl, (r.id,)))
            connected.add(r.id)
        elif "parking" in rooms and "parking" in nbrs[r.id]:
            connect(r.id, "parking", 1050, "entrance")
    if lvl == 0 and "parking" in rooms:
        connected.add("parking")
        # parking is open to the road: a full-width opening on its front edge (gate)
        for x1, y1, x2, y2, side in exterior_segments(rooms["parking"], fp):
            if side == "front" and _seg_len((x1, y1, x2, y2)) >= 2400:
                ops.append(Opening(type="opening", floor=lvl, x1=x1, y1=y1, x2=x2, y2=y2, rooms=["parking"]))

    # Circulation backbone: living<->dining (wide opening), lobby<->stair, stair<->living
    for a, b in req.adjacency:
        if a in rooms and b in rooms:
            ta, tb = rooms[a].type, rooms[b].type
            if {ta, tb} <= CIRCULATION_TYPES:
                connect(a, b, 1500, "opening")
            elif "stair" in (ta, tb):
                connect(a, b, 1000, "opening")
    if lvl > 0 or not (req.rental_unit or ext_stair):
        for r in fp.rooms:
            if r.type == "stair":
                for n in nbrs[r.id]:
                    if rooms[n].type in ("lobby", "living") and (r.id, n) not in doors and (n, r.id) not in doors:
                        if not any(r.id in d for d in doors):
                            connect(r.id, n, 1000, "opening")
    if lvl > 0:
        connected.add(next((r.id for r in fp.rooms if r.type == "stair"), ""))

    # Every other circulation space joins the backbone
    for r in fp.rooms:
        if r.type in CIRCULATION_TYPES and not any(r.id in d for d in doors):
            for n in nbrs[r.id]:
                if rooms[n].type in CIRCULATION_TYPES | {"stair"}:
                    connect(r.id, n, 1200, "opening")
                    break

    # Rooms: attached baths via their bedroom, kitchen via dining, others via best circulation
    order = sorted(fp.rooms, key=lambda r: (r.id in reqs and bool(reqs[r.id].attached_to)))
    for r in order:
        if r.type in CIRCULATION_TYPES | {"stair", "parking"}:
            continue
        rq = reqs.get(r.id)
        if rq and rq.attached_to and rq.attached_to in nbrs[r.id]:
            connect(r.id, rq.attached_to, 750)
            continue
        cands = [n for n in nbrs[r.id] if rooms[n].type in CIRCULATION_TYPES]
        if r.type == "kitchen":
            cands = sorted(cands, key=lambda n: rooms[n].type != "dining")
        elif r.type in ("bath", "toilet", "pooja"):
            # toilets (and the pooja) open off the dining room or a lobby, the living room only as a last resort
            cands = sorted(cands, key=lambda n: (rooms[n].type == "living", -_seg_len(nbrs[r.id][n])))
        else:
            cands = sorted(cands, key=lambda n: -_seg_len(nbrs[r.id][n]))
        if cands:
            connect(r.id, cands[0], 750 if r.type in ("bath", "toilet", "pooja") else 900)
        elif r.type in ("utility",) and "kitchen" in nbrs[r.id]:
            connect(r.id, "kitchen", 750)
        else:
            # compact upper floors: a room may open straight off the stair landing
            stair = next((n for n in nbrs[r.id] if rooms[n].type == "stair"), None)
            if stair:
                connect(r.id, stair, 900)

    # Windows / ventilators
    for r in fp.rooms:
        if r.type in ("parking", "stair"):
            continue
        segs = sorted(exterior_segments(r, fp), key=lambda s: -_seg_len(s))
        if r.type in ("bath", "toilet", "utility"):
            if segs and _seg_len(segs[0]) >= 700:
                ops.append(_door_on(segs[0][:4], 600, "ventilator", lvl, (r.id,)))
            continue
        width = 1500 if r.type in ("living", "bedroom") else 1200 if r.type in ("dining", "study") else 1000
        placed = 0
        for s in segs:
            if _seg_len(s) < 1200:
                continue
            # avoid the entrance segment
            if any(o.type == "entrance" and r.id in o.rooms and _overlaps(o, s) for o in ops):
                continue
            ops.append(_centered(s[:4], min(width, _seg_len(s) - 300), "window", lvl, (r.id,)))
            placed += 1
            if placed >= 2:
                break
    return ops


def _overlaps(o: Opening, s) -> bool:
    if o.y1 == o.y2 == s[1] == s[3]:
        return max(min(o.x1, o.x2), min(s[0], s[2])) < min(max(o.x1, o.x2), max(s[0], s[2]))
    if o.x1 == o.x2 == s[0] == s[2]:
        return max(min(o.y1, o.y2), min(s[1], s[3])) < min(max(o.y1, o.y2), max(s[1], s[3]))
    return False


def _centered(seg, width, kind, floor, rooms):
    x1, y1, x2, y2 = seg
    if y1 == y2:
        c = (x1 + x2) // 2
        return Opening(type=kind, floor=floor, x1=c - width // 2, y1=y1, x2=c + width // 2, y2=y1, rooms=list(rooms))
    c = (y1 + y2) // 2
    return Opening(type=kind, floor=floor, x1=x1, y1=c - width // 2, x2=x1, y2=c + width // 2, rooms=list(rooms))


def finish_floors(floors: list[FloorPlan], req: Requirements, front_y: int) -> list[FloorPlan]:
    for fp in floors:
        fp.walls = build_walls(fp)
        fp.openings = build_openings(fp, req, front_y)
    return floors
