"""Unit tests for bylaws, solver, openings, validator, cost and renderers."""
from planner.bylaws.engine import check_requirements, compute_envelope
from planner.cost.estimator import estimate_cost
from planner.layout.graph import build_requirements
from planner.layout.openings import shared_segment
from planner.layout.solver import local_axes, zone_of
from planner.render.exporters import floor_svg, plan_dxf, plan_glb, plan_pdf
from planner.schemas import Plot, RoomGeom
from planner.validate.checks import hard_checks

FT = 304.8


def test_setbacks_and_envelope(plot_30x40):
    env = compute_envelope(plot_30x40, 2)
    assert env.setbacks.front == 1500 and env.setbacks.rear == 1000
    assert env.width == plot_30x40.width_mm - env.setbacks.left - env.setbacks.right
    assert env.max_footprint_m2 <= 0.75 * plot_30x40.area_m2 + 1e-6
    assert env.max_floors == 3


def test_corner_plot_gets_second_front_setback():
    p = Plot(width_mm=int(40 * FT), depth_mm=int(60 * FT), facing="N", corner=True)
    env = compute_envelope(p)
    assert env.setbacks.right >= env.setbacks.front


def test_far_limits_footprint_for_many_floors():
    p = Plot(width_mm=int(40 * FT), depth_mm=int(60 * FT), facing="N", road_width_mm=8000)
    e1, e3 = compute_envelope(p, 1), compute_envelope(p, 3)
    assert e3.max_footprint_m2 * 3 <= e3.max_builtup_m2 + 0.01
    assert e3.max_footprint_m2 <= e1.max_footprint_m2


def test_too_small_plot_is_reported():
    p = Plot(width_mm=int(20 * FT), depth_mm=int(30 * FT), facing="S")
    req = build_requirements(p, bhk=3, floors=1)
    assert any("need at least" in x for x in check_requirements(req, compute_envelope(p, 1)))


def test_local_axes_and_zones():
    # East-facing: looking into the plot you face west, so +x (right) is north.
    xdir, ydir = local_axes("E")
    assert ydir == (-1, 0) and xdir == (0, 1)
    W, D = 9000, 12000
    assert "N" in zone_of(W - 500, D / 2, W, D, "E")  # right side is north
    assert "E" in zone_of(W / 2, 500, W, D, "E")  # road side is east


def test_requirements_program(g1_3bhk):
    ids = {r.id for r in g1_3bhk.rooms}
    assert {"living", "kitchen", "dining", "stair", "master_bed", "master_bath"} <= ids
    assert sum(1 for r in g1_3bhk.rooms if r.type == "bedroom") == 3
    assert any(r.floor == 1 for r in g1_3bhk.rooms)


def test_rental_unit_program(plot_30x40):
    req = build_requirements(plot_30x40, bhk=2, floors=2, rental_unit=True)
    rental = [r for r in req.rooms if r.unit == "rental"]
    assert len(rental) == 4 and all(r.floor == 0 for r in rental)
    assert all(r.floor >= 1 for r in req.rooms if r.unit == "owner" and r.type == "bedroom")


def test_generated_plans_are_compliant(g1_plans):
    assert len(g1_plans["plans"]) == 2
    for p in g1_plans["plans"]:
        assert p.checks["compliant"], p.checks["issues"]
        assert p.checks["requirement_coverage"] == 1.0
        assert 0 <= p.scores["overall"] <= 100
        # staircase identical on both floors
        stairs = {(r.x, r.y, r.w, r.h) for f in p.floors for r in f.rooms if r.type == "stair"}
        assert len(stairs) == 1


def test_every_room_has_a_door_or_entrance(g1_plans):
    p = g1_plans["plans"][0]
    for f in p.floors:
        reached = {rid for o in f.openings if o.type in ("door", "opening", "entrance") for rid in o.rooms}
        for r in f.rooms:
            if r.type != "parking":
                assert r.id in reached, f"{r.label} has no door"


def test_variants_differ(g1_plans):
    a, b = g1_plans["plans"][:2]
    pos = lambda p: {r.id: (r.x, r.y) for r in p.all_rooms()}  # noqa: E731
    assert pos(a) != pos(b)


def test_validator_catches_overlap(g1_plans, g1_3bhk):
    p = g1_plans["plans"][0].model_copy(deep=True)
    r0, r1 = p.floors[0].rooms[:2]
    r1.x, r1.y = r0.x, r0.y
    checks = hard_checks(p, g1_3bhk, p.envelope)
    assert not checks["compliant"]
    assert any("overlaps" in i for i in checks["issues"])


def test_shared_segment():
    a = RoomGeom(id="a", type="living", label="a", floor=0, x=0, y=0, w=3000, h=3000)
    b = RoomGeom(id="b", type="dining", label="b", floor=0, x=3000, y=1000, w=3000, h=3000)
    assert shared_segment(a, b) == (3000, 1000, 3000, 3000)


def test_cost_estimate_and_budget(g1_plans, g1_3bhk):
    p = g1_plans["plans"][0]
    c = estimate_cost(p, g1_3bhk)
    assert c["total_inr"] > 1_000_000
    assert 1200 < c["per_sqft_inr"] < 5000
    assert c["materials"]["cement_bags"] > 0
    basic = estimate_cost(p, g1_3bhk, finish="basic")["total_inr"]
    premium = estimate_cost(p, g1_3bhk, finish="premium")["total_inr"]
    assert basic < c["total_inr"] < premium
    tight = g1_3bhk.model_copy(update={"budget_inr": 1_000_000})
    b = estimate_cost(p, tight)["budget"]
    assert b["status"] == "over" and b["suggestions"]


def test_exports(g1_plans):
    p = g1_plans["plans"][0]
    svg = floor_svg(p, 0)
    assert svg.startswith("<svg") and "Living" in svg
    assert plan_pdf(p)[:4] == b"%PDF"
    assert b"SECTION" in plan_dxf(p)
    assert plan_glb(p)[:4] == b"glTF"


def test_furniture_inside_rooms_and_clear_of_doors(g1_plans):
    p = g1_plans["plans"][0]
    on_counter = {"sink", "hob"}  # drawn on top of the kitchen counter
    total = 0
    for f in p.floors:
        rooms = {r.id: r for r in f.rooms}
        items = f.furniture
        total += len(items)
        for it in items:
            r = rooms[it["room"]]
            assert r.x <= it["x"] and r.y <= it["y"] and it["x"] + it["w"] <= r.x2 and it["y"] + it["h"] <= r.y2, it
        solid = [i for i in items if i["type"] not in on_counter]
        for i, a in enumerate(solid):
            for b in solid[i + 1:]:
                if a["room"] != b["room"]:
                    continue
                ov = (min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]),
                      min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))
                assert not (ov[0] > 5 and ov[1] > 5), (a, b)
        # nothing within 600 mm in front of a door
        for o in f.openings:
            if o.type not in ("door", "entrance"):
                continue
            for it in items:
                if it["room"] not in o.rooms:
                    continue
                x0, x1 = sorted((o.x1, o.x2))
                y0, y1 = sorted((o.y1, o.y2))
                gx0, gx1 = (x0, x1) if y0 == y1 else (x0 - 600, x0 + 600)
                gy0, gy1 = (y0 - 600, y0 + 600) if y0 == y1 else (y0, y1)
                assert not (it["x"] < gx1 and gx0 < it["x"] + it["w"] and it["y"] < gy1 and gy0 < it["y"] + it["h"]), (o, it)
    assert total >= 15
    kinds = {i["type"] for f in p.floors for i in f.furniture}
    assert {"bed", "sofa", "counter", "wc"} <= kinds
