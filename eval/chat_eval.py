"""Chat-edit understanding benchmark.

    python eval/chat_eval.py

Each case is something a homeowner might type in the "Edit by chat" box, with the
edit it should turn into. Run without the local LLM so the rule parser alone is
measured. Prints the cases it gets wrong and the overall accuracy.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["LLM_DISABLED"] = "1"

from planner.agent.edit import rule_parse_edit  # noqa: E402
from planner.layout.graph import build_requirements  # noqa: E402
from planner.schemas import Plot  # noqa: E402

REQ = build_requirements(Plot(width_mm=9144, depth_mm=12192, facing="E"), bhk=3, floors=2, study=True)

# (what the user types, expected ops as "op:room:field/value" signatures; order doesn't matter)
CASES = [
    ("make the master bedroom bigger", {"scale_area:master_bed"}),
    ("increase the kitchen size", {"scale_area:kitchen"}),
    ("kitchen is too small", {"scale_area:kitchen"}),
    ("the living room feels cramped", {"scale_area:living"}),
    ("make bedroom 2 smaller", {"scale_area:bed_2"}),
    ("living room is too big", {"scale_area:living"}),
    ("make the livng room 20% bigger", {"scale_area:living"}),
    ("bigger kitchn please", {"scale_area:kitchen"}),
    ("move the kitchen to the south-east", {"set_zone:kitchen"}),
    ("put the pooja room in the north east corner", {"set_zone:pooja"}),
    ("master bedroom should be in the southwest", {"set_zone:master_bed"}),
    ("i want the kitchen in the south east", {"set_zone:kitchen"}),
    ("move the living room to the front", {"move:living"}),
    ("keep the study at the back", {"move:study"}),
    ("swap the dining and bedroom 2", {"swap:dining"}),
    ("exchange kitchen with dining", {"swap:kitchen"}),
    ("add a study", {"add_room:study"}),
    ("i need a utility area", {"add_room:utility"}),
    ("add one more bedroom", {"set:bhk"}),
    ("remove the pooja room", {"remove_room:pooja"}),
    ("i don't need a study", {"remove_room:study"}),
    ("no car parking", {"remove_room:parking"}),
    ("make it 4bhk", {"set:bhk"}),
    ("make it g+2", {"set:floors"}),
    ("add one more floor", {"set:floors"}),
    ("put the kitchen next to the dining room", {"adjacent:kitchen"}),
    ("the toilet should be away from the pooja", {"avoid:toilet"}),
    ("keep the kitchen away from the bedroom", {"avoid:kitchen"}),
    ("i need two bedrooms in the ground floor", {"set:bedrooms_on_floor"}),
    ("move the staris outside the house", {"set:external_stair"}),
    ("put bedroom 3 on the ground floor", {"set:bed_3:floor"}),
    ("move the study to the first floor", {"set:study:floor"}),
    ("follow vastu strictly", {"set:vastu"}),
    ("ignore vastu", {"set:vastu"}),
    ("use premium finishes", {"set:finish_level"}),
    ("make the master bedroom bigger and move the kitchen to the south east", {"scale_area:master_bed", "set_zone:kitchen"}),
    ("add an attached bathroom to bedroom 2", {"add_room:bath"}),
    ("make the living room 15 by 12 feet", {"set_size:living"}),
    ("kitchen 10x8", {"set_size:kitchen"}),
    ("master bedroom should be 14 x 12 ft", {"set_size:master_bed"}),
    # bedroom count (the house in this test has 3)
    ("there are three bedrooms, make it two", {"set:bhk"}),
    ("i want only two bedrooms", {"set:bhk"}),
    ("reduce the bedrooms to 2", {"set:bhk"}),
    ("i need just 2 bedrooms instead of 3", {"set:bhk"}),
    ("one less bedroom", {"set:bhk"}),
    ("add two more bedrooms", {"set:bhk"}),
    ("remove bedroom 3", {"remove_room:bed_3"}),
]


def sig(op) -> str:
    if op.op == "set" and op.room:
        return f"set:{op.room}:{op.field}"
    if op.op == "set":
        return f"set:{op.field}"
    if op.op in ("add_room",):
        return f"add_room:{op.type}"
    return f"{op.op}:{op.room}"


def main():
    ok = 0
    for text, want in CASES:
        got = {sig(o) for o in rule_parse_edit(text, REQ)}
        hit = want <= got
        ok += hit
        if not hit:
            print(f"MISS  {text!r:<70} want {sorted(want)}  got {sorted(got)}")
    print(f"\nunderstood {ok}/{len(CASES)} = {ok / len(CASES):.0%}")


if __name__ == "__main__":
    main()
