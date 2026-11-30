"""Does the GNN help the solver?  Proposal model vs solver-only baseline.

    python -m ml.eval --cases 60 --time 2.0

For held-out synthetic cases, solve each with a short time limit twice:
(a) no hints (solver-only baseline), (b) GNN proposals as hints.
Reports success rate, objective value and solve time, proposal IoU with the
final layout, and the design quality (planner.validate.quality) of the finished
plans. Writes ml/models/eval.json (or --out).

    python -m ml.eval --model ml/models/proposer_v1.pt --out ml/models/eval_v1_new.json
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import random
import statistics as st
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

# pick the model before the proposer module reads PROPOSER_MODEL
for _i, _a in enumerate(sys.argv):
    if _a == "--model" and _i + 1 < len(sys.argv):
        os.environ["PROPOSER_MODEL"] = str(Path(sys.argv[_i + 1]).resolve())

from ml.data.synth import FT, sample_case  # noqa: E402
from planner.layout.furniture import furnish_floors  # noqa: E402
from planner.layout.openings import finish_floors  # noqa: E402
from planner.layout.voids import tidy_floors  # noqa: E402
from planner.validate.quality import audit  # noqa: E402
from planner.bylaws.engine import check_requirements, compute_envelope  # noqa: E402
from planner.layout.graph import build_requirements  # noqa: E402
from planner.layout.proposer import model_available, propose  # noqa: E402
from planner.layout.solver import G, InfeasibleError, solve  # noqa: E402
from planner.schemas import Plan, Plot  # noqa: E402


def design_quality(req, env, floors) -> int:
    fl = furnish_floors(finish_floors(tidy_floors(copy.deepcopy(floors), env), req, env.y0))
    return audit(Plan(plan_id="eval", floors=fl, envelope=env), req)["score"]


def box_iou(a, b):
    ix = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    inter = ix * iy
    u = a[2] * a[3] + b[2] * b[3] - inter
    return inter / u if u else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=60)
    ap.add_argument("--time", type=float, default=2.0)
    ap.add_argument("--seed", type=int, default=99_000)  # disjoint from training seeds
    ap.add_argument("--model", default="", help="model file to evaluate (default: ml/models/proposer.pt)")
    ap.add_argument("--out", default=str(ROOT / "ml" / "models" / "eval.json"))
    a = ap.parse_args()
    if not model_available():
        sys.exit("No trained model: run python -m ml.train first")
    rng = random.Random(a.seed)
    res = {"base": [], "gnn": []}
    ious = []
    n = 0
    while n < a.cases:
        c = sample_case(rng)
        plot = Plot(width_mm=int(c["w_ft"] * FT), depth_mm=int(c["d_ft"] * FT), facing=c["facing"])
        req = build_requirements(plot, bhk=c["bhk"], floors=c["floors"], pooja=c["pooja"], parking=c["parking"],
                                 study=c["study"], rental_unit=c["rental"], elderly=c["elderly"], vastu=c["vastu"])
        env = compute_envelope(plot, req.floors)
        if check_requirements(req, env):
            continue
        n += 1
        hints = propose(req, env)
        for key, h in (("base", None), ("gnn", hints)):
            t0 = time.time()
            try:
                r = solve(req, env, hints=h, seed=1, time_limit=a.time, workers=1)
                res[key].append({"ok": True, "obj": float(r.objective), "t": time.time() - t0,
                                 "q": design_quality(req, env, r.floors)})
                if key == "gnn":
                    for f in r.floors:
                        for room in f.rooms:
                            if room.id in hints:
                                g = ((room.x - env.x0) / G, (room.y - env.y0) / G, room.w / G, room.h / G)
                                ious.append(float(box_iou(hints[room.id], g)))
            except InfeasibleError:
                res[key].append({"ok": False, "obj": None, "t": time.time() - t0, "q": None})
        print(f"{n}/{a.cases}", flush=True)
    both = [(b["obj"], g["obj"]) for b, g in zip(res["base"], res["gnn"]) if b["ok"] and g["ok"]]
    out = {
        "cases": a.cases, "time_limit_s": a.time,
        "success_base": sum(x["ok"] for x in res["base"]) / a.cases,
        "success_gnn": sum(x["ok"] for x in res["gnn"]) / a.cases,
        "objective_base_mean": st.mean(b for b, _ in both) if both else None,
        "objective_gnn_mean": st.mean(g for _, g in both) if both else None,
        "gnn_better_or_equal_frac": (sum(g >= b for b, g in both) / len(both)) if both else None,
        "time_base_median": st.median(x["t"] for x in res["base"]),
        "time_gnn_median": st.median(x["t"] for x in res["gnn"]),
        "proposal_iou_vs_final": st.mean(ious) if ious else None,
        "design_quality_base_mean": st.mean(x["q"] for x in res["base"] if x["ok"]) if any(x["ok"] for x in res["base"]) else None,
        "design_quality_gnn_mean": st.mean(x["q"] for x in res["gnn"] if x["ok"]) if any(x["ok"] for x in res["gnn"]) else None,
        "model": "ml/models/" + Path(os.environ.get("PROPOSER_MODEL", "proposer.pt")).name,
    }
    Path(a.out).write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
