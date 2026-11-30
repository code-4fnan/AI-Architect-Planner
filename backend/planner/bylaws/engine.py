"""Bylaw engine: turns a plot into a buildable envelope using a city rule pack.

Rule packs are YAML files in ``packs/``; adding a city needs no code changes.
Every rule carries a ``ref`` so violations explain which clause they come from.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from planner.schemas import Envelope, Plot, Requirements, Setbacks

PACK_DIR = Path(__file__).parent / "packs"


@lru_cache(maxsize=16)
def load_pack(city: str) -> dict:
    path = PACK_DIR / f"{city.lower()}.yaml"
    if not path.exists():
        raise ValueError(f"No bylaw rule pack for city '{city}'. Available: {available_cities()}")
    return yaml.safe_load(path.read_text())


def available_cities() -> list[str]:
    return sorted(p.stem for p in PACK_DIR.glob("*.yaml"))


def _pick(table: list[dict], key: str, value: float) -> dict:
    for row in table:
        if value <= row[key]:
            return row
    return table[-1]


def compute_envelope(plot: Plot, floors_requested: int = 1) -> Envelope:
    pack = load_pack(plot.city)
    sources: list[str] = []

    d = _pick(pack["setbacks"]["by_depth"], "max_mm", plot.depth_mm)
    w = _pick(pack["setbacks"]["by_width"], "max_mm", plot.width_mm)
    sources += [d["ref"], w["ref"]]
    left, right = w["left"], w["right"]
    if plot.corner and pack["setbacks"].get("corner_plot_side_equals_front"):
        right = max(right, d["front"])
        sources.append("Corner plot: side abutting second road takes the front setback")
    sb = Setbacks(front=d["front"], rear=d["rear"], left=left, right=right)

    bw = plot.width_mm - sb.left - sb.right
    bd = plot.depth_mm - sb.front - sb.rear
    violations: list[str] = []
    if bw < 3000 or bd < 4500:
        violations.append("Plot is too small for a house after setbacks")

    cov = _pick(pack["coverage"], "max_plot_m2", plot.area_m2)
    far = _pick(pack["far"], "max_road_mm", plot.road_width_mm)
    mf = _pick(pack["max_floors"], "max_road_mm", plot.road_width_mm)
    sources += [cov["ref"], far["ref"], mf["ref"]]

    max_builtup = far["value"] * plot.area_m2
    max_floors = int(min(mf["value"], 3))
    floors = max(1, min(floors_requested, max_floors))
    # Per-floor footprint: limited by setbacks, ground coverage and FAR spread over the floors.
    max_footprint = min(bw * bd / 1e6, cov["value"] * plot.area_m2, max_builtup / floors)
    if floors_requested > max_floors:
        violations.append(
            f"{floors_requested} floors requested but only {max_floors} allowed here "
            f"({mf['ref']}; FAR {far['value']})"
        )

    # If the setback rectangle is bigger than coverage allows, shrink its depth.
    if bw * bd / 1e6 > max_footprint + 1e-6:
        bd = int(max_footprint * 1e6 / bw) // 100 * 100

    mins = {k: {"area": float(v["area"]), "width": float(v["width"])} for k, v in pack["room_minimums"].items()}
    return Envelope(
        plot=plot, setbacks=sb, x0=sb.left, y0=sb.front, width=bw, depth=bd,
        max_footprint_m2=round(max_footprint, 2), max_builtup_m2=round(max_builtup, 2),
        max_floors=max_floors, far=far["value"], coverage=cov["value"],
        room_minimums=mins, violations=violations, sources=sources,
    )


def check_requirements(req: Requirements, env: Envelope) -> list[str]:
    """Pre-solve checks: are the requested rooms even possible on this plot?"""
    problems = list(env.violations)
    for f in range(req.floors):
        need = sum(r.min_area_m2 for r in req.rooms if r.floor == f)
        if need > env.max_footprint_m2:
            problems.append(
                f"Floor {f}: rooms need at least {need:.1f} m2 but only "
                f"{env.max_footprint_m2:.1f} m2 can be built per floor"
            )
    for r in req.rooms:
        m = env.room_minimums.get(r.type)
        if r.type == "stair":
            continue  # stair size is set by the stair type (dog-leg or straight)
        if m and r.min_area_m2 + 1e-6 < m["area"]:
            problems.append(f"{r.label or r.id}: {r.min_area_m2} m2 is below the {m['area']} m2 minimum")
        if m and m["width"] > env.width:
            problems.append(f"{r.label or r.id}: needs {m['width']} mm width, buildable width is {env.width} mm")
    return problems
