"""Synthetic training data: solver-generated valid layouts on Indian plot sizes.

Public floor-plan datasets (RPLAN, CubiCasa5K) are mostly non-Indian homes and
rarely match 30x40 / 30x50 / 40x60 ft plots with setbacks. This script samples
plot sizes, facings and room programs, solves each with the CP-SAT solver and
writes one JSON line per valid layout.

    python -m ml.data.synth --n 2000 --out ml/data/synthetic.jsonl --workers 4
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from planner.bylaws.engine import check_requirements, compute_envelope  # noqa: E402
from planner.layout.graph import build_requirements  # noqa: E402
from planner.layout.solver import G, InfeasibleError, solve  # noqa: E402
from planner.schemas import Plan, Plot  # noqa: E402

CLEAN_ONLY = False  # set by --clean: keep only layouts that pass the design-quality audit

FT = 304.8
COMMON = [(20, 30), (30, 40), (30, 50), (40, 60), (30, 45), (35, 50), (40, 50), (50, 80), (25, 40), (30, 60)]


def sample_case(rng: random.Random) -> dict:
    if rng.random() < 0.75:
        w, d = rng.choice(COMMON)
    else:
        w, d = rng.randint(20, 50), rng.randint(30, 80)
        if d < w:
            w, d = d, w
    floors = rng.choice([1, 1, 2, 2, 2, 3])
    bhk = rng.choice([1, 2, 2, 3, 3, 4])
    return {
        "w_ft": w, "d_ft": d, "facing": rng.choice("NESW"), "floors": floors, "bhk": bhk,
        "pooja": rng.random() < 0.7, "parking": rng.random() < 0.8, "study": rng.random() < 0.2,
        "rental": floors >= 2 and rng.random() < 0.2, "elderly": rng.random() < 0.2,
        "vastu": rng.choice(["preferred", "preferred", "none", "strict"]),
    }


def encode(req, env, floors) -> dict:
    rect = {}
    for fp in floors:
        for r in fp.rooms:
            rect[r.id] = [(r.x - env.x0) / env.width, (r.y - env.y0) / env.depth, r.w / env.width, r.h / env.depth]
    return {
        "plot": {"w": req.plot.width_mm, "d": req.plot.depth_mm, "facing": req.plot.facing},
        "env": {"x0": env.x0, "y0": env.y0, "w": env.width, "d": env.depth},
        "floors": req.floors,
        "rooms": [{"id": r.id, "type": r.type, "floor": r.floor, "unit": r.unit, "min_area": r.min_area_m2,
                   "zone": r.zone, "attached": bool(r.attached_to)} for r in req.rooms],
        "adjacency": [list(p) for p in req.adjacency],
        "target": rect,
    }


def run_one(seed: int) -> dict | None:
    rng = random.Random(seed)
    c = sample_case(rng)
    plot = Plot(width_mm=int(c["w_ft"] * FT), depth_mm=int(c["d_ft"] * FT), facing=c["facing"])
    try:
        req = build_requirements(plot, bhk=c["bhk"], floors=c["floors"], pooja=c["pooja"], parking=c["parking"],
                                 study=c["study"], rental_unit=c["rental"], elderly=c["elderly"], vastu=c["vastu"])
        env = compute_envelope(plot, req.floors)
        if check_requirements(req, env):
            return None
        res = solve(req, env, seed=seed, time_limit=4.0, workers=1)
        if CLEAN_ONLY:
            # finish the plan the way the app does, then audit it; only good houses become training targets
            from planner.layout.furniture import furnish_floors
            from planner.layout.openings import finish_floors
            from planner.layout.voids import tidy_floors
            from planner.validate.quality import audit
            import copy
            floors = furnish_floors(finish_floors(tidy_floors(copy.deepcopy(res.floors), env), req, env.y0))
            q = audit(Plan(plan_id="synth", floors=floors, envelope=env), req)
            if q["major"]:
                return None
    except (InfeasibleError, ValueError):
        return None
    except Exception:
        return None
    out = encode(req, env, res.floors)
    out["case"] = c
    out["seed"] = seed
    return out


def _init(clean: bool):
    global CLEAN_ONLY
    CLEAN_ONLY = clean


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=500, help="number of cases to try")
    ap.add_argument("--out", default=str(ROOT / "ml" / "data" / "synthetic.jsonl"))
    ap.add_argument("--workers", type=int, default=max(1, mp.cpu_count() - 0))
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--clean", action="store_true", help="keep only layouts with no major design defects")
    a = ap.parse_args()
    ok = 0
    with mp.Pool(a.workers, initializer=_init, initargs=(a.clean,)) as pool, open(a.out, "a") as f:
        for i, res in enumerate(pool.imap_unordered(run_one, range(a.start, a.start + a.n))):
            if res:
                f.write(json.dumps(res) + "\n")
                f.flush()
                ok += 1
            if (i + 1) % 25 == 0:
                print(f"{i + 1}/{a.n} tried, {ok} valid", flush=True)
    print(f"done: {ok} valid layouts -> {a.out}")


if __name__ == "__main__":
    main()
