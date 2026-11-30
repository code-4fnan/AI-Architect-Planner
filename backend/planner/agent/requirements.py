"""Requirement agent: free-text brief -> structured house requirements.

Uses a local LLM (Ollama) when available and always runs a rule-based parser;
rule results fill anything the LLM leaves out, so the agent works offline at
zero cost. Missing essentials come back as follow-up questions.
"""
from __future__ import annotations

import math
import re
from typing import Literal, Optional

from pydantic import BaseModel

from planner.agent.llm import chat_json
from planner.layout.graph import build_requirements
from planner.schemas import Plot, Requirements

FT = 304.8


class BriefFields(BaseModel):
    width_mm: Optional[int] = None
    depth_mm: Optional[int] = None
    facing: Optional[Literal["N", "E", "S", "W"]] = None
    road_width_mm: Optional[int] = None
    corner: Optional[bool] = None
    city: Optional[str] = None
    bhk: Optional[int] = None
    floors: Optional[int] = None
    budget_inr: Optional[int] = None
    vastu: Optional[Literal["none", "preferred", "strict"]] = None
    pooja: Optional[bool] = None
    parking: Optional[bool] = None
    study: Optional[bool] = None
    rental_unit: Optional[bool] = None
    elderly: Optional[bool] = None
    finish_level: Optional[Literal["basic", "standard", "premium"]] = None
    family_size: Optional[int] = None


DIRS = {"north": "N", "south": "S", "east": "E", "west": "W", "n": "N", "s": "S", "e": "E", "w": "W"}


def _neg(text: str, word_re: str) -> bool:
    return bool(re.search(rf"\b(no|without|don'?t need|do not need|skip|not)\b[\w\s]{{0,12}}?{word_re}", text))


def rule_parse(text: str) -> BriefFields:
    t = " " + text.lower().replace("×", "x").replace("₹", " rs ") + " "
    f = BriefFields()

    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:ft|feet|')?\s*(?:x|\*|by)\s*(\d+(?:\.\d+)?)\s*(ft|feet|foot|'|m|mtr|metre|meter|meters|metres)?\b", t)
    if m:
        a, b, unit = float(m.group(1)), float(m.group(2)), (m.group(3) or "")
        metric = unit.startswith("m") or (not unit and max(a, b) <= 25 and "m" in t[m.end():m.end() + 3])
        k = 1000 if metric else FT
        f.width_mm, f.depth_mm = int(round(a * k)), int(round(b * k))
    else:
        m = re.search(r"(\d{3,5})\s*(?:sq\.?\s*ft|sqft|square feet)\s*(?:plot|site)", t)
        if m:
            area = float(m.group(1))
            w = math.sqrt(area * 3 / 4)
            f.width_mm, f.depth_mm = int(round(w) * FT), int(round(area / round(w)) * FT)

    m = re.search(r"\b(north|south|east|west|[nsew])\s*-?\s*facing", t) or re.search(r"facing\s+(?:the\s+)?(north|south|east|west)\b", t)
    if m:
        f.facing = DIRS[m.group(1)]

    m = re.search(r"\b(\d)\s*-?\s*bhk", t) or re.search(r"\b(\d|one|two|three|four|five)\s*(?:bed ?rooms?|beds)\b", t)
    if m:
        words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
        g = m.group(1)
        f.bhk = int(words.get(g, g))

    m = re.search(r"\bg\s*\+\s*(\d)", t)
    if m:
        f.floors = int(m.group(1)) + 1
    elif re.search(r"\bduplex\b", t):
        f.floors = 2
    elif re.search(r"(single|one|1)\s*(floor|storey|story)|ground floor only|only ground", t):
        f.floors = 1
    else:
        m = re.search(r"\b(\d|two|three)\s*(floors|storeys|stories|storey|story)\b", t)
        if m:
            f.floors = {"two": 2, "three": 3}.get(m.group(1)) or int(m.group(1))

    m = re.search(r"(?:rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|l|cr|crores?)\b", t)
    if m:
        v = float(m.group(1))
        f.budget_inr = int(v * (1e7 if m.group(2).startswith("c") else 1e5))
    else:
        m = re.search(r"budget[^\d]{0,15}(\d{6,9})", t)
        if m:
            f.budget_inr = int(m.group(1))

    m = re.search(r"(\d+(?:\.\d+)?)\s*(m|mtr|metre|meter|ft|feet)\s*(?:wide\s*)?road", t)
    if m:
        v = float(m.group(1))
        f.road_width_mm = int(v * (1000 if m.group(2).startswith("m") else FT))
    if re.search(r"\bcorner\b", t):
        f.corner = True
    if re.search(r"bengaluru|bangalore|bbmp", t):
        f.city = "bengaluru"

    if re.search(r"pooja|puja|prayer|mandir", t):
        f.pooja = not _neg(t, r"(pooja|puja|prayer|mandir)")
    if re.search(r"parking|car\b|garage|carport", t):
        f.parking = not _neg(t, r"(parking|car|garage)")
    if re.search(r"study|home office|office room|work from home|wfh", t):
        f.study = not _neg(t, r"(study|office)")
    if re.search(r"rent(al)?\b|tenant|rent out|income", t):
        f.rental_unit = not _neg(t, r"(rent|rental|tenant)")
    if re.search(r"parents|elderly|grand(ma|pa|parents)|senior|old age", t):
        f.elderly = True

    if re.search(r"(no|without|don'?t (care|need|want)|not)\s*(about\s*)?vastu|vastu\s*not\s*(needed|required)", t):
        f.vastu = "none"
    elif re.search(r"strict(ly)?\s*vastu|vastu\s*(compliant|must|strict)|must follow vastu|100% vastu", t):
        f.vastu = "strict"
    elif "vastu" in t:
        f.vastu = "preferred"

    if re.search(r"premium|luxury|high[- ]end", t):
        f.finish_level = "premium"
    elif re.search(r"\b(basic|economy|low[- ]cost|cheap|affordable)\b", t):
        f.finish_level = "basic"
    elif re.search(r"\bstandard\b", t):
        f.finish_level = "standard"

    m = re.search(r"family of (\d+)|(\d+)\s*(members|people|persons)", t)
    if m:
        f.family_size = int(m.group(1) or m.group(2))
        if f.bhk is None:
            f.bhk = max(1, min(4, math.ceil(f.family_size / 2)))
    return f


SYSTEM = (
    "You extract house-building requirements from a homeowner's message in India. "
    "Return JSON only. Plot sizes like '30x40' are in feet unless metres are stated: convert to millimetres "
    "(1 ft = 304.8 mm). 'G+1' means 2 floors. 'Lakh' = 100000 INR, 'crore' = 10000000 INR. "
    "Facing is the road side: N, E, S or W. Leave a field null if the message does not say it."
)


def llm_parse(text: str) -> Optional[BriefFields]:
    out = chat_json(SYSTEM, text, BriefFields.model_json_schema())
    if not out:
        return None
    try:
        return BriefFields.model_validate(out)
    except Exception:
        return None


QUESTIONS = {
    "plot": {"field": "plot", "question": "What are the plot dimensions (width x depth)?", "options": ["20x30 ft", "30x40 ft", "30x50 ft", "40x60 ft"]},
    "facing": {"field": "facing", "question": "Which side does the road face?", "options": ["North", "East", "South", "West"]},
    "bhk": {"field": "bhk", "question": "How many bedrooms do you need?", "options": ["1 BHK", "2 BHK", "3 BHK", "4 BHK"]},
    "floors": {"field": "floors", "question": "How many floors?", "options": ["Ground only", "G+1", "G+2"]},
    "budget": {"field": "budget_inr", "question": "What is your construction budget?", "options": ["Rs 20 lakh", "Rs 30 lakh", "Rs 50 lakh", "Not sure"]},
    "elderly": {"field": "elderly", "question": "Will elderly family members live here (they get a ground-floor bedroom)?", "options": ["Yes", "No"]},
    "rental": {"field": "rental_unit", "question": "Do you want a separate rental unit (1BHK) on the ground floor?", "options": ["Yes", "No"]},
}


def parse_brief(text: str, base: Optional[dict] = None) -> dict:
    """Parse a brief. ``base`` holds fields already known (e.g. from the plot form)."""
    rules = rule_parse(text)
    llm = llm_parse(text)
    merged = {}
    source = "rules"
    for k in BriefFields.model_fields:
        v = None
        if llm is not None and getattr(llm, k) is not None:
            v, source = getattr(llm, k), "llm+rules"
        if v is None:
            v = getattr(rules, k)
        if v is None and base and base.get(k) is not None:
            v = base[k]
        merged[k] = v
    fields = BriefFields(**merged)
    missing, questions = [], []
    if not fields.width_mm or not fields.depth_mm:
        missing.append("plot")
    if not fields.facing:
        missing.append("facing")
    for key in ("bhk", "floors", "budget"):
        if getattr(fields, "budget_inr" if key == "budget" else key) is None:
            questions.append(QUESTIONS[key])
    if fields.elderly is None and (fields.floors or 1) > 1:
        questions.append(QUESTIONS["elderly"])
    if fields.rental_unit is None and (fields.floors or 1) > 1:
        questions.append(QUESTIONS["rental"])
    questions = [QUESTIONS[m] for m in missing] + questions
    return {"fields": fields.model_dump(), "missing": missing, "questions": questions, "source": source}


def fields_to_requirements(fields: dict) -> Requirements:
    f = BriefFields(**fields)
    if not f.width_mm or not f.depth_mm:
        raise ValueError("Plot dimensions are required")
    plot = Plot(width_mm=f.width_mm, depth_mm=f.depth_mm, facing=f.facing or "E",
                road_width_mm=f.road_width_mm or 9000, corner=bool(f.corner), city=f.city or "bengaluru")
    floors = f.floors or (1 if plot.area_m2 >= 140 and (f.bhk or 2) <= 2 else 2)
    return build_requirements(
        plot, bhk=f.bhk or 2, floors=floors, pooja=True if f.pooja is None else f.pooja,
        parking=True if f.parking is None else f.parking, study=bool(f.study), rental_unit=bool(f.rental_unit),
        elderly=bool(f.elderly), vastu=f.vastu or "preferred", budget_inr=f.budget_inr,
        finish_level=f.finish_level or "standard",
    )
