"""Constraint-based layout solver (Google OR-Tools CP-SAT).

Every floor is a set of axis-aligned rectangles on a 300 mm grid inside the
buildable envelope. The solver guarantees:

* rooms stay inside the envelope and never overlap (per floor)
* minimum area / width per room, bounded aspect ratio
* required adjacencies share a wall of at least 900 mm
* every room is reachable: it shares a wall with a circulation space of the
  same unit (attached baths with their bedroom instead)
* the staircase occupies the same rectangle on every floor
* habitable rooms touch an exterior wall (natural light), relaxed if impossible
* total built area per floor stays within the bylaw footprint

Soft goals (objective): Vastu zones, wet rooms stacked over wet rooms,
living room near the front, larger rooms, diversity between variants.
"""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field

from ortools.sat.python import cp_model

from planner.schemas import (
    CIRCULATION_TYPES, HABITABLE_TYPES, WET_TYPES, Envelope, FloorPlan, Requirements, RoomGeom,
)

G = 300  # grid size, mm
MIN_SHARED = 3  # cells = 900 mm

# room proportions (long side / short side x 10): hard limit, and the target that earns a reward
RATIO_HARD = {"stair": 45, "parking": 30, "lobby": 30, "foyer": 30, "bedroom": 18, "living": 18,
              "kitchen": 20, "dining": 20, "study": 20, "pooja": 18}
RATIO_GOOD = {"bedroom": 15, "living": 15, "kitchen": 16, "dining": 16, "study": 16}
PROPORTION_REWARD = 120
# walls that should not be shared (soft, weighted): pooja next to a toilet, kitchen next to a toilet
AVOID_TOUCH = {("pooja", "bath"): 400, ("pooja", "toilet"): 400, ("kitchen", "bath"): 120, ("kitchen", "toilet"): 120}

COMPASS = {"N": (0, 1), "E": (1, 0), "S": (0, -1), "W": (-1, 0)}


def local_axes(facing: str) -> tuple[tuple[int, int], tuple[int, int]]:
    """World unit vectors (east, north) of the plot's local +x and +y axes.

    Local +y points from the road into the plot (opposite of facing);
    local +x is to the right of a person standing on the road facing the plot.
    """
    fx, fy = COMPASS[facing]
    ydir = (-fx, -fy)
    xdir = (ydir[1], -ydir[0])  # rotate clockwise
    return xdir, ydir


def zone_of(cx_mm: float, cy_mm: float, plot_w: int, plot_d: int, facing: str) -> str:
    """Compass zone of a point given in plot coordinates."""
    xdir, ydir = local_axes(facing)
    lx, ly = cx_mm - plot_w / 2, cy_mm - plot_d / 2
    east = lx * xdir[0] + ly * ydir[0]
    north = lx * xdir[1] + ly * ydir[1]
    third_w, third_d = plot_w / 6, plot_d / 6
    tol = max(third_w, third_d)
    ns = "N" if north > tol * 0.5 else "S" if north < -tol * 0.5 else ""
    ew = "E" if east > tol * 0.5 else "W" if east < -tol * 0.5 else ""
    return (ns + ew) or "C"


def zone_matches(actual: str, wanted: str) -> bool:
    if wanted == "C":
        return actual == "C"
    return all(ch in actual for ch in wanted)


@dataclass
class SolveResult:
    floors: list[FloorPlan]
    status: str
    objective: float
    seconds: float
    relaxed: list[str] = field(default_factory=list)


class InfeasibleError(Exception):
    pass


class _Builder:
    def __init__(self, req: Requirements, env: Envelope, *, relax_light=False, relax_vastu_strict=False,
                 hints: dict | None = None, forbid: list[dict] | None = None, seed: int = 0,
                 anchor: dict | None = None, relax_design=False):
        self.relax_design = relax_design
        self.req, self.env = req, env
        self.m = cp_model.CpModel()
        self.BW, self.BD = env.width // G, env.depth // G
        self.ox, self.oy = env.x0 / G, env.y0 / G  # buildable offset (cells, may be fractional)
        self.PW, self.PD = env.plot.width_mm / G, env.plot.depth_mm / G
        self.relax_light, self.relax_vastu_strict = relax_light, relax_vastu_strict
        self.hints, self.forbid = hints or {}, forbid or []
        self.anchor = anchor or {}
        self.rnd = random.Random(seed)
        self.v: dict[str, dict] = {}
        self.adj_cache: dict[tuple[str, str], cp_model.IntVar] = {}
        self.obj_terms: list = []

    # ---------- variables ----------
    def _room_vars(self, r):
        m, BW, BD = self.m, self.BW, self.BD
        min_w = max(1, -(-r.min_width_mm // G))
        min_a = -(-int(r.min_area_m2 * 1e6) // (G * G))
        max_a = int((r.max_area_m2 or 999) * 1e6 // (G * G))
        max_a = max(max_a, min_a)
        x = m.NewIntVar(0, BW - min_w, f"x_{r.id}")
        y = m.NewIntVar(0, BD - min_w, f"y_{r.id}")
        w = m.NewIntVar(min_w, BW, f"w_{r.id}")
        h = m.NewIntVar(min_w, BD, f"h_{r.id}")
        x2 = m.NewIntVar(min_w, BW, f"x2_{r.id}")
        y2 = m.NewIntVar(min_w, BD, f"y2_{r.id}")
        m.Add(x2 == x + w)
        m.Add(y2 == y + h)
        a = m.NewIntVar(min_a, min(max_a, BW * BD), f"a_{r.id}")
        m.AddMultiplicationEquality(a, [w, h])
        ratio = RATIO_HARD.get(r.type, 22)
        m.Add(10 * w <= ratio * h)
        m.Add(10 * h <= ratio * w)
        d = {"x": x, "y": y, "w": w, "h": h, "a": a, "x2": x2, "y2": y2, "req": r}
        good = RATIO_GOOD.get(r.type)
        if good:  # reward rooms that stay close to square (1.5:1 or better for bedrooms and living)
            b = m.NewBoolVar(f"prop_{r.id}")
            m.Add(10 * w <= good * h).OnlyEnforceIf(b)
            m.Add(10 * h <= good * w).OnlyEnforceIf(b)
            self.obj_terms.append((PROPORTION_REWARD, b))
        if r.fixed_rect:
            fx, fy, fw, fh = r.fixed_rect
            m.Add(x == round((fx - self.env.x0) / G))
            m.Add(y == round((fy - self.env.y0) / G))
            m.Add(w == round(fw / G))
            m.Add(h == round(fh / G))
        hint = self.hints.get(r.id)
        if hint:
            hx, hy, hw, hh = hint
            m.AddHint(x, max(0, min(BW - min_w, int(hx))))
            m.AddHint(y, max(0, min(BD - min_w, int(hy))))
            m.AddHint(w, max(min_w, min(BW, int(hw))))
            m.AddHint(h, max(min_w, min(BD, int(hh))))
        return d

    def adj(self, i: str, j: str):
        key = tuple(sorted((i, j)))
        if key in self.adj_cache:
            return self.adj_cache[key]
        m, a, b = self.m, self.v[i], self.v[j]
        L = MIN_SHARED
        b_any = m.NewBoolVar(f"adj_{key[0]}_{key[1]}")
        subs = []
        for name, (p, q, axis) in {
            "ab_x": (a, b, "x"), "ba_x": (b, a, "x"), "ab_y": (a, b, "y"), "ba_y": (b, a, "y"),
        }.items():
            s = m.NewBoolVar(f"{name}_{key[0]}_{key[1]}")
            if axis == "x":  # p left of q, touching
                m.Add(p["x"] + p["w"] == q["x"]).OnlyEnforceIf(s)
                m.Add(p["y"] + L <= q["y"] + q["h"]).OnlyEnforceIf(s)
                m.Add(q["y"] + L <= p["y"] + p["h"]).OnlyEnforceIf(s)
            else:  # p below q (front of), touching
                m.Add(p["y"] + p["h"] == q["y"]).OnlyEnforceIf(s)
                m.Add(p["x"] + L <= q["x"] + q["w"]).OnlyEnforceIf(s)
                m.Add(q["x"] + L <= p["x"] + p["w"]).OnlyEnforceIf(s)
            m.AddImplication(s, b_any)
            subs.append(s)
        m.AddBoolOr(subs).OnlyEnforceIf(b_any)
        self.adj_cache[key] = b_any
        return b_any

    def _any_adj(self, rid: str, others: list[str]):
        b = self.m.NewBoolVar(f"anyadj_{rid}")
        opts = [self.adj(rid, o) for o in others]
        self.m.AddBoolOr(opts).OnlyEnforceIf(b)
        return b

    def touching(self, i: str, j: str):
        """Bool that must be true whenever rooms i and j share any length of wall.

        It can only be false if the rooms are provably apart: a gap of at least one
        cell on some side, or contact at a corner only.
        """
        key = ("touch",) + tuple(sorted((i, j)))
        if key in self.adj_cache:
            return self.adj_cache[key]
        m, a, b = self.m, self.v[i], self.v[j]
        t = m.NewBoolVar(f"touch_{key[1]}_{key[2]}")
        n = f"{key[1]}_{key[2]}"
        gx1, gx2, gy1, gy2 = (m.NewBoolVar(f"g{k}_{n}") for k in range(4))
        m.Add(a["x"] + a["w"] + 1 <= b["x"]).OnlyEnforceIf(gx1)
        m.Add(b["x"] + b["w"] + 1 <= a["x"]).OnlyEnforceIf(gx2)
        m.Add(a["y"] + a["h"] + 1 <= b["y"]).OnlyEnforceIf(gy1)
        m.Add(b["y"] + b["h"] + 1 <= a["y"]).OnlyEnforceIf(gy2)
        ex1, ex2, ey1, ey2, corner = (m.NewBoolVar(f"c{k}_{n}") for k in range(5))
        m.Add(a["x"] + a["w"] <= b["x"]).OnlyEnforceIf(ex1)
        m.Add(b["x"] + b["w"] <= a["x"]).OnlyEnforceIf(ex2)
        m.Add(a["y"] + a["h"] <= b["y"]).OnlyEnforceIf(ey1)
        m.Add(b["y"] + b["h"] <= a["y"]).OnlyEnforceIf(ey2)
        m.AddBoolOr([ex1, ex2]).OnlyEnforceIf(corner)
        m.AddBoolOr([ey1, ey2]).OnlyEnforceIf(corner)
        m.AddBoolOr([gx1, gx2, gy1, gy2, corner]).OnlyEnforceIf(t.Not())
        self.adj_cache[key] = t
        return t

    def touches_boundary(self, rid: str, sides=("left", "right", "front", "back")):
        m, d = self.m, self.v[rid]
        bools = []
        for s in sides:
            b = m.NewBoolVar(f"edge_{s}_{rid}")
            if s == "left":
                m.Add(d["x"] == 0).OnlyEnforceIf(b)
            elif s == "right":
                m.Add(d["x"] + d["w"] == self.BW).OnlyEnforceIf(b)
            elif s == "front":
                m.Add(d["y"] == 0).OnlyEnforceIf(b)
            else:
                m.Add(d["y"] + d["h"] == self.BD).OnlyEnforceIf(b)
            bools.append(b)
        any_b = self.m.NewBoolVar(f"ext_{rid}_{'_'.join(sides)}")
        for b in bools:
            m.AddImplication(b, any_b)
        m.AddBoolOr(bools).OnlyEnforceIf(any_b)
        return any_b

    def zone_bool(self, rid: str, zone: str):
        """Bool that is true when the room centre lies in the wanted compass zone."""
        m, d = self.m, self.v[rid]
        xdir, ydir = local_axes(self.req.plot.facing)
        # 2 * centre relative to plot centre, in cells (scaled by 2 to stay integer)
        lx2 = 2 * d["x"] + d["w"] + int(round(2 * self.ox - self.PW))
        ly2 = 2 * d["y"] + d["h"] + int(round(2 * self.oy - self.PD))
        east = xdir[0] * lx2 + ydir[0] * ly2
        north = xdir[1] * lx2 + ydir[1] * ly2
        # same threshold as zone_of() (validator/scorer): centre must be clearly off the middle
        thr = max(2, int(math.ceil(max(self.PW, self.PD) / 6)))
        conds = []
        for ch in zone:
            c = m.NewBoolVar(f"z_{ch}_{rid}")
            if ch == "E":
                m.Add(east >= thr).OnlyEnforceIf(c)
            elif ch == "W":
                m.Add(east <= -thr).OnlyEnforceIf(c)
            elif ch == "N":
                m.Add(north >= thr).OnlyEnforceIf(c)
            elif ch == "S":
                m.Add(north <= -thr).OnlyEnforceIf(c)
            conds.append(c)
        zb = m.NewBoolVar(f"zone_{rid}")
        for c in conds:
            m.AddImplication(zb, c)
        return zb

    # ---------- model ----------
    def build(self):
        req, m = self.req, self.m
        rooms = req.rooms
        stair = next((r for r in rooms if r.type == "stair"), None)
        for r in rooms:
            if r.type == "stair":
                continue
            self.v[r.id] = self._room_vars(r)
        if stair:
            self.v[stair.id] = self._room_vars(stair)

        cells_footprint = int(self.env.max_footprint_m2 * 1e6 // (G * G))
        for f in range(req.floors):
            ids = [r.id for r in rooms if r.floor == f and r.type != "stair"]
            if stair:
                ids.append(stair.id)
            xi = [m.NewIntervalVar(self.v[i]["x"], self.v[i]["w"], self.v[i]["x2"], f"ix_{i}_{f}") for i in ids]
            yi = [m.NewIntervalVar(self.v[i]["y"], self.v[i]["h"], self.v[i]["y2"], f"iy_{i}_{f}") for i in ids]
            m.AddNoOverlap2D(xi, yi)
            m.Add(sum(self.v[i]["a"] for i in ids) <= cells_footprint)

        def floor_ids(f, unit=None):
            out = [r.id for r in rooms if r.floor == f and (unit is None or r.unit == unit)]
            if stair and f > 0 and stair.id not in out:
                out.append(stair.id)
            return out

        # required adjacency
        for a, b in req.adjacency:
            if a in self.v and b in self.v:
                m.Add(self.adj(a, b) == 1)
        for a, b in req.avoid_adjacent:
            if a in self.v and b in self.v and self.v[a]["req"].floor == self.v[b]["req"].floor:
                m.Add(self.adj(a, b) == 0)

        # reachability: each room touches a circulation space of its unit on its floor
        for r in rooms:
            if r.type in CIRCULATION_TYPES or r.type in ("parking", "stair") or r.attached_to:
                continue
            circ = [i for i in floor_ids(r.floor, r.unit) if self.v[i]["req"].type in CIRCULATION_TYPES and i != r.id]
            if circ:
                m.AddBoolOr([self.adj(r.id, c) for c in circ])
            elif stair and r.floor > 0:
                m.Add(self.adj(r.id, stair.id) == 1)
        # circulation spaces connected to the main one of their floor/unit
        for f in range(req.floors):
            for unit in ("owner", "rental"):
                circ = [i for i in floor_ids(f, unit) if self.v[i]["req"].type in CIRCULATION_TYPES]
                if len(circ) > 1:
                    main = next((c for c in circ if self.v[c]["req"].type in ("living", "lobby")), circ[0])
                    for c in circ:
                        if c != main and (c, main) not in req.adjacency and (main, c) not in req.adjacency:
                            others = [o for o in circ if o != c]
                            m.AddBoolOr([self.adj(c, o) for o in others])

        # entrances on the ground floor
        ids_by_type = {r.type: r.id for r in rooms if r.floor == 0 and r.unit == "owner"}
        if "parking" in self.v:
            m.Add(self.v["parking"]["y"] == 0)
        ground_living = next((r.id for r in rooms if r.floor == 0 and r.type == "living" and r.unit == "owner"), None)
        if ground_living:
            opts = [self.touches_boundary(ground_living, ("front",))]
            if "parking" in self.v:
                opts.append(self.adj(ground_living, "parking"))
            m.AddBoolOr(opts)
        r_living = next((r.id for r in rooms if r.unit == "rental" and r.type == "living"), None)
        if r_living:
            opts = [self.touches_boundary(r_living, ("front",))]
            if "parking" in self.v:
                opts.append(self.adj(r_living, "parking"))
            m.AddBoolOr(opts)
        ext_stair = bool(req.params.get("external_stair"))
        if stair and (req.rental_unit or ground_living is None or ext_stair):
            opts = [self.touches_boundary(stair.id, ("front",))]
            if "parking" in self.v:
                opts.append(self.adj(stair.id, "parking"))
            m.AddBoolOr(opts)
        if stair and not req.rental_unit and not ext_stair and ground_living:
            m.Add(self.adj(stair.id, ground_living) == 1) if (stair.id, ground_living) not in req.adjacency else None

        # rental rooms never share a door-able wall with owner rooms is not required;
        # doors are only created within a unit (see openings.py).

        # natural light: habitable rooms on an exterior wall
        light_bools = []
        for r in rooms:
            if r.type in HABITABLE_TYPES:
                b = self.touches_boundary(r.id)
                if r.type in ("bedroom", "kitchen", "living") and not self.relax_light:
                    m.Add(b == 1)
                else:
                    light_bools.append(b)
        self.obj_terms += [(40, b) for b in light_bools]

        # good neighbours: pooja and kitchen keep away from toilet walls (soft, heavily weighted)
        for a in rooms:
            for b in rooms:
                if a.id >= b.id or a.floor != b.floor or a.type == "stair" or b.type == "stair":
                    continue
                wgt = AVOID_TOUCH.get((a.type, b.type)) or AVOID_TOUCH.get((b.type, a.type))
                if wgt and a.id in self.v and b.id in self.v:
                    t = self.touching(a.id, b.id)
                    if "pooja" in (a.type, b.type) and not self.relax_design:
                        m.Add(t == 0)  # never a shared wall between the pooja and a toilet
                    else:
                        self.obj_terms.append((-wgt, t))
        # a common toilet should open off the dining room or a lobby, not straight into the living room
        for r in rooms:
            if r.type in ("toilet", "bath") and not r.attached_to:
                quiet = [q.id for q in rooms if q.floor == r.floor and q.unit == r.unit and q.type in ("dining", "lobby", "foyer")]
                if quiet:
                    if self.relax_design:
                        self.obj_terms.append((150, self._any_adj(r.id, quiet)))
                    else:
                        m.AddBoolOr([self.adj(r.id, q) for q in quiet])
        # the master bedroom is the biggest bedroom
        master = self.v.get("master_bed")
        if master:
            for r in rooms:
                if r.type == "bedroom" and r.id != "master_bed" and r.unit == "owner":
                    big = m.NewBoolVar(f"master_ge_{r.id}")
                    m.Add(master["a"] >= self.v[r.id]["a"]).OnlyEnforceIf(big)
                    self.obj_terms.append((200, big))
        # Vastu
        if req.vastu != "none" or any(r.zone_hard for r in rooms):
            for r in rooms:
                if r.zone and (req.vastu != "none" or r.zone_hard):
                    zb = self.zone_bool(r.id, r.zone)
                    if (req.vastu == "strict" or r.zone_hard) and not self.relax_vastu_strict:
                        m.Add(zb == 1)
                    else:
                        self.obj_terms.append((100, zb))

        # wet rooms stacked over wet rooms below
        for r in rooms:
            if r.floor == 0 or r.type not in WET_TYPES:
                continue
            below = [q.id for q in rooms if q.floor == r.floor - 1 and q.type in WET_TYPES]
            if not below:
                continue
            ov = []
            a = self.v[r.id]
            for q in below:
                bq = self.v[q]
                o = m.NewBoolVar(f"stack_{r.id}_{q}")
                m.Add(a["x"] + 2 <= bq["x"] + bq["w"]).OnlyEnforceIf(o)
                m.Add(bq["x"] + 2 <= a["x"] + a["w"]).OnlyEnforceIf(o)
                m.Add(a["y"] + 2 <= bq["y"] + bq["h"]).OnlyEnforceIf(o)
                m.Add(bq["y"] + 2 <= a["y"] + a["h"]).OnlyEnforceIf(o)
                ov.append(o)
            s = m.NewBoolVar(f"stacked_{r.id}")
            m.AddBoolOr(ov).OnlyEnforceIf(s)
            self.obj_terms.append((30, s))

        # diversity against earlier variants: key rooms must move
        for prev in self.forbid:
            moved = []
            for rid in ("living", "kitchen", "master_bed", "stair", "parking", "dining"):
                if rid in self.v and rid in prev:
                    px, py = prev[rid]
                    d = self.v[rid]
                    for k, (var, val) in enumerate(((d["x"], px), (d["y"], py))):
                        b1 = m.NewBoolVar(f"mv1_{rid}_{k}_{len(moved)}")
                        b2 = m.NewBoolVar(f"mv2_{rid}_{k}_{len(moved)}")
                        m.Add(var >= val + 4).OnlyEnforceIf(b1)
                        m.Add(var <= val - 4).OnlyEnforceIf(b2)
                        moved += [b1, b2]
            if moved:
                m.AddBoolOr(moved)

        # objective
        area_terms = []
        for rid, d in self.v.items():
            weight = 3 if d["req"].type in ("living", "bedroom", "kitchen", "dining") else 1
            area_terms.append(weight * d["a"])
        living_front = []
        if ground_living:
            living_front.append(-2 * self.v[ground_living]["y"])
        noise = [] if self.anchor else [self.rnd.randint(-2, 2) * d["x"] + self.rnd.randint(-2, 2) * d["y"] for d in self.v.values()]
        # edits: stay close to the current layout (rooms not being edited)
        stay = []
        for rid, anc in self.anchor.items():
            if rid not in self.v:
                continue
            ax, ay, aw, ah = anc[:4]
            k = anc[4] if len(anc) > 4 else 1
            d = self.v[rid]
            for var, val, wgt in ((d["x"], ax, 25 * k), (d["y"], ay, 25 * k), (d["w"], aw, 8), (d["h"], ah, 8)):
                dev = m.NewIntVar(0, max(self.BW, self.BD), f"dev_{rid}_{var.Name()}")
                m.AddAbsEquality(dev, var - int(round(val)))
                stay.append(wgt * dev)
        m.Maximize(sum(area_terms) + sum(c * b for c, b in self.obj_terms) + sum(living_front) + sum(noise) - sum(stay))

    def extract(self, solver) -> list[FloorPlan]:
        floors: list[FloorPlan] = []
        req, env = self.req, self.env
        stair = next((r for r in req.rooms if r.type == "stair"), None)
        for f in range(req.floors):
            geoms = []
            for r in req.rooms:
                if r.floor != f and not (stair and r.id == stair.id):
                    continue
                d = self.v[r.id]
                x = env.x0 + solver.Value(d["x"]) * G
                y = env.y0 + solver.Value(d["y"]) * G
                w, h = solver.Value(d["w"]) * G, solver.Value(d["h"]) * G
                geoms.append(RoomGeom(
                    id=r.id, type=r.type, label=r.label or r.id, floor=f, unit=r.unit, x=x, y=y, w=w, h=h,
                    zone=zone_of(x + w / 2, y + h / 2, env.plot.width_mm, env.plot.depth_mm, req.plot.facing),
                ))
            floors.append(FloorPlan(level=f, rooms=geoms))
        return floors


def solve(req: Requirements, env: Envelope, *, hints: dict | None = None, forbid: list[dict] | None = None,
          seed: int = 0, time_limit: float = 8.0, workers: int = 2, anchor: dict | None = None) -> SolveResult:
    """Solve one layout. Tries strict settings first, then relaxes soft-able rules."""
    t0 = time.time()
    attempts = [
        ({}, []),
        ({"relax_design": True}, ["pooja away from toilets / toilet off the dining room"]),
        ({"relax_vastu_strict": True, "relax_design": True}, ["strict Vastu"]),
        ({"relax_vastu_strict": True, "relax_light": True, "relax_design": True}, ["strict Vastu", "exterior wall for every habitable room"]),
    ]
    if req.vastu != "strict":
        hard = any(r.zone_hard for r in req.rooms)
        attempts = [({}, []), ({"relax_design": True}, ["pooja away from toilets / toilet off the dining room"]),
                    ({"relax_light": True, "relax_design": True}, ["exterior wall for every habitable room"])]
        if hard:
            attempts.append(({"relax_vastu_strict": True, "relax_light": True, "relax_design": True},
                             ["requested room location", "exterior wall for every habitable room"]))
    last_status = "UNKNOWN"
    for kwargs, relaxed in attempts:
        b = _Builder(req, env, hints=hints, forbid=forbid, seed=seed, anchor=anchor, **kwargs)
        b.build()
        s = cp_model.CpSolver()
        s.parameters.max_time_in_seconds = time_limit
        s.parameters.num_workers = workers
        s.parameters.random_seed = seed
        st = s.Solve(b.m)
        last_status = s.StatusName(st)
        if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return SolveResult(floors=b.extract(s), status=last_status, objective=s.ObjectiveValue(),
                               seconds=round(time.time() - t0, 2), relaxed=relaxed)
    raise InfeasibleError(
        f"No valid layout found ({last_status}). Try fewer rooms, smaller sizes, more floors or a bigger plot."
    )


def key_positions(floors: list[FloorPlan], env: Envelope) -> dict:
    """Grid positions of key rooms, used to force diversity between variants."""
    out = {}
    for f in floors:
        for r in f.rooms:
            out[r.id] = ((r.x - env.x0) // G, (r.y - env.y0) // G)
    return out
