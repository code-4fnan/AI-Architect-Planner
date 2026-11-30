"""Requirement and edit agents (rule-based path; the LLM path is optional)."""
from planner.agent.edit import apply_ops, parse_edit, swap_pairs, touched_rooms
from planner.agent.requirements import fields_to_requirements, parse_brief, rule_parse
from planner.agent.sketch import read_sketch
from planner.pipeline import replan

FT = 304.8


def test_brief_full():
    f = rule_parse("30x40 east facing plot, G+1 3BHK with pooja and car parking, budget 45 lakh, strict vastu, premium finish")
    assert (f.width_mm, f.depth_mm) == (int(round(30 * FT)), int(round(40 * FT)))
    assert f.facing == "E" and f.bhk == 3 and f.floors == 2 and f.budget_inr == 4_500_000
    assert f.pooja and f.parking and f.vastu == "strict" and f.finish_level == "premium"


def test_brief_variants():
    assert rule_parse("40 by 60 site, north-facing, duplex").floors == 2
    assert rule_parse("plot 9 x 12 m facing west").width_mm == 9000
    assert rule_parse("budget 1.2 crore").budget_inr == 12_000_000
    assert rule_parse("no vastu please").vastu == "none"
    assert rule_parse("we want to rent out the ground floor").rental_unit is True
    assert rule_parse("no parking needed").parking is False
    assert rule_parse("family of 5").bhk == 3


def test_brief_questions_for_missing():
    r = parse_brief("I want a nice house")
    fields = [q["field"] for q in r["questions"]]
    assert "plot" in fields and "facing" in fields


def test_fields_to_requirements():
    req = fields_to_requirements({"width_mm": 9144, "depth_mm": 12192, "facing": "N", "bhk": 2, "floors": 1})
    assert req.floors == 1 and req.plot.facing == "N"


def test_edit_parsing(g1_3bhk):
    ops, _ = parse_edit("make the master bedroom bigger", g1_3bhk)
    assert ops[0].op == "scale_area" and ops[0].room == "master_bed" and ops[0].factor > 1
    ops, _ = parse_edit("move the kitchen to the south-east", g1_3bhk)
    assert ops[0].op == "set_zone" and ops[0].zone == "SE"
    ops, _ = parse_edit("swap the kitchen and the toilet", g1_3bhk)
    assert ops[0].op == "swap" and {ops[0].room, ops[0].other} == {"kitchen", "toilet"}
    ops, _ = parse_edit("shrink living by 10% and add a study", g1_3bhk)
    assert [o.op for o in ops] == ["scale_area", "add_room"]
    ops, _ = parse_edit("make it 4 bhk", g1_3bhk)
    assert ops[0].field == "bhk" and ops[0].value == 4


def test_edit_apply_and_replan_keeps_plan(g1_plans, g1_3bhk):
    plan = g1_plans["plans"][0]
    ops, _ = parse_edit("swap the kitchen and the toilet", g1_3bhk)
    new_req, log = apply_ops(g1_3bhk, ops, plan)
    out = replan(new_req, plan, free=touched_rooms(ops), swaps=swap_pairs(ops))
    assert out["plans"], out["problems"]
    new = out["plans"][0]
    assert new.checks["compliant"]
    before = {r.id: (r.x, r.y) for r in plan.all_rooms()}
    after = {r.id: (r.x, r.y) for r in new.all_rooms()}
    moved = [k for k in before if k in after and abs(before[k][0] - after[k][0]) + abs(before[k][1] - after[k][1]) > 900]
    assert len(moved) <= len(before) // 2, moved  # most of the plan stays put


def test_remove_room(g1_3bhk, g1_plans):
    ops, _ = parse_edit("remove the pooja room", g1_3bhk)
    new_req, _ = apply_ops(g1_3bhk, ops, g1_plans["plans"][0])
    assert "pooja" not in {r.id for r in new_req.rooms}


def test_sketch_pdf_text():
    from reportlab.pdfgen import canvas
    import io
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(100, 700, "Site plan: 30 x 40 ft, east facing, 30 ft road")
    c.save()
    res = read_sketch(buf.getvalue(), "site.pdf")
    assert res["width_mm"] == int(round(30 * FT)) and res["facing"] == "E"
