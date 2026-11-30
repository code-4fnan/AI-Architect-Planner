"""End-to-end planning pipeline: requirements -> envelope -> layouts -> checks -> ranked plans."""
from __future__ import annotations

import time
import uuid
from typing import Callable, Optional

from planner.bylaws.engine import check_requirements, compute_envelope
from planner.cost.estimator import estimate_cost
from planner.layout.openings import finish_floors
from planner.layout.voids import tidy_floors
from planner.layout.furniture import furnish_floors
from planner.layout.solver import InfeasibleError, key_positions, solve
from planner.schemas import Plan, Requirements
from planner.validate.checks import rank_plans, score_plan

Progress = Callable[[float, str], None]


def _noop(p: float, msg: str) -> None:
    pass


def _proposer_hints(req: Requirements, env, seed: int) -> Optional[dict]:
    try:
        from planner.layout.proposer import propose
    except Exception:
        return None
    try:
        return propose(req, env, seed=seed)
    except Exception:
        return None


def generate_plans(req: Requirements, n: int = 3, *, progress: Progress = _noop, time_limit: float | None = None,
                   use_model: bool = True, rates: dict | None = None, hints: dict | None = None,
                   base_seed: int = 0, anchor: dict | None = None) -> dict:
    t0 = time.time()
    progress(0.02, "Applying bylaws")
    env = compute_envelope(req.plot, req.floors)
    problems = check_requirements(req, env)
    blocking = [p for p in problems if "floors requested" in p or "too small" in p or "need at least" in p]
    if blocking:
        return {"envelope": env, "plans": [], "problems": problems, "seconds": round(time.time() - t0, 2)}

    if time_limit is None:
        n_rooms = len(req.rooms)
        time_limit = 5.0 if n_rooms <= 12 else 8.0 if n_rooms <= 18 else 12.0
    plans: list[Plan] = []
    forbid: list[dict] = []
    # quality over quantity: try a few more layouts than asked for and keep the best ones,
    # preferring plans with no design defects at all
    attempts, max_attempts = 0, (n + 3 if n > 1 else 1)
    failures: list[str] = []

    def clean_count():
        return sum(1 for p in plans if not p.scores.get("design_issues"))

    while attempts < max_attempts and (len(plans) < n or (clean_count() < n and attempts < n + 3)):
        seed = base_seed + attempts
        attempts += 1
        progress(0.05 + 0.85 * min(attempts, max_attempts) / max_attempts,
                 f"Designing layout {attempts + 1} of up to {max_attempts}, keeping the best {n}")
        h = hints if (hints and attempts == 1) else (_proposer_hints(req, env, seed) if use_model else None)
        try:
            res = solve(req, env, hints=h, forbid=forbid, seed=seed, time_limit=time_limit,
                        anchor=anchor)
        except InfeasibleError as e:
            failures.append(str(e))
            if not plans:
                break
            forbid = forbid[:-1]  # diversity too strict; loosen
            continue
        floors = furnish_floors(finish_floors(tidy_floors(res.floors, env), req, env.y0))
        plan = Plan(plan_id=f"p_{uuid.uuid4().hex[:8]}", floors=floors, envelope=env,
                    meta={"solver_status": res.status, "solve_seconds": res.seconds, "relaxed": res.relaxed,
                          "seed": seed, "used_model_hints": bool(h)})
        score_plan(plan, req, env)
        if not plan.checks["compliant"]:
            failures.append("; ".join(plan.checks["issues"][:3]))
            forbid.append(key_positions(res.floors, env))
            continue
        plan.cost = estimate_cost(plan, req, rates)
        plans.append(plan)
        forbid.append(key_positions(res.floors, env))
    progress(0.95, "Checking design quality and ranking")
    ranked = rank_plans(plans)[:n]
    progress(1.0, "Done")
    return {"envelope": env, "plans": ranked, "problems": problems + failures[:3] if not ranked else problems,
            "seconds": round(time.time() - t0, 2)}


def replan(req: Requirements, current: Plan | None, *, rates: dict | None = None, time_limit: float = 8.0,
           free: set[str] | None = None, swaps: list[tuple[str, str]] | None = None,
           progress: Progress = _noop) -> dict:
    """Re-solve after an edit.

    The current layout is both a hint and an anchor: rooms that were not edited
    are pulled towards where they are now, so the plan changes as little as
    possible. Rooms in ``free`` (the ones the edit touches) may move freely.
    """
    hints = anchor = None
    if current:
        from planner.layout.solver import G
        env = current.envelope
        hints = {r.id: ((r.x - env.x0) / G, (r.y - env.y0) / G, r.w / G, r.h / G) for r in current.all_rooms()}
        same_plot = current.envelope.plot == req.plot and len(current.floors) == req.floors
        if same_plot:
            free = free or set()
            floor_of = {r.id: r.floor for r in req.rooms}
            anchor = {rid: v for rid, v in hints.items()
                      if rid not in free and rid in floor_of
                      and next((g.floor for g in current.all_rooms() if g.id == rid), -1) == floor_of[rid]}
            # swaps: pull each room to the other's position (keeping its own size)
            for a, b in swaps or []:
                if a in hints and b in hints and floor_of.get(a) == floor_of.get(b):
                    ax, ay, aw, ah = hints[a]
                    bx, by, bw, bh = hints[b]
                    hints[a], hints[b] = (bx, by, aw, ah), (ax, ay, bw, bh)
                    anchor[a], anchor[b] = (bx, by, aw, ah, 3), (ax, ay, bw, bh, 3)  # stronger pull
    # 1. stay close to the current layout; 2. if that gives a poor or no plan, let the rooms move more
    tries = [("Re-planning around your change", time_limit, dict(hints=hints, anchor=anchor)),
             ("Letting nearby rooms move to fit it better", 5.0, dict(hints=hints, anchor=None)),
             ("Trying a fresh arrangement", 5.0, dict(hints=None, anchor=None, base_seed=7))]
    best, last = None, None
    for i, (msg, tl, kw) in enumerate(tries):
        progress(0.15 + 0.27 * i, msg)
        out = generate_plans(req, n=1, rates=rates, time_limit=tl, use_model=False, **kw)
        last = out
        if out["plans"]:
            p = out["plans"][0]
            key = (len(p.scores.get("design_issues") or []), -p.scores.get("overall", 0))
            if best is None or key < best[0]:
                best = (key, out)
            if not p.scores.get("design_issues"):
                break
    return best[1] if best else last
