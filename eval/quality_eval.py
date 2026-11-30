"""Layout quality benchmark: how often do generated plans have real design defects?

    python eval/quality_eval.py --plans 3 --out eval/quality_before.json

A fixed set of typical briefs (the plot sizes and programmes most people ask for)
is planned, every plan is run through planner.validate.quality.audit, and the
defects are counted. Run it before and after a change to the generator to see
whether layouts actually got better. Writes a JSON summary and prints a table.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("LLM_DISABLED", "1")

from planner.layout.graph import build_requirements  # noqa: E402
from planner.pipeline import generate_plans  # noqa: E402
from planner.schemas import Plot  # noqa: E402
from planner.validate.quality import audit  # noqa: E402

FT = 304.8
# (width ft, depth ft, facing, bhk, floors, extras)
CASES = [
    (30, 40, "E", 2, 1, {}),
    (30, 40, "E", 3, 2, {"study": True}),
    (30, 40, "N", 3, 2, {}),
    (30, 50, "W", 3, 2, {}),
    (40, 60, "N", 4, 2, {"study": True}),
    (30, 45, "S", 2, 2, {}),
    (25, 40, "E", 2, 2, {}),
    (35, 50, "E", 3, 1, {}),
    (40, 60, "E", 3, 3, {"rental_unit": True}),
    (20, 30, "N", 2, 2, {"parking": False}),
    (20, 40, "N", 2, 2, {}),
    (30, 40, "W", 3, 2, {"vastu": "strict"}),
]


def kind(defect: str) -> str:
    """Group a defect message into a category for the summary."""
    d = defect.lower()
    for key, pat in [("no key furniture fits", r"doesn't fit"), ("no window", r"no window"),
                     ("corridor-like proportions", r"corridor-like"), ("long and narrow", r"long and narrow"),
                     ("too narrow", r"wide$"), ("attached bath misplaced", r"not next to|doesn't open from"),
                     ("toilet opens into kitchen", r"into the kitchen"), ("toilet opens into living", r"into the living"),
                     ("pooja next to toilet", r"pooja.*shares a wall"), ("kitchen next to toilet", r"kitchen.*shares a wall"),
                     ("dining as a corridor", r"works as a corridor"), ("master not the biggest", r"master bedroom.*smaller")]:
        if re.search(pat, d):
            return key
    return "other"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plans", type=int, default=3)
    ap.add_argument("--out", default=str(ROOT / "eval" / "quality.json"))
    args = ap.parse_args()

    rows, cats = [], collections.Counter()
    t0 = time.time()
    for w, d, f, bhk, floors, extra in CASES:
        kw = {"vastu": "preferred", **extra}
        req = build_requirements(Plot(width_mm=round(w * FT), depth_mm=round(d * FT), facing=f), bhk=bhk, floors=floors, **kw)
        t = time.time()
        out = generate_plans(req, n=args.plans)
        secs = time.time() - t
        audits = [audit(p, req) for p in out["plans"]]
        for a in audits:
            for x in a["major"] + a["minor"]:
                cats[kind(x)] += 1
        row = {
            "case": f"{w}x{d} {f} {bhk}BHK G+{floors - 1} {extra or ''}".strip(),
            "plans": len(out["plans"]),
            "clean": sum(1 for a in audits if not a["major"]),
            "major": sum(len(a["major"]) for a in audits),
            "minor": sum(len(a["minor"]) for a in audits),
            "quality": round(sum(a["score"] for a in audits) / len(audits)) if audits else None,
            "best_quality": max((a["score"] for a in audits), default=None),
            "seconds": round(secs, 1),
            "examples": [x for a in audits for x in a["major"]][:4],
        }
        rows.append(row)
        print(f"{row['case']:<42} plans {row['plans']}  clean {row['clean']}  major {row['major']:>2}  minor {row['minor']:>2}  "
              f"quality {row['quality']}  best {row['best_quality']}  {row['seconds']}s", flush=True)

    plans = sum(r["plans"] for r in rows)
    summary = {
        "cases": len(rows),
        "plans": plans,
        "plans_without_major_defects": sum(r["clean"] for r in rows),
        "share_clean": round(sum(r["clean"] for r in rows) / plans, 3) if plans else 0,
        "major_per_plan": round(sum(r["major"] for r in rows) / plans, 2) if plans else 0,
        "minor_per_plan": round(sum(r["minor"] for r in rows) / plans, 2) if plans else 0,
        "mean_quality": round(sum((r["quality"] or 0) * r["plans"] for r in rows) / plans, 1) if plans else 0,
        "mean_best_quality": round(sum(r["best_quality"] or 0 for r in rows) / len(rows), 1),
        "defects_by_kind": dict(cats.most_common()),
        "seconds": round(time.time() - t0, 1),
    }
    print(json.dumps(summary, indent=2))
    Path(args.out).write_text(json.dumps({"summary": summary, "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
