"""Quantity take-off (bill of quantities) and cost estimate from a plan."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from planner.schemas import WET_TYPES, Plan, Requirements

RATES_PATH = Path(__file__).parent / "rates.yaml"
FLOOR_H = 3.0  # m, floor to floor
SLAB_T = 0.125  # m
LINTEL = 2.1  # m, door height
WIN_H = 1.2  # m


@lru_cache(maxsize=1)
def default_rates() -> dict:
    return yaml.safe_load(RATES_PATH.read_text())


def quantities(plan: Plan) -> dict:
    q = {k: 0.0 for k in ("brickwork", "rcc", "plaster", "flooring", "painting", "doors", "main_door",
                          "windows", "waterproofing", "electrical", "plumbing", "kitchen_platform",
                          "staircase", "excavation")}
    footprint = 0.0
    for fp in plan.floors:
        wall_vol = sum(w.length / 1000 * FLOOR_H * w.thickness / 1000 for w in fp.walls)
        openings_vol = 0.0
        win_area = 0.0
        for o in fp.openings:
            w = o.width / 1000
            if o.type in ("door", "entrance", "opening"):
                openings_vol += w * LINTEL * (0.23 if o.type == "entrance" else 0.115)
            elif o.type in ("window", "ventilator"):
                h = WIN_H if o.type == "window" else 0.6
                openings_vol += w * h * 0.23
                win_area += w * h
            if o.type == "door":
                q["doors"] += 1
            if o.type == "entrance":
                q["main_door"] += 1
        q["brickwork"] += max(0.0, wall_vol - openings_vol)
        q["windows"] += win_area
        wall_face = sum(w.length / 1000 * FLOOR_H * (2 if not w.exterior else 2) for w in fp.walls)
        rooms = [r for r in fp.rooms if r.type != "stair" or fp.level == 0]
        floor_area = sum(r.area_m2 for r in rooms)
        q["plaster"] += wall_face + floor_area  # walls both faces + ceiling
        q["painting"] += wall_face + floor_area
        q["flooring"] += sum(r.area_m2 for r in fp.rooms if r.type not in ("parking", "stair"))
        q["electrical"] += floor_area
        q["plumbing"] += sum(1 for r in fp.rooms if r.type in WET_TYPES)
        q["kitchen_platform"] += sum(1 for r in fp.rooms if r.type == "kitchen")
        if fp.level > 0:
            q["staircase"] += 1
        # slab over this floor + beams/columns (~35% of slab volume)
        q["rcc"] += floor_area * SLAB_T * 1.35
        q["waterproofing"] += sum(r.area_m2 for r in fp.rooms if r.type in ("bath", "toilet"))
        if fp.level == 0:
            footprint = floor_area
    # foundations: isolated footings + plinth beam ~ 0.18 m3 per m2 footprint
    q["rcc"] += footprint * 0.18
    q["excavation"] += footprint * 0.9
    q["waterproofing"] += sum(r.area_m2 for r in plan.floors[-1].rooms)  # roof terrace
    q["steel"] = q["rcc"] * default_rates()["materials"]["steel_kg_per_m3_rcc"]
    return {k: round(v, 2) for k, v in q.items()}


def estimate_cost(plan: Plan, req: Requirements, rates: dict | None = None, finish: str | None = None) -> dict:
    rates = rates or default_rates()
    finish = finish or req.finish_level
    q = quantities(plan)
    items = []
    total = 0.0
    for key, qty in q.items():
        r = rates["items"].get(key)
        if not r or qty <= 0:
            continue
        amount = qty * r[finish]
        total += amount
        items.append({"item": key, "label": r["label"], "qty": qty, "unit": r["unit"],
                      "rate_inr": r[finish], "amount_inr": round(amount)})
    contingency = total * rates.get("contingency_pct", 8) / 100
    grand = total + contingency
    mat = rates["materials"]
    materials = {
        "bricks_nos": round(q["brickwork"] * mat["bricks_per_m3"]),
        "cement_bags": round(q["brickwork"] * mat["cement_bags_per_m3_brick"] + q["rcc"] * mat["cement_bags_per_m3_rcc"]
                             + q["plaster"] * mat["cement_bags_per_m2_plaster"]),
        "sand_m3": round(q["brickwork"] * mat["sand_m3_per_m3_brick"] + q["rcc"] * mat["sand_m3_per_m3_rcc"]
                         + q["plaster"] * mat["sand_m3_per_m2_plaster"], 1),
        "aggregate_m3": round(q["rcc"] * mat["aggregate_m3_per_m3_rcc"], 1),
        "steel_kg": round(q["steel"]),
    }
    builtup = sum(r.area_m2 for r in plan.all_rooms() if not (r.type == "stair" and r.floor > 0))
    out = {
        "finish_level": finish, "items": sorted(items, key=lambda i: -i["amount_inr"]),
        "subtotal_inr": round(total), "contingency_inr": round(contingency), "total_inr": round(grand),
        "per_sqft_inr": round(grand / (builtup * 10.764)) if builtup else 0, "builtup_m2": round(builtup, 1),
        "materials": materials, "rates_as_of": rates.get("as_of"),
        "disclaimer": "Approximate estimate from default rates; get local quotes before budgeting.",
    }
    out["budget"] = budget_fit(out, req, plan, rates)
    return out


def budget_fit(cost: dict, req: Requirements, plan: Plan, rates: dict) -> dict:
    if not req.budget_inr:
        return {"status": "no_budget"}
    total, budget = cost["total_inr"], req.budget_inr
    if total <= budget:
        return {"status": "within", "headroom_inr": budget - total,
                "message": f"Estimated cost is within budget by ₹{budget - total:,}."}
    over = total - budget
    suggestions = []
    order = ["premium", "standard", "basic"]
    cur = cost["finish_level"]
    for lvl in order[order.index(cur) + 1:]:
        alt = estimate_cost(plan, req.model_copy(update={"budget_inr": None}), rates, finish=lvl)["total_inr"]
        suggestions.append({"action": "finish_level", "value": lvl, "total_inr": alt,
                            "fits": alt <= budget, "message": f"Use {lvl} finishes: about ₹{alt:,}"})
    scale = budget / total
    suggestions.append({"action": "scale_area", "value": round(scale, 2),
                        "message": f"Reduce built-up area by about {round((1 - scale) * 100)}% (smaller rooms or one bedroom fewer)"})
    if req.floors > 1:
        suggestions.append({"action": "floors", "value": req.floors - 1,
                            "message": f"Build {req.floors - 1} floor(s) now and add the rest later"})
    return {"status": "over", "over_by_inr": over,
            "message": f"Estimated cost exceeds budget by ₹{over:,}.", "suggestions": suggestions}
