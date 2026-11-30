"""Leftover space handling.

The solver places rooms; any buildable area they don't cover is a void.
* Thin slivers (<= 600 mm) are absorbed into the neighbouring room that shares
  their full edge, so there are no useless gaps between walls.
* Remaining voids are labelled: enclosed ones become light/ventilation shafts,
  ones on the edge become open space (ground) or terrace/balcony (upper floors).
"""
from __future__ import annotations

from planner.layout.solver import G
from planner.schemas import Envelope, FloorPlan

SLIVER_CELLS = 2


def _grid(fp: FloorPlan, env: Envelope):
    BW, BD = env.width // G, env.depth // G
    occ = [[False] * BW for _ in range(BD)]
    for r in fp.rooms:
        x0, y0 = (r.x - env.x0) // G, (r.y - env.y0) // G
        for yy in range(y0, min(BD, y0 + r.h // G)):
            for xx in range(x0, min(BW, x0 + r.w // G)):
                occ[yy][xx] = True
    return occ, BW, BD


def _rects(occ, BW, BD):
    """Greedy decomposition of free cells into rectangles (cell units)."""
    free = [[not occ[y][x] for x in range(BW)] for y in range(BD)]
    out = []
    for y in range(BD):
        for x in range(BW):
            if not free[y][x]:
                continue
            w = 0
            while x + w < BW and free[y][x + w]:
                w += 1
            h = 1
            while y + h < BD and all(free[y + h][x + k] for k in range(w)):
                h += 1
            for yy in range(y, y + h):
                for xx in range(x, x + w):
                    free[yy][xx] = False
            out.append([x, y, w, h])
    return out


BAD_WALLS = {frozenset({"pooja", "toilet"}), frozenset({"pooja", "bath"})}


def _creates_bad_wall(r, grown, fp: FloorPlan) -> bool:
    x, y, w, h = grown
    for q in fp.rooms:
        if q is r or frozenset({r.type, q.type}) not in BAD_WALLS:
            continue
        side_x = (x + w == q.x or q.x + q.w == x) and min(y + h, q.y + q.h) - max(y, q.y) > 0
        side_y = (y + h == q.y or q.y + q.h == y) and min(x + w, q.x + q.w) - max(x, q.x) > 0
        if side_x or side_y:
            return True
    return False


def absorb_slivers(fp: FloorPlan, env: Envelope, max_rounds: int = 6) -> None:
    for _ in range(max_rounds):
        occ, BW, BD = _grid(fp, env)
        changed = False
        for x, y, w, h in _rects(occ, BW, BD):
            if min(w, h) > SLIVER_CELLS:
                continue
            X, Y, Wm, Hm = env.x0 + x * G, env.y0 + y * G, w * G, h * G
            for r in fp.rooms:
                if r.type == "stair":
                    continue  # the stair must stay aligned across floors
                if r.x == X and r.w == Wm and r.y2 == Y:
                    grown = (r.x, r.y, r.w, r.h + Hm)
                elif r.x == X and r.w == Wm and r.y == Y + Hm:
                    grown = (r.x, r.y - Hm, r.w, r.h + Hm)
                elif r.y == Y and r.h == Hm and r.x2 == X:
                    grown = (r.x, r.y, r.w + Wm, r.h)
                elif r.y == Y and r.h == Hm and r.x == X + Wm:
                    grown = (r.x - Wm, r.y, r.w + Wm, r.h)
                else:
                    continue
                if _creates_bad_wall(r, grown, fp):
                    continue  # leave the gap (it works as a duct) rather than put the pooja against a toilet
                r.x, r.y, r.w, r.h = grown
                changed = True
                break
            if changed:
                break
        if not changed:
            return


def label_voids(fp: FloorPlan, env: Envelope, below: FloorPlan | None) -> None:
    occ, BW, BD = _grid(fp, env)
    voids = []
    for x, y, w, h in _rects(occ, BW, BD):
        X, Y, Wm, Hm = env.x0 + x * G, env.y0 + y * G, w * G, h * G
        area = Wm * Hm / 1e6
        on_edge = x == 0 or y == 0 or x + w == BW or y + h == BD
        if not on_edge:
            kind, label = "shaft", "Light shaft"
        elif fp.level == 0:
            kind, label = "open", "Open space"
        else:
            over_built = below is not None and any(
                X < q.x2 and q.x < X + Wm and Y < q.y2 and q.y < Y + Hm for q in below.rooms)
            kind, label = ("terrace", "Terrace") if over_built else ("open", "Open to sky")
        voids.append({"x": X, "y": Y, "w": Wm, "h": Hm, "kind": kind, "label": label if area >= 1.0 else "",
                      "area_m2": round(area, 2)})
    fp.voids = voids


def tidy_floors(floors: list[FloorPlan], env: Envelope) -> list[FloorPlan]:
    for fp in floors:
        absorb_slivers(fp, env)
    for i, fp in enumerate(floors):
        label_voids(fp, env, floors[i - 1] if i > 0 else None)
    return floors
