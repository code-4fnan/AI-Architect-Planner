"""System evaluation: the metrics from the architecture doc on a fixed test set.

    python eval/run_eval.py --cases 60 --plans 3 --edits 1

Writes eval/results.json and eval/REPORT.md. The test set is generated from a
fixed seed so runs are comparable. Each case:
  1. a labelled natural-language brief is parsed  -> parsing accuracy
  2. the labelled requirements are planned (n plans) -> compliance, coverage,
     efficiency, Vastu, generation time
  3. one random edit is applied to the top plan     -> edit success
"""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics as st
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("LLM_DISABLED", "0")

from planner.agent.edit import apply_ops, parse_edit, swap_pairs, touched_rooms  # noqa: E402
from planner.agent.llm import llm_available  # noqa: E402
from planner.agent.requirements import parse_brief  # noqa: E402
from planner.layout.graph import build_requirements  # noqa: E402
from planner.layout.solver import zone_of, zone_matches  # noqa: E402
from planner.pipeline import generate_plans, replan  # noqa: E402
from planner.schemas import Plot  # noqa: E402

FT = 304.8
PLOTS = [(30, 40), (30, 50), (40, 60), (30, 45), (35, 50), (40, 50), (25, 40), (30, 60), (50, 80), (20, 30)]
FACE = {"N": ["north facing", "north-facing", "facing north"], "E": ["east facing", "east-facing", "facing east"],
        "S": ["south facing", "south-facing", "facing south"], "W": ["west facing", "west-facing", "facing west"]}


def make_case(rng: random.Random) -> dict:
    w, d = rng.choice(PLOTS)
    floors = 1 if (w * d < 1200 and rng.random() < 0.3) else rng.choice([1, 2, 2, 3])
    bhk = rng.choice([1, 2, 2, 3, 3]) if floors == 1 else rng.choice([2, 3, 3, 4])
    if w * d <= 600:
        floors, bhk = max(floors, 2), min(bhk, 2)
    lab = {
        "width_mm": int(round(w * FT)), "depth_mm": int(round(d * FT)), "facing": rng.choice("NESW"),
        "bhk": bhk, "floors": floors, "budget_inr": rng.choice([None, 2_500_000, 3_500_000, 5_000_000, 8_000_000]),
        "pooja": rng.random() < 0.7, "parking": rng.random() < 0.75, "study": rng.random() < 0.15,
        "rental_unit": floors >= 2 and rng.random() < 0.15, "elderly": rng.random() < 0.2,
        "vastu": rng.choice(["preferred", "preferred", "none", "strict"]),
    }
    if lab["rental_unit"]:
        lab["bhk"] = min(lab["bhk"], 3)
    return lab


def brief_text(lab: dict, rng: random.Random) -> str:
    w, d = round(lab["width_mm"] / FT), round(lab["depth_mm"] / FT)
    parts = [rng.choice([f"{w}x{d}", f"{w} x {d} ft", f"{w} by {d}", f"{w}*{d} feet"]) + " " + rng.choice(["plot", "site", "plot in Bangalore"]),
             rng.choice(FACE[lab["facing"]])]
    fl = lab["floors"]
    parts.append(rng.choice({1: ["ground floor only", "single floor"], 2: ["G+1", "duplex", "2 floors"], 3: ["G+2", "3 floors"]}[fl]))
    parts.append(rng.choice([f"{lab['bhk']}BHK", f"{lab['bhk']} BHK", f"{lab['bhk']} bedrooms"]))
    if lab["pooja"]:
        parts.append(rng.choice(["with pooja room", "need a puja room", "prayer room"]))
    if lab["parking"]:
        parts.append(rng.choice(["car parking", "parking for one car", "garage"]))
    else:
        parts.append("no parking needed")
    if lab["study"]:
        parts.append(rng.choice(["a study", "home office for work from home"]))
    if lab["rental_unit"]:
        parts.append(rng.choice(["rent out ground floor as 1BHK", "separate rental unit"]))
    if lab["elderly"]:
        parts.append(rng.choice(["parents stay with us", "elderly parents"]))
    if lab["budget_inr"]:
        parts.append(rng.choice([f"budget {lab['budget_inr'] / 1e5:g} lakh", f"Rs {lab['budget_inr'] / 1e5:g} lakhs"]))
    parts.append({"none": "no vastu", "preferred": rng.choice(["vastu preferred", "follow vastu"]),
                  "strict": "strictly vastu compliant"}[lab["vastu"]])
    rng.shuffle(parts[2:])
    return ", ".join(parts)


CHECK_FIELDS = ["width_mm", "depth_mm", "facing", "bhk", "floors", "budget_inr", "pooja", "parking", "study",
                "rental_unit", "elderly", "vastu"]


def parse_score(lab: dict, got: dict) -> tuple[int, int, list[str]]:
    ok, wrong = 0, []
    for k in CHECK_FIELDS:
        exp, g = lab[k], got.get(k)
        if k in ("pooja", "study", "rental_unit", "elderly"):
            g = bool(g)
        if k == "parking":
            g = True if g is None else g
        if k == "vastu":
            g = g or "preferred"
        if exp == g:
            ok += 1
        else:
            wrong.append(f"{k}: expected {exp}, got {g}")
    return ok, len(CHECK_FIELDS), wrong


EDITS = ["make the master bedroom bigger", "make the kitchen bigger", "move the kitchen to the south-east",
         "move the pooja to the north east", "swap the kitchen and the toilet", "add a study", "remove the pooja room",
         "make the living room 15% larger"]


def edit_ok(instr: str, req, old, new) -> tuple[bool, str]:
    rooms_old = {r.id: r for r in old.all_rooms()}
    rooms_new = {r.id: r for r in new.all_rooms()}
    env = new.envelope
    if "bigger" in instr or "larger" in instr:
        rid = "master_bed" if "master" in instr else "kitchen" if "kitchen" in instr else "living"
        a0, a1 = rooms_old[rid].area_m2, rooms_new[rid].area_m2
        return a1 >= a0 * 1.08, f"{rid} {a0:.1f}->{a1:.1f} m2"
    if instr.startswith("move"):
        rid = "kitchen" if "kitchen" in instr else "pooja"
        z = "SE" if "south-east" in instr else "NE"
        r = rooms_new[rid]
        actual = zone_of(r.x + r.w / 2, r.y + r.h / 2, env.plot.width_mm, env.plot.depth_mm, env.plot.facing)
        return zone_matches(actual, z) or z in actual, f"{rid} now in {actual}"
    if instr.startswith("swap"):
        k0, t0, k1, t1 = rooms_old["kitchen"], rooms_old["toilet"], rooms_new["kitchen"], rooms_new["toilet"]
        if k0.floor != t0.floor:
            return True, "different floors (agent explains)"
        d = lambda a, b: abs((a.x + a.w / 2) - (b.x + b.w / 2)) + abs((a.y + a.h / 2) - (b.y + b.h / 2))  # noqa: E731
        return d(k1, t0) < d(k0, t0) and d(t1, k0) < d(t0, k0), "kitchen/toilet moved towards each other's place"
    if "add a study" in instr:
        return any(r.type == "study" for r in new.all_rooms()), "study present"
    if "remove the pooja" in instr:
        return "pooja" not in rooms_new, "pooja absent"
    return False, "unknown"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=60)
    ap.add_argument("--plans", type=int, default=3)
    ap.add_argument("--edits", type=int, default=1)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", default=str(ROOT / "eval"))
    a = ap.parse_args()
    rng = random.Random(a.seed)
    use_llm = llm_available()
    rows = []
    t_start = time.time()
    for i in range(a.cases):
        lab = make_case(rng)
        text = brief_text(lab, rng)
        parsed = parse_brief(text)["fields"]
        p_ok, p_n, p_wrong = parse_score(lab, parsed)
        plot = Plot(width_mm=lab["width_mm"], depth_mm=lab["depth_mm"], facing=lab["facing"])
        req = build_requirements(plot, bhk=lab["bhk"], floors=lab["floors"], pooja=lab["pooja"], parking=lab["parking"],
                                 study=lab["study"], rental_unit=lab["rental_unit"], elderly=lab["elderly"],
                                 vastu=lab["vastu"], budget_inr=lab["budget_inr"])
        t0 = time.time()
        out = generate_plans(req, n=a.plans, use_model=True)
        secs = time.time() - t0
        plans = out["plans"]
        row = {"case": i, "brief": text, "parse_ok": p_ok, "parse_n": p_n, "parse_wrong": p_wrong,
               "plot_ft": [round(lab["width_mm"] / FT), round(lab["depth_mm"] / FT)], "floors": req.floors, "bhk": req.bhk,
               "rental": lab["rental_unit"], "vastu_mode": lab["vastu"], "n_plans": len(plans), "seconds": round(secs, 1),
               "problems": out["problems"][:2]}
        if plans:
            row["compliant_frac"] = sum(p.checks["compliant"] for p in plans) / len(plans)
            row["coverage"] = st.mean(p.checks["requirement_coverage"] for p in plans)
            row["carpet_ratio"] = st.mean(p.scores["efficiency_detail"]["carpet_ratio"] for p in plans)
            row["vastu"] = st.mean(p.scores["vastu"] for p in plans)
            row["overall_top"] = plans[0].scores["overall"]
            row["cost_per_sqft"] = plans[0].cost["per_sqft_inr"]
            edits = []
            applicable = [e for e in EDITS if ("pooja" not in e or req.room("pooja"))
                          and ("toilet" not in e or req.room("toilet"))]
            for instr in rng.sample(applicable, a.edits):
                ops, _ = parse_edit(instr, req)
                if not ops:
                    edits.append({"instr": instr, "ok": False, "why": "not understood"})
                    continue
                new_req, _ = apply_ops(req, ops, plans[0])
                r2 = replan(new_req, plans[0], free=touched_rooms(ops), swaps=swap_pairs(ops))
                if not r2["plans"]:
                    edits.append({"instr": instr, "ok": False, "why": "; ".join(r2["problems"][:1])})
                    continue
                ok, why = edit_ok(instr, req, plans[0], r2["plans"][0])
                ok = ok and r2["plans"][0].checks["compliant"]
                moved = sum(1 for r in plans[0].all_rooms() for q in r2["plans"][0].all_rooms()
                            if r.id == q.id and abs(r.x - q.x) + abs(r.y - q.y) > 900)
                edits.append({"instr": instr, "ok": ok, "why": why, "rooms_moved": moved, "rooms": len(plans[0].all_rooms())})
            row["edits"] = edits
        rows.append(row)
        print(f"[{i + 1}/{a.cases}] {row['plot_ft']} {req.bhk}BHK G+{req.floors - 1} plans={len(plans)} "
              f"t={secs:.0f}s parse={p_ok}/{p_n} edits={[e['ok'] for e in row.get('edits', [])]}", flush=True)

    planned = [r for r in rows if r["n_plans"]]
    all_edits = [e for r in rows for e in r.get("edits", [])]
    summary = {
        "cases": len(rows), "plans_per_case": a.plans, "llm_used": use_llm,
        "plan_success_rate": len(planned) / len(rows),
        "compliance_rate": st.mean(r["compliant_frac"] for r in planned) if planned else 0,
        "requirement_coverage": st.mean(r["coverage"] for r in planned) if planned else 0,
        "parsing_accuracy": sum(r["parse_ok"] for r in rows) / sum(r["parse_n"] for r in rows),
        "carpet_ratio": st.mean(r["carpet_ratio"] for r in planned) if planned else 0,
        "vastu_avg_when_preferred": st.mean([r["vastu"] for r in planned if r["vastu_mode"] != "none"] or [0]),
        "generation_seconds_median": st.median(r["seconds"] for r in rows),
        "generation_seconds_p90": sorted(r["seconds"] for r in rows)[int(0.9 * (len(rows) - 1))],
        "edit_success_rate": (sum(e["ok"] for e in all_edits) / len(all_edits)) if all_edits else 0,
        "edit_rooms_moved_median": st.median([e.get("rooms_moved", 0) for e in all_edits if "rooms_moved" in e] or [0]),
        "cost_per_sqft_median": st.median(r["cost_per_sqft"] for r in planned) if planned else 0,
        "total_minutes": round((time.time() - t_start) / 60, 1),
    }
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    (out / "results.json").write_text(json.dumps({"summary": summary, "cases": rows}, indent=2))
    (out / "REPORT.md").write_text(report(summary, rows))
    print(json.dumps(summary, indent=2))


def report(s: dict, rows: list[dict]) -> str:
    unplanned = [r for r in rows if not r["n_plans"]]
    wrong = {}
    for r in rows:
        for w in r["parse_wrong"]:
            k = w.split(":")[0]
            wrong[k] = wrong.get(k, 0) + 1
    failed_edits = [(e["instr"], e["why"]) for r in rows for e in r.get("edits", []) if not e["ok"]]
    lines = [
        "# Evaluation report", "",
        f"{s['cases']} generated test briefs (fixed seed), {s['plans_per_case']} plans per brief, "
        f"local LLM {'on' if s['llm_used'] else 'off (rule-based parser only)'}. Run time {s['total_minutes']} min.", "",
        "| Metric | Result | Target (doc) |", "| --- | --- | --- |",
        f"| Plan success (at least one valid plan) | {s['plan_success_rate']:.0%} | — |",
        f"| Compliance rate (plans passing every hard check) | {s['compliance_rate']:.1%} | above 95% |",
        f"| Requirement coverage | {s['requirement_coverage']:.1%} | above 98% |",
        f"| Parsing accuracy (field by field) | {s['parsing_accuracy']:.1%} | above 90% |",
        f"| Space efficiency (carpet / built-up) | {s['carpet_ratio']:.2f} | above 0.75 |",
        f"| Vastu score (when Vastu wanted) | {s['vastu_avg_when_preferred']:.0f} | above 75 |",
        f"| Generation time, median / p90 | {s['generation_seconds_median']:.0f} s / {s['generation_seconds_p90']:.0f} s | under 30 s |",
        f"| Edit success | {s['edit_success_rate']:.0%} | above 85% |",
        f"| Rooms moved by an edit (median) | {s['edit_rooms_moved_median']} | as few as possible |",
        f"| Estimated cost per sq ft (median) | Rs {s['cost_per_sqft_median']:,.0f} | — |", "",
    ]
    if unplanned:
        lines += ["## Briefs with no valid plan", ""] + [f"- {r['plot_ft'][0]}x{r['plot_ft'][1]} ft, {r['bhk']}BHK, "
                                                        f"{r['floors']} floor(s): {'; '.join(r['problems']) or 'solver found no layout'}" for r in unplanned] + [""]
    if wrong:
        lines += ["## Parsing errors by field", ""] + [f"- {k}: {v}" for k, v in sorted(wrong.items(), key=lambda x: -x[1])] + [""]
    if failed_edits:
        lines += ["## Failed edits", ""] + [f"- \"{i}\": {w}" for i, w in failed_edits] + [""]
    return "\n".join(lines)


if __name__ == "__main__":
    main()
