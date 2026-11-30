"""Edit agent: chat instruction or direct manipulation -> constraint change.

The agent never draws geometry itself. It converts "make the master bedroom
bigger" into a small constraint diff, applies it to the requirements, and the
solver re-plans using the current layout as a hint so the rest stays put.
"""
from __future__ import annotations

import difflib
import re
from typing import Literal, Optional

from pydantic import BaseModel

from planner.agent.llm import chat_json
from planner.bylaws.engine import load_pack
from planner.layout.graph import build_requirements
from planner.layout.solver import local_axes, zone_of
from planner.schemas import Plan, Requirements, RoomReq


class EditOp(BaseModel):
    op: Literal["scale_area", "set_zone", "add_room", "remove_room", "fix_rect", "swap", "set", "move",
                "adjacent", "avoid", "set_size", "convert"]
    room: Optional[str] = None
    other: Optional[str] = None
    factor: Optional[float] = None
    zone: Optional[str] = None
    type: Optional[str] = None
    floor: Optional[int] = None
    rect: Optional[list[int]] = None
    field: Optional[str] = None
    value: Optional[object] = None
    direction: Optional[str] = None


class EditOps(BaseModel):
    ops: list[EditOp]


ALIASES = [
    (r"master (bed ?room|bath ?room|bath|toilet)", None),  # resolved below
    (r"master|main bed ?room|parents'? room|owner'?s? room", "master_bed"),
    (r"kitchen", "kitchen"),
    (r"living|hall|drawing room|lounge", "living"),
    (r"dining", "dining"),
    (r"pooja|puja|prayer|mandir", "pooja"),
    (r"parking|car|garage", "parking"),
    (r"stair|staircase|steps", "stair"),
    (r"common toilet|toilet|washroom|powder room", "toilet"),
    (r"study|office", "study"),
    (r"utility|wash area", "utility"),
    (r"lobby", "lobby_1"),
]
ORDINALS = {"second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "kids": 2, "kid's": 2, "children's": 2, "guest": 2}
ZONES = {
    "north east": "NE", "northeast": "NE", "north-east": "NE", "north west": "NW", "northwest": "NW", "north-west": "NW",
    "south east": "SE", "southeast": "SE", "south-east": "SE", "south west": "SW", "southwest": "SW", "south-west": "SW",
    "north": "N", "south": "S", "east": "E", "west": "W", "ne": "NE", "nw": "NW", "se": "SE", "sw": "SW",
    "centre": "C", "center": "C",
}
LOCAL = {"front": (0, -1), "back": (0, 1), "rear": (0, 1), "left": (-1, 0), "right": (1, 0)}


def resolve_room(phrase: str, req: Requirements) -> Optional[str]:
    p = phrase.lower().strip()
    ids = {r.id for r in req.rooms}
    m = re.search(r"master (bath ?room|bath|toilet)", p)
    if m and "master_bath" in ids:
        return "master_bath"
    m = re.search(r"(bed ?room|bath ?room|bath)\s*(\d)", p) or re.search(r"(second|2nd|third|3rd|fourth|4th|kids|kid's|children's|guest)\s*(bed ?room|room|bath ?room|bath)", p)
    if m:
        a, b = m.group(1), m.group(2)
        num = int(b) if b.isdigit() else ORDINALS.get(a, 2)
        kind = a if not a.isdigit() and not b.isdigit() and a not in ORDINALS else (a if b.isdigit() else b)
        prefix = "bath" if "bath" in kind else "bed"
        rid = f"{prefix}_{num}"
        if rid in ids:
            return rid
        if prefix == "bed" and num == 1 and "master_bed" in ids:
            return "master_bed"
    for pat, rid in ALIASES:
        if rid and re.search(pat, p) and rid in ids:
            return rid
    if re.search(r"bed ?room", p):
        beds = [r.id for r in req.rooms if r.type == "bedroom" and r.unit == "owner"]
        return beds[0] if beds else None
    for r in req.rooms:
        if r.label.lower() in p or r.id in p:
            return r.id
    return None


NUMBER_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5"}


def floor_word(lvl: int) -> str:
    return ["ground floor", "first floor", "second floor"][lvl] if 0 <= lvl < 3 else f"floor {lvl}"


def apply_external_stair(req: Requirements) -> None:
    """External staircase: its own front entrance, no link to the ground-floor living room or lobby."""
    if not req.params.get("external_stair"):
        return
    ground = {r.id for r in req.rooms if r.floor == 0 and r.type != "stair"}
    req.adjacency = [p for p in req.adjacency if not ("stair" in p and (p[0] in ground or p[1] in ground))]


# words the parser keys on; anything typed close to one of these is corrected first ("kitchn", "livng", "staris")
VOCAB = ["kitchen", "living", "bedroom", "bedrooms", "bathroom", "bathrooms", "dining", "pooja", "study", "parking",
         "staircase", "stairs", "toilet", "master", "bigger", "smaller", "larger", "south", "north", "east", "west",
         "floor", "ground", "first", "second", "remove", "move", "swap", "outside", "inside", "utility", "lobby",
         "garage", "increase", "decrease", "attached", "exchange", "cramped", "spacious", "beside", "adjacent",
         "towards", "corner", "between", "please", "should", "another", "without", "delete", "bathroom"]
SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:ft|feet|foot|'|m|metres?|meters?)?\s*(?:x|by|\*|×)\s*(\d+(?:\.\d+)?)\s*(ft|feet|foot|'|m|metres?|meters?)?")
NEAR_RE = r"next to|beside|besides|near|adjacent to|close to|connected to|attached to|opening into|opening to"
AWAY_RE = r"away from|far from|not be (?:near|next to|beside|adjacent to|close to)|not next to|not near|not beside|not adjacent to|not close to|separate from|apart from"
GROW_RE = r"too small|cramped|tight|congested|not enough space|more space|very small|is small|bigger|larger|wider|more spacious|enlarge|expand|increase"
SHRINK_RE = r"too big|too large|huge|oversized|too much space|smaller|reduce|shrink|decrease|compact"


def normalize(text: str) -> str:
    t = text.lower().replace("’", "'")
    t = re.sub(r"\b(\d)\s*b\s*h\s*k\b", r"\1bhk", t)
    words = re.split(r"(\W+)", t)
    for i, w in enumerate(words):
        if len(w) >= 4 and w.isalpha() and w not in VOCAB:
            hit = difflib.get_close_matches(w, VOCAB, n=1, cutoff=0.8)
            if hit:
                words[i] = hit[0]
    return "".join(words)


def _rooms_in(phrase: str, req: Requirements) -> Optional[str]:
    phrase = re.sub(r"\b(the|a|an|my|our|room's|should|be|is|must|to|kept|placed|put|keep|place)\b", " ", phrase)
    return resolve_room(phrase, req)


def _intent(c: str, req: Requirements) -> Optional[list[EditOp]]:
    """New intents, tried before the older patterns. Returns ops or None."""
    # exact size: "living room 15 by 12 feet", "kitchen 10x8"
    m = SIZE_RE.search(c)
    if m:
        rid = _rooms_in(SIZE_RE.sub(" ", c), req)
        if rid:
            a, b = float(m.group(1)), float(m.group(2))
            unit = (m.group(3) or "").strip()
            k = 1000.0 if unit.startswith("m") and unit != "'" else 304.8
            return [EditOp(op="set_size", room=rid, value=[round(a * k), round(b * k)])]
    # keep apart / put next to
    m = re.search(rf"(.+?)\s+(?:should be |must be |to be |is )?(?:{AWAY_RE})\s+(.+)", c)
    if m:
        a, b = _rooms_in(m.group(1), req), _rooms_in(m.group(2), req)
        if a and b and a != b:
            return [EditOp(op="avoid", room=a, other=b)]
    m = re.search(rf"(.+?)\s+(?:should be |must be |to be |is )?(?:{NEAR_RE})\s+(.+)", c)
    if m and not re.search(r"attached (bath|toilet)", c):
        a, b = _rooms_in(m.group(1), req), _rooms_in(m.group(2), req)
        if a and b and a != b:
            return [EditOp(op="adjacent", room=a, other=b)]
    # attached bathroom for a bedroom
    if re.search(r"attached (bath ?room|bath|toilet|washroom)|(bath ?room|bath|toilet) (to|for|in|inside) (the )?(master|bed ?room|bedroom \d)", c) \
            and re.search(r"add|need|want|give|include|attach|with", c):
        tgt = re.sub(r"attached|bath ?rooms?|bath|toilet|washroom", " ", c)
        rid = _rooms_in(tgt, req)
        if rid and req.room(rid) and req.room(rid).type == "bedroom":
            return [EditOp(op="add_room", type="bath", room=rid)]
    # remove (before "add/need", so "I don't need a study" removes it)
    m = re.search(r"(?:remove|delete|drop|get rid of|don'?t need|do not need|don'?t want|do not want|no need (?:for|of)|without)(?: the| a| an| any)? (.+)", c) \
        or re.match(r"(?:no|skip) (.+)", c)
    if m:
        what = m.group(1)
        if re.search(r"\bfloor\b", what):
            return [EditOp(op="set", field="floors", value=max(1, req.floors - 1))]
        if re.search(r"bed ?room", what) and not re.search(r"\d|second|third|guest|kids", what):
            return [EditOp(op="set", field="bhk", value=max(1, req.bhk - 1))]
        rid = _rooms_in(what, req)
        if rid:
            return [EditOp(op="remove_room", room=rid)]
    # "one more bedroom", "another bedroom"
    if re.search(r"(one more|another|extra|additional|1 more) bed ?room", c):
        return [EditOp(op="set", field="bhk", value=min(5, req.bhk + 1))]
    # floors up/down
    if re.search(r"(one )?(more|another|extra|additional) floor|add (a |one )?floor|increase (the )?floors", c):
        return [EditOp(op="set", field="floors", value=min(3, req.floors + 1))]
    if re.search(r"(one |a )?(less|fewer) floor|reduce (the )?floors", c):
        return [EditOp(op="set", field="floors", value=max(1, req.floors - 1))]
    # a specific room to a floor: "put bedroom 3 on the ground floor" (not a count of bedrooms)
    fl = re.search(r"(ground|first|second|top|upper) floor", c)
    if fl and not re.search(r"bed ?rooms\b|\b(one|two|three|four|\d)\s+bed ?rooms?", c):
        rid = _rooms_in(c[:fl.start()] + " " + c[fl.end():], req)
        if rid and req.room(rid) and req.room(rid).type != "stair":
            lvl = {"ground": 0, "first": 1, "second": 2, "top": req.floors - 1, "upper": min(1, req.floors - 1)}[fl.group(1)]
            return [EditOp(op="set", room=rid, field="floor", value=lvl)]
    # feelings about size: "kitchen is too small", "the living room feels cramped", "bigger kitchen please"
    grow, shrink = re.search(GROW_RE, c), re.search(SHRINK_RE, c)
    if (grow or shrink) and not re.search(r"\b(move|put|place|shift|swap|exchange)\b", c):
        rid = _rooms_in(re.sub(GROW_RE + "|" + SHRINK_RE, " ", c), req)
        if rid:
            pct = re.search(r"(\d+)\s*%", c)
            amount = int(pct.group(1)) / 100 if pct else 0.2
            up = bool(grow) and not (shrink and shrink.start() < grow.start())
            return [EditOp(op="scale_area", room=rid, factor=1 + amount if up else 1 - amount)]
    return None


CONVERT_TO = [(r"bed ?rooms?|room for (?:my |our )?(?:parents|kids|guests?)", "bedroom"), (r"study|office", "study"),
              (r"pooja|puja|mandir", "pooja"), (r"utility|wash area", "utility"), (r"dining", "dining")]


def _target_type(phrase: str) -> Optional[str]:
    return next((t for pat, t in CONVERT_TO if re.search(pat, phrase)), None)


def _convert(t: str, req: Requirements) -> tuple[list[EditOp], str]:
    """'turn the dining into a bedroom', 'replace the study with a bedroom',
    'remove the dining and make it a bedroom instead' -> one convert op (and the text that's left)."""
    pats = [
        r"(?:convert|turn|change)\s+(?:the\s+)?(.+?)\s+(?:into|in to|to|as)\s+(?:a |an |one |another )?(.+?)(?: instead)?(?=$|,|;|\.| and )",
        r"(?:make|use)\s+(?:the\s+)?(.+?)\s+(?:into|in to|as)\s+(?:a |an |one |another )?(.+?)(?: instead)?(?=$|,|;|\.| and )",
        r"(?:replace)\s+(?:the\s+)?(.+?)\s+(?:with|by)\s+(?:a |an |one |another )?(.+?)(?: instead)?(?=$|,|;|\.| and )",
        r"(?:remove|delete|drop)\s+(?:the\s+)?(.+?)\s+and\s+(?:make it|use it as|use it for|turn it into|put|add|have)\s+(?:a |an |one |two |another |the )?(.+?)(?: instead| there| in its place)?(?=$|,|;|\.| and )",
        r"(?:instead of|in place of)\s+(?:the\s+)?(.+?),?\s+(?:i want|i need|put|add|make|have|give me)\s+(?:a |an |one |another )?(.+?)(?=$|,|;|\.| and )",
    ]
    for pat in pats:
        m = re.search(pat, t)
        if not m:
            continue
        src = _rooms_in(m.group(1), req)
        to = _target_type(m.group(2))
        if src and to and req.room(src) and req.room(src).type != to:
            return [EditOp(op="convert", room=src, type=to)], (t[:m.start()] + " " + t[m.end():])
    return [], t


NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "a": 1, "an": 1, "single": 1}
NUM_RE = r"(\d|one|two|three|four|five)"


def _num(w: str) -> int:
    return int(w) if w.isdigit() else NUM[w]


def _bedroom_count(t: str, req: Requirements) -> tuple[list[EditOp], str]:
    """How many bedrooms the house should have: 'make it two bedrooms', 'there are three bedrooms, make it two',
    'reduce the bedrooms to 2', 'one less bedroom', 'two more bedrooms', 'a two bhk'.
    Requests about one floor ('two bedrooms on the ground floor') and about a numbered room ('bedroom 2') are left alone."""
    if re.search(r"(ground|first|second|top|upper) floor", t):
        return [], t
    if not re.search(r"bed ?rooms?|bhk", t):
        return [], t
    s = re.sub(r"bed ?room\s*\d", " ", t)  # "bedroom 2" names a room, it isn't a count
    s = re.sub(rf"instead of\s+{NUM_RE}\b", " ", s)  # "2 bedrooms instead of 3": the 3 is what they have now
    s = re.sub(rf"(?:there are|there is|we have|it has|currently|now has|now)\s+{NUM_RE}\b", " ", s)
    target = None
    m = re.search(rf"\b{NUM_RE}\s*(?:more|extra|additional)\s*bed ?rooms?|add\s+{NUM_RE}\s+(?:more\s+)?bed ?rooms", s)
    if m:
        target = req.bhk + _num(m.group(1) or m.group(2))
    m = m or re.search(rf"\b{NUM_RE}\s*(?:less|fewer)\s*bed ?rooms?|(?:remove|delete|drop)\s+{NUM_RE}\s+bed ?rooms?", s)
    if target is None and m:
        target = req.bhk - _num(m.group(1) or m.group(2))
    if target is None:
        m = re.search(rf"\b{NUM_RE}\s*-?\s*(?:bhk|bed ?rooms?\b)", s) or re.search(rf"bed ?rooms?\s+(?:to|into|as)\s+(?:just |only )?{NUM_RE}\b", s)
        later = re.search(rf"(?:make it|change it to|reduce (?:it )?to|only|just|to)\s+(?:a |an )?{NUM_RE}\b", s)
        if later and (not m or later.start() > m.start()):
            target = _num(later.group(1))
        elif m:
            target = _num(m.group(1))
    if target is None:
        return [], t
    target = max(1, min(5, target))
    # take the bedroom talk out of the text so other rules don't read it again
    rest = re.sub(r"[^,.;]*(bed ?rooms?|bhk)\b[^,.;]*", " ", t)
    rest = re.sub(rf"\b(make it|change it to|reduce it to)\s+(?:a |an )?{NUM_RE}\b", " ", rest)
    return [EditOp(op="set", field="bhk", value=target)], rest


def rule_parse_edit(text: str, req: Requirements) -> list[EditOp]:
    t = normalize(text)
    ops, t = _convert(t, req)
    if not ops:
        ops, t = _bedroom_count(t, req)
    # swaps first: their "and" must not split the clause
    for m in list(re.finditer(r"(?:swap|exchange|interchange) (?:the )?([\w' ]+?) (?:and|with) (?:the )?([\w' ]+?\d?)(?=$|,|;|\.| and (?:make|move|add|remove|put|shrink|increase))", t)):
        a, b = resolve_room(m.group(1), req), resolve_room(m.group(2), req)
        if a and b:
            ops.append(EditOp(op="swap", room=a, other=b))
            t = t.replace(m.group(0), " ")
    for clause in re.split(r"\band\b|,|;|\.\s", t):
        c = clause.strip()
        if not c:
            continue
        # staircase outside / inside the house ("staris" and "stiars" are common typos)
        if re.search(r"\b(stai?rs?|staris|stiars|stairs?case|steps)\b", c):
            if re.search(r"outside|out side|external|exterior|outdoor|open to the (road|front)|separate entr", c):
                ops.append(EditOp(op="set", field="external_stair", value=True))
                continue
            if re.search(r"\b(inside|internal|interior)\b", c) and not re.search(r"not inside", c):
                ops.append(EditOp(op="set", field="external_stair", value=False))
                continue
        new = _intent(c, req)
        if new:
            ops += new
            continue
        # "two bedrooms on the ground floor"
        fl = re.search(r"(ground|first|second|top|upper) floor", c)
        if fl and re.search(r"bed ?rooms?", c):
            nums = [NUMBER_WORDS.get(n, n) for n in re.findall(r"\b(\d|one|two|three|four|five)\b", c)]
            if nums:
                lvl = {"ground": 0, "first": 1, "second": 2, "top": req.floors - 1, "upper": min(1, req.floors - 1)}[fl.group(1)]
                ops.append(EditOp(op="set", field="bedrooms_on_floor", floor=lvl, value=int(nums[-1])))
                continue
        # bigger / smaller
        m = re.search(r"(?:make |increase )?(?:the )?(.+?) (bigger|larger|wider|smaller|tighter|compact|more spacious)", c) \
            or re.search(r"(increase|enlarge|expand|reduce|shrink|decrease)(?: the)? (?:size of (?:the )?)?(.+)", c)
        if m:
            g1, g2 = m.group(1), m.group(2)
            word, phrase = (g2, g1) if g2 in ("bigger", "larger", "wider", "smaller", "tighter", "compact", "more spacious") else (g1, g2)
            rid = resolve_room(phrase, req)
            if rid:
                pct = re.search(r"(\d+)\s*%", c)
                amount = int(pct.group(1)) / 100 if pct else 0.2
                grow = word in ("bigger", "larger", "wider", "more spacious", "increase", "enlarge", "expand")
                ops.append(EditOp(op="scale_area", room=rid, factor=1 + amount if grow else 1 - amount))
                continue
        # move to compass zone or local side
        m = re.search(r"(?:move|put|place|shift|keep)(?: the)? (.+?) (?:to|in|into|towards|at|on)(?: the)? (.+)", c)
        if m:
            rid = resolve_room(m.group(1), req)
            dest = m.group(2).strip()
            zone = next((z for k, z in sorted(ZONES.items(), key=lambda kv: -len(kv[0])) if re.search(rf"\b{k}\b", dest)), None)
            side = next((k for k in LOCAL if re.search(rf"\b{k}\b", dest)), None)
            fl = re.search(r"(ground|first|second|top) floor", dest)
            if rid and fl:
                ops.append(EditOp(op="set", room=rid, field="floor",
                                  value={"ground": 0, "first": 1, "second": 2, "top": req.floors - 1}[fl.group(1)]))
                continue
            if rid and zone:
                ops.append(EditOp(op="set_zone", room=rid, zone=zone))
                continue
            if rid and side:
                ops.append(EditOp(op="move", room=rid, direction=side))
                continue
        zone = next((z for k, z in sorted(ZONES.items(), key=lambda kv: -len(kv[0])) if re.search(rf"\b{k}\b", c)), None)
        if zone and zone != "C" and not re.search(r"facing", c):
            words = sorted(ZONES, key=len, reverse=True)
            rid = _rooms_in(re.sub("|".join(rf"\b{re.escape(w)}\b" for w in words), " ", c), req)
            if rid:
                ops.append(EditOp(op="set_zone", room=rid, zone=zone))
                continue
        # add / remove rooms
        m = re.search(r"(?:add|include|need|want)(?: a| an| one more| another)? (pooja|study|utility|bed ?room|bath ?room|toilet|parking|dining)", c)
        if m:
            kind = m.group(1).replace(" ", "")
            if kind in ("bedroom",):
                ops.append(EditOp(op="set", field="bhk", value=req.bhk + 1))
            else:
                typ = {"bathroom": "toilet"}.get(kind, kind)
                ops.append(EditOp(op="add_room", type=typ))
            continue
        m = re.search(r"(?:remove|delete|drop|no need (?:for|of)?|don'?t need)(?: the| a)? (.+)", c)
        if m:
            if re.search(r"bed ?room", m.group(1)) and not re.search(r"\d|second|third|guest|kids", m.group(1)):
                ops.append(EditOp(op="set", field="bhk", value=max(1, req.bhk - 1)))
                continue
            rid = resolve_room(m.group(1), req)
            if rid:
                ops.append(EditOp(op="remove_room", room=rid))
                continue
        # global settings
        m = re.search(r"(\d)\s*bhk", c)
        if m:
            ops.append(EditOp(op="set", field="bhk", value=int(m.group(1))))
            continue
        m = re.search(r"g\s*\+\s*(\d)|(\d)\s*floors?", c)
        if m:
            ops.append(EditOp(op="set", field="floors", value=int(m.group(1)) + 1 if m.group(1) else int(m.group(2))))
            continue
        if re.search(r"(ignore|no|without|skip) vastu", c):
            ops.append(EditOp(op="set", field="vastu", value="none"))
        elif re.search(r"strict vastu|follow vastu strictly", c):
            ops.append(EditOp(op="set", field="vastu", value="strict"))
        for lvl in ("basic", "standard", "premium"):
            if re.search(rf"\b{lvl}\b (finish|finishes|quality)|\b{lvl}\b", c) and "finish" in c:
                ops.append(EditOp(op="set", field="finish_level", value=lvl))
        if re.search(r"rental|rent out|tenant", c) and not re.search(r"remove|no|without", c):
            ops.append(EditOp(op="set", field="rental_unit", value=True))
    return ops


SYSTEM = (
    "You turn a homeowner's edit request for a house floor plan into JSON edit operations. "
    "Use only room ids from the provided list. Ops: scale_area(room,factor), set_zone(room,zone N/NE/E/SE/S/SW/W/NW), "
    "move(room,direction front/back/left/right), swap(room,other), add_room(type), remove_room(room), "
    "adjacent(room,other), avoid(room,other), set_size(room, value=[width_mm, depth_mm]), "
    "set(field in bhk/floors/vastu/finish_level/budget_inr/rental_unit, value) or set(room, field='floor', value)."
)


def parse_edit(text: str, req: Requirements) -> tuple[list[EditOp], str]:
    ops = rule_parse_edit(text, req)
    if ops:
        return ops, "rules"
    rooms = ", ".join(f"{r.id} ({r.label})" for r in req.rooms)
    out = chat_json(SYSTEM, f"Rooms: {rooms}\nRequest: {text}", EditOps.model_json_schema())
    if out:
        try:
            parsed = EditOps.model_validate(out).ops
            ids = {r.id for r in req.rooms}
            parsed = [o for o in parsed if (o.room is None or o.room in ids)]
            if parsed:
                return parsed, "llm"
        except Exception:
            pass
    return [], "none"


def _rebuild(req: Requirements, **changes) -> Requirements:
    params = {**req.params, **changes}
    extra = {k: params.pop(k) for k in ("external_stair", "removed") if k in params}
    new = build_requirements(req.plot, **params)
    new.params.update(extra)
    gone = set(extra.get("removed") or [])
    if gone:  # rooms the user removed earlier stay removed
        new.rooms = [r for r in new.rooms if r.id not in gone and r.attached_to not in gone]
        new.adjacency = [p for p in new.adjacency if not (set(p) & gone)]
        new.avoid_adjacent = [p for p in new.avoid_adjacent if not (set(p) & gone)]
    apply_external_stair(new)
    # keep per-room overrides that still apply
    old = {r.id: r for r in req.rooms}
    for r in new.rooms:
        o = old.get(r.id)
        if o:
            r.min_area_m2, r.max_area_m2, r.zone = o.min_area_m2, o.max_area_m2, o.zone
    return new


def apply_ops(req: Requirements, ops: list[EditOp], plan: Optional[Plan] = None) -> tuple[Requirements, list[str]]:
    req = req.model_copy(deep=True)
    log: list[str] = []
    pack = load_pack(req.plot.city)
    for op in ops:
        r = req.room(op.room) if op.room else None
        if op.op == "scale_area" and r:
            # scale from the room's CURRENT size in the plan (the solver usually makes rooms
            # bigger than their minimum, so scaling the minimum alone may change nothing)
            g = next((q for q in plan.all_rooms() if q.id == r.id), None) if plan else None
            base = g.area_m2 if g else r.min_area_m2
            floor_min = pack["room_minimums"].get(r.type, {"area": 1})["area"]
            if op.factor >= 1:
                r.min_area_m2 = round(max(floor_min, base * op.factor * 0.97), 1)
                r.max_area_m2 = round(max(r.min_area_m2 * 1.15, base * op.factor * 1.1), 1)
            else:
                r.max_area_m2 = round(max(floor_min * 1.05, base * op.factor * 1.03), 1)
                r.min_area_m2 = round(min(r.min_area_m2, max(floor_min, r.max_area_m2 * 0.9)), 1)
            r.fixed_rect = None
            if op.factor >= 1 and plan:
                # growing one room must not quietly shrink the other main rooms on its floor
                current = {q.id: q for q in plan.all_rooms()}
                for q in req.rooms:
                    gq = current.get(q.id)
                    if q.id != r.id and gq and q.floor == r.floor and q.type in ("living", "bedroom", "dining", "kitchen", "study"):
                        q.min_area_m2 = round(max(q.min_area_m2, gq.area_m2 * 0.9), 1)
            log.append(f"{r.label}: target area now at least {r.min_area_m2} m2")
        elif op.op == "set_zone" and r:
            r.zone = op.zone
            r.zone_hard = True
            r.fixed_rect = None
            if req.vastu == "none":
                req.vastu = "preferred"
            log.append(f"{r.label}: placed towards {op.zone}")
        elif op.op == "move" and r:
            dx, dy = LOCAL[op.direction]
            xdir, ydir = local_axes(req.plot.facing)
            east, north = dx * xdir[0] + dy * ydir[0], dx * xdir[1] + dy * ydir[1]
            r.zone = ("N" if north > 0 else "S" if north < 0 else "") + ("E" if east > 0 else "W" if east < 0 else "")
            r.zone_hard = True
            r.fixed_rect = None
            log.append(f"{r.label}: moved to the {op.direction} ({r.zone})")
        elif op.op == "swap" and plan:
            a, b = req.room(op.room), req.room(op.other)
            ga = next((g for g in plan.all_rooms() if g.id == op.room), None)
            gb = next((g for g in plan.all_rooms() if g.id == op.other), None)
            if a and b and a.floor != b.floor:
                log.append(f"Can't swap {a.label} and {b.label}: they are on different floors "
                           f"(try 'put {a.label.lower()} on {'ground' if b.floor == 0 else 'first'} floor')")
            elif a and b and ga and gb:
                env = plan.envelope
                a.zone = zone_of(gb.x + gb.w / 2, gb.y + gb.h / 2, env.plot.width_mm, env.plot.depth_mm, req.plot.facing)
                b.zone = zone_of(ga.x + ga.w / 2, ga.y + ga.h / 2, env.plot.width_mm, env.plot.depth_mm, req.plot.facing)
                a.fixed_rect = b.fixed_rect = None
                if a.zone != b.zone:
                    a.zone_hard = b.zone_hard = True
                else:
                    a.zone_hard = b.zone_hard = False
                if req.vastu == "none":
                    req.vastu = "preferred"
                log.append(f"Swapped {a.label} and {b.label}")
        elif op.op == "fix_rect" and r and op.rect:
            r.fixed_rect = [int(v) for v in op.rect]
            w, h = op.rect[2], op.rect[3]
            r.min_area_m2 = min(r.min_area_m2, round(w * h / 1e6, 1))
            r.max_area_m2 = max(r.max_area_m2 or 0, round(w * h / 1e6, 1) + 0.1)
            log.append(f"{r.label}: fixed at {w / 1000:.1f} x {h / 1000:.1f} m")
        elif op.op == "remove_room" and r:
            if r.type in ("living", "kitchen", "stair"):
                log.append(f"{r.label} is essential and was kept")
                continue
            req.rooms = [q for q in req.rooms if q.id != r.id and q.attached_to != r.id]
            req.params["removed"] = sorted(set(req.params.get("removed") or []) | {r.id})
            if r.type == "dining":
                # without a dining room the kitchen opens off the living room
                lv = req.room("living")
                if lv:
                    req.adjacency = [p for p in req.adjacency if "dining" not in p]
                    if ("kitchen", "living") not in req.adjacency and ("living", "kitchen") not in req.adjacency:
                        req.adjacency.append(("kitchen", "living"))
            req.adjacency = [p for p in req.adjacency if r.id not in p]
            req.avoid_adjacent = [p for p in req.avoid_adjacent if r.id not in p]
            if r.type == "pooja":
                req.params["pooja"] = False
            if r.type == "study":
                req.params["study"] = False
            if r.type == "parking":
                req.params["parking"] = False
            log.append(f"Removed {r.label}")
        elif op.op == "add_room" and op.type and not (op.type == "bath" and r is not None):
            gone = list(req.params.get("removed") or [])
            back = [g for g in gone if g == op.type or g.startswith(op.type + "_")]
            if back:  # bring back a room that was removed earlier, with its usual links
                req.params["removed"] = [g for g in gone if g not in back]
                req = _rebuild(req)
                log.append(f"Added the {op.type} back")
                continue
            if op.type in ("pooja", "study", "parking"):
                req = _rebuild(req, **{op.type: True})
                log.append(f"Added {op.type}")
            else:
                mins = pack["room_minimums"].get(op.type)
                if not mins:
                    continue
                fl = op.floor if op.floor is not None else 0
                rid = f"{op.type}_{len(req.rooms) + 1}"
                req.rooms.append(RoomReq(id=rid, type=op.type, label=op.type.title(), floor=fl,
                                         min_area_m2=mins["area"], max_area_m2=mins["area"] * 1.6, min_width_mm=int(mins["width"])))
                log.append(f"Added {op.type} on floor {fl}")
        elif op.op == "convert" and r and op.type:
            if r.type in ("living", "kitchen", "stair"):
                log.append(f"{r.label} is essential, so it can't be turned into something else")
                continue
            lvl, label = r.floor, r.label
            sub, sub_log = apply_ops(req, [EditOp(op="remove_room", room=r.id)], plan)
            req = sub
            if op.type == "bedroom":
                before = {q.id for q in req.rooms}
                req = _rebuild(req, bhk=req.bhk + 1)
                # the new bedroom (and its bath) go where the old room was
                for q in req.rooms:
                    if q.id not in before and q.type in ("bedroom", "bath"):
                        q.floor = lvl
                        q.zone = None
                new_bed = next((q for q in req.rooms if q.id not in before and q.type == "bedroom"), None)
                req.adjacency = [p for p in req.adjacency if not (new_bed and new_bed.id in p and "stair" in p)]
                log.append(f"{label} turned into {new_bed.label if new_bed else 'a bedroom'} on the {floor_word(lvl)}")
            else:
                req, add_log = apply_ops(req, [EditOp(op="add_room", type=op.type, floor=lvl)], plan)
                for q in req.rooms:
                    if q.type == op.type and q.floor != lvl and not any(x.type == op.type and x.floor == lvl for x in req.rooms):
                        q.floor = lvl
                log.append(f"{label} turned into a {op.type} on the {floor_word(lvl)}")
        elif op.op in ("adjacent", "avoid") and r and req.room(op.other or ""):
            o = req.room(op.other)
            pair = (r.id, o.id)
            if op.op == "adjacent":
                if r.floor != o.floor:
                    log.append(f"{r.label} and {o.label} are on different floors, so they can't share a wall")
                    continue
                req.avoid_adjacent = [p for p in req.avoid_adjacent if set(p) != set(pair)]
                if pair not in req.adjacency and pair[::-1] not in req.adjacency:
                    req.adjacency.append(pair)
                r.fixed_rect = o.fixed_rect = None
                log.append(f"{r.label} will be next to {o.label}")
            else:
                req.adjacency = [p for p in req.adjacency if set(p) != set(pair)]
                if pair not in req.avoid_adjacent and pair[::-1] not in req.avoid_adjacent:
                    req.avoid_adjacent.append(pair)
                r.fixed_rect = o.fixed_rect = None
                log.append(f"{r.label} will be kept away from {o.label}")
        elif op.op == "set_size" and r and isinstance(op.value, (list, tuple)) and len(op.value) == 2:
            a_mm, b_mm = sorted(float(v) for v in op.value)
            area = a_mm * b_mm / 1e6
            r.min_area_m2 = round(area * 0.92, 1)
            r.max_area_m2 = round(area * 1.12, 1)
            r.min_width_mm = int(max(900, a_mm * 0.9) // 300 * 300)
            r.fixed_rect = None
            log.append(f"{r.label}: about {b_mm / 304.8:.0f} x {a_mm / 304.8:.0f} ft ({round(area * 10.764)} sq ft)")
        elif op.op == "add_room" and op.type == "bath" and r and r.type == "bedroom":
            if any(q.attached_to == r.id for q in req.rooms):
                log.append(f"{r.label} already has an attached bathroom")
                continue
            mins = pack["room_minimums"].get("bath", {"area": 3.2, "width": 1500})
            n = 2
            while req.room(f"bath_{n}"):
                n += 1
            bid = "master_bath" if r.id == "master_bed" and not req.room("master_bath") else f"bath_{n}"
            req.rooms.append(RoomReq(id=bid, type="bath", label="Master bath" if bid == "master_bath" else f"Bath {n}",
                                     floor=r.floor, attached_to=r.id, min_area_m2=mins["area"],
                                     max_area_m2=round(mins["area"] * 1.5, 1), min_width_mm=int(mins["width"])))
            req.adjacency.append((bid, r.id))
            log.append(f"Added an attached bathroom to {r.label}")
        elif op.op == "set" and op.field == "external_stair":
            if req.floors < 2:
                log.append("This is a single-floor house, so there is no staircase to move outside")
                continue
            if op.value:
                req.params["external_stair"] = True
                apply_external_stair(req)
                log.append("Staircase moved outside: it gets its own entrance from the front, not through the house")
            else:
                req.params = {k: v for k, v in req.params.items() if k != "external_stair"}
                req = _rebuild(req)  # restores the stair <-> living / lobby links
                log.append("Staircase moved back inside the house")
        elif op.op == "set" and op.field == "bedrooms_on_floor" and op.floor is not None:
            want = int(op.value)
            lvl = op.floor
            if not (0 <= lvl < req.floors):
                log.append("That floor doesn't exist in this house")
                continue
            beds = [q for q in req.rooms if q.type == "bedroom" and q.unit == "owner"]
            here = [q for q in beds if q.floor == lvl]
            if want > len(beds):
                req = _rebuild(req, bhk=req.bhk + (want - len(beds)))
                beds = [q for q in req.rooms if q.type == "bedroom" and q.unit == "owner"]
                here = [q for q in beds if q.floor == lvl]
            moved = 0
            beds_before = [q.model_copy() for q in beds]
            # bring bedrooms down/up from other floors: non-master first, the last-numbered first
            others = sorted([q for q in beds if q.floor != lvl], key=lambda q: (q.id == "master_bed", -int(re.sub(r"\D", "", q.id) or 0)))
            while len(here) < want and others:
                q = others.pop(0)
                q.floor = lvl
                q.zone = None
                q.fixed_rect = None
                for a in req.rooms:
                    if a.attached_to == q.id:
                        a.floor = lvl
                here.append(q)
                moved += 1
                log.append(f"{q.label}: moved to the {floor_word(lvl)}")
            # too many here: send extras to another floor
            spare = [f for f in range(req.floors) if f != lvl]
            while len(here) > want and spare:
                q = next((x for x in sorted(here, key=lambda x: x.id, reverse=True) if x.id != "master_bed"), here[-1])
                here.remove(q)
                moved += 1
                q.floor = spare[-1]
                q.zone = None
                for a in req.rooms:
                    if a.attached_to == q.id:
                        a.floor = q.floor
                log.append(f"{q.label}: moved to the {floor_word(q.floor)}")
            # does the floor still fit inside the bylaw footprint? (minimum areas + ~15% for walls and passages)
            from planner.bylaws.engine import compute_envelope
            cap = compute_envelope(req.plot, req.floors).max_footprint_m2
            load = sum(q.min_area_m2 for q in req.rooms if q.floor == lvl)
            if moved and load > 0.85 * cap:
                for b in beds_before:  # undo
                    q = req.room(b.id)
                    if q:
                        q.floor, q.zone = b.floor, b.zone
                        for a in req.rooms:
                            if a.attached_to == q.id:
                                a.floor = b.floor
                del log[-moved:]
                tips = ["remove the car parking" if req.room("parking") and lvl == 0 else None,
                        "remove the pooja room" if req.room("pooja") and req.room("pooja").floor == lvl else None,
                        f"make it G+{req.floors}" if req.floors < 3 else None]
                tips = [t for t in tips if t]
                log.append(f"{want} bedrooms don't fit on the {floor_word(lvl)}: the rooms need about {round(load * 10.764)} ft² "
                           f"but the bylaws allow {round(cap * 10.764)} ft² per floor, before walls and passages. "
                           + (f"To make space, ask me to {' or '.join(tips)} first." if tips else ""))
                continue
            # links written for a bedroom's old floor (e.g. "next to the stair landing") no longer apply
            # (an attached bath moved with its bedroom, so that pair stays; only pairs now split across floors go)
            moved_ids = {q.id for q in beds if q.floor != next((b.floor for b in beds_before if b.id == q.id), q.floor)}

            def same_floor(pair):
                ra, rb = req.room(pair[0]), req.room(pair[1])
                return ra is not None and rb is not None and ra.floor == rb.floor and "stair" not in (ra.type, rb.type)
            req.adjacency = [p for p in req.adjacency if not (set(p) & moved_ids) or same_floor(p)]
            apply_external_stair(req)
            if not moved:
                log.append(f"The {floor_word(lvl)} already has {want} bedroom{'s' if want != 1 else ''}")
        elif op.op == "set" and op.field:
            if op.room and r and op.field == "floor":
                v = int(op.value)
                if 0 <= v < req.floors:
                    r.floor = v
                    for q in req.rooms:
                        if q.attached_to == r.id:
                            q.floor = v
                    log.append(f"{r.label}: moved to floor {v}")
            elif op.field in ("bhk", "floors", "vastu", "finish_level", "budget_inr", "rental_unit"):
                if op.field in ("finish_level", "budget_inr", "vastu"):
                    setattr(req, op.field, op.value)
                    req.params[op.field] = op.value
                    if op.field == "vastu":
                        req = _rebuild(req, vastu=op.value)
                else:
                    before_bhk = req.bhk
                    req = _rebuild(req, **{op.field: op.value})
                if op.field == "bhk":
                    n = int(op.value)
                    if n == before_bhk:
                        log.append(f"The house already has {n} bedroom{'s' if n != 1 else ''}")
                    else:
                        log.append(f"{'Down' if n < before_bhk else 'Up'} from {before_bhk} to {n} bedroom{'s' if n != 1 else ''} ({n} BHK)")
                else:
                    log.append(f"Set {op.field} to {op.value}")
    return req, log


def touched_rooms(ops: list[EditOp]) -> set[str]:
    """Rooms an edit changes directly; they are free to move when re-planning."""
    out: set[str] = set()
    for o in ops:
        if o.op in ("scale_area", "set_zone", "move", "swap", "set", "set_size", "adjacent", "avoid") and o.room:
            out.add(o.room)
        if o.op in ("adjacent", "avoid") and o.other:
            out.add(o.other)
        if o.op in ("convert", "remove_room") and o.room:
            # the rooms around the changed one need to rearrange; let the main rooms of that floor move
            out |= {o.room, "living", "kitchen", "dining"}
        if o.op == "swap" and o.other:
            out.add(o.other)
    return out


def swap_pairs(ops: list[EditOp]) -> list[tuple[str, str]]:
    return [(o.room, o.other) for o in ops if o.op == "swap" and o.room and o.other]
