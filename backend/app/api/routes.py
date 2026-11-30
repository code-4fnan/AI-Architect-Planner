"""REST + WebSocket API."""
from __future__ import annotations

import asyncio
import secrets
import uuid
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from pydantic import BaseModel, EmailStr, Field

from app.auth import current_user, hash_password, make_token, verify_password
from app.config import PLANS_PER_RUN, PUBLIC_URL
from app.db.models import (
    BylawPack, EditRow, PlanRow, Project, Rate, RequirementsRow, SessionLocal, ShareLink, User, rates_dict,
)
from app.workers.jobs import jobs
from planner.agent.edit import EditOp, apply_ops, parse_edit, swap_pairs, touched_rooms
from planner.agent.llm import llm_available
from planner.agent.requirements import BriefFields, fields_to_requirements, parse_brief
from planner.agent.sketch import read_sketch
from planner.bylaws.engine import available_cities, check_requirements, compute_envelope
from planner.cost.estimator import estimate_cost
from planner.pipeline import generate_plans, replan
from planner.render.exporters import floor_svg, plan_dxf, plan_glb, plan_pdf
from planner.schemas import Plan, Plot, Requirements

router = APIRouter()


# ------------------------------------------------------------------ helpers
def _project(s, pid: int, user: User) -> Project:
    p = s.get(Project, pid)
    if not p or p.user_id != user.id:
        raise HTTPException(404, "Project not found")
    return p


def _plan_row(s, plan_id: str, user: User | None) -> PlanRow:
    row = s.get(PlanRow, plan_id)
    if not row:
        raise HTTPException(404, "Plan not found")
    if user is not None:
        _project(s, row.project_id, user)
    return row


def _latest_req(s, pid: int) -> Optional[RequirementsRow]:
    return s.query(RequirementsRow).filter_by(project_id=pid).order_by(RequirementsRow.version.desc()).first()


def _save_req(s, pid: int, req: Requirements) -> RequirementsRow:
    last = _latest_req(s, pid)
    row = RequirementsRow(project_id=pid, version=(last.version + 1) if last else 1, json=req.model_dump(mode="json"))
    s.add(row)
    s.flush()
    return row


def _summary(row: PlanRow) -> dict:
    p = row.plan_json
    sc = {k: v for k, v in (row.scores_json or {}).items() if k not in ("notes",)}
    cost = p.get("cost") or {}
    return {"id": row.id, "project_id": row.project_id, "run_id": row.run_id, "rank": row.rank, "version": row.version,
            "kind": row.kind, "parent_plan_id": row.parent_plan_id, "root_plan_id": row.root_plan_id,
            "overall": row.overall, "scores": sc, "cost_total_inr": cost.get("total_inr"),
            "floors": len(p.get("floors", [])), "created_at": row.created_at.isoformat()}


def _project_out(p: Project, s) -> dict:
    n_plans = s.query(PlanRow).filter_by(project_id=p.id).count()
    req = _latest_req(s, p.id)
    return {"id": p.id, "title": p.title, "city": p.city, "plot": p.plot_json, "brief_text": p.brief_text,
            "brief_fields": p.brief_fields, "plans": n_plans, "has_requirements": bool(req),
            "created_at": p.created_at.isoformat(), "updated_at": p.updated_at.isoformat()}


# ------------------------------------------------------------------ auth
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6)
    name: str = ""


class LoginIn(BaseModel):
    email: EmailStr
    password: str


@router.post("/auth/register")
def register(body: RegisterIn):
    with SessionLocal() as s:
        if s.query(User).filter_by(email=body.email.lower()).first():
            raise HTTPException(400, "Email already registered")
        u = User(email=body.email.lower(), name=body.name, password_hash=hash_password(body.password))
        s.add(u)
        s.commit()
        return {"token": make_token(u), "user": {"id": u.id, "email": u.email, "name": u.name, "is_guest": False}}


@router.post("/auth/login")
def login(body: LoginIn):
    with SessionLocal() as s:
        u = s.query(User).filter_by(email=body.email.lower()).first()
        if not u or not verify_password(body.password, u.password_hash):
            raise HTTPException(401, "Wrong email or password")
        return {"token": make_token(u), "user": {"id": u.id, "email": u.email, "name": u.name, "is_guest": u.is_guest}}


@router.post("/auth/guest")
def guest():
    with SessionLocal() as s:
        u = User(email=f"guest-{uuid.uuid4().hex[:10]}@guest.local", name="Guest",
                 password_hash=hash_password(secrets.token_urlsafe(16)), is_guest=True)
        s.add(u)
        s.commit()
        return {"token": make_token(u), "user": {"id": u.id, "email": u.email, "name": u.name, "is_guest": True}}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "email": user.email, "name": user.name, "is_guest": user.is_guest}


# ------------------------------------------------------------------ meta
@router.get("/meta")
def meta():
    from planner.layout.proposer import model_available
    return {"cities": available_cities(), "llm": llm_available(), "ml_model": model_available(),
            "plans_per_run": PLANS_PER_RUN}


@router.get("/bylaws/{city}")
def bylaws(city: str):
    with SessionLocal() as s:
        row = s.get(BylawPack, city)
        if not row:
            raise HTTPException(404, "Unknown city")
        return {"city": row.city, "version": row.version, "source_url": row.source_url, "yaml": row.yaml}


# ------------------------------------------------------------------ projects
class PlotIn(BaseModel):
    width_mm: int
    depth_mm: int
    facing: str = "E"
    road_width_mm: int = 9000
    corner: bool = False
    city: str = "bengaluru"


class ProjectIn(BaseModel):
    title: str = "My house"
    plot: Optional[PlotIn] = None


@router.post("/projects")
def create_project(body: ProjectIn, user: User = Depends(current_user)):
    plot = body.plot.model_dump() if body.plot else {}
    if plot:
        Plot(**plot)  # validate
    with SessionLocal() as s:
        p = Project(user_id=user.id, title=body.title, city=(plot or {}).get("city", "bengaluru"), plot_json=plot,
                    brief_fields={k: v for k, v in plot.items() if k in BriefFields.model_fields} if plot else {})
        s.add(p)
        s.commit()
        return _project_out(p, s)


@router.get("/projects")
def list_projects(user: User = Depends(current_user)):
    with SessionLocal() as s:
        rows = s.query(Project).filter_by(user_id=user.id).order_by(Project.updated_at.desc()).all()
        return [_project_out(p, s) for p in rows]


@router.get("/projects/{pid}")
def get_project(pid: int, user: User = Depends(current_user)):
    with SessionLocal() as s:
        return _project_out(_project(s, pid, user), s)


@router.patch("/projects/{pid}")
def update_project(pid: int, body: ProjectIn, user: User = Depends(current_user)):
    with SessionLocal() as s:
        p = _project(s, pid, user)
        p.title = body.title or p.title
        if body.plot:
            Plot(**body.plot.model_dump())
            p.plot_json = body.plot.model_dump()
            p.city = body.plot.city
            p.brief_fields = {**(p.brief_fields or {}), **{k: v for k, v in p.plot_json.items() if k in BriefFields.model_fields}}
        s.commit()
        return _project_out(p, s)


@router.delete("/projects/{pid}")
def delete_project(pid: int, user: User = Depends(current_user)):
    with SessionLocal() as s:
        p = _project(s, pid, user)
        for row in s.query(PlanRow).filter_by(project_id=pid).all():
            s.query(ShareLink).filter_by(plan_id=row.id).delete()
            s.query(EditRow).filter_by(plan_id=row.id).delete()
            s.delete(row)
        s.query(RequirementsRow).filter_by(project_id=pid).delete()
        s.delete(p)
        s.commit()
    return {"ok": True}


class BriefIn(BaseModel):
    text: str


@router.post("/projects/{pid}/brief")
def brief(pid: int, body: BriefIn, user: User = Depends(current_user)):
    with SessionLocal() as s:
        p = _project(s, pid, user)
        base = {**(p.plot_json or {}), **(p.brief_fields or {})}
        res = parse_brief(body.text, base=base)
        p.brief_text = body.text
        p.brief_fields = res["fields"]
        if res["fields"].get("width_mm") and res["fields"].get("depth_mm"):
            f = res["fields"]
            p.plot_json = {"width_mm": f["width_mm"], "depth_mm": f["depth_mm"], "facing": f.get("facing") or "E",
                           "road_width_mm": f.get("road_width_mm") or 9000, "corner": bool(f.get("corner")),
                           "city": f.get("city") or "bengaluru"}
        s.commit()
        return res


@router.post("/projects/{pid}/sketch")
async def sketch(pid: int, file: UploadFile = File(...), user: User = Depends(current_user)):
    data = await file.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "File too large (max 15 MB)")
    res = await asyncio.to_thread(read_sketch, data, file.filename or "")
    if res.get("width_mm"):
        with SessionLocal() as s:
            p = _project(s, pid, user)
            bf = dict(p.brief_fields or {})
            for k in ("width_mm", "depth_mm", "facing", "road_width_mm", "corner"):
                if res.get(k):
                    bf[k] = res[k]
            p.brief_fields = bf
            p.plot_json = {**(p.plot_json or {}), **{k: res[k] for k in ("width_mm", "depth_mm", "facing", "road_width_mm") if res.get(k)}}
            p.plot_json.setdefault("facing", "E")
            p.plot_json.setdefault("road_width_mm", 9000)
            p.plot_json.setdefault("city", "bengaluru")
            s.commit()
    return res


class RequirementsIn(BaseModel):
    fields: Optional[dict] = None
    requirements: Optional[dict] = None


@router.put("/projects/{pid}/requirements")
def put_requirements(pid: int, body: RequirementsIn, user: User = Depends(current_user)):
    with SessionLocal() as s:
        p = _project(s, pid, user)
        try:
            if body.requirements:
                req = Requirements.model_validate(body.requirements)
            else:
                fields = {**(p.brief_fields or {}), **(body.fields or {})}
                req = fields_to_requirements(fields)
                p.brief_fields = fields
        except Exception as e:  # noqa: BLE001
            raise HTTPException(422, f"Invalid requirements: {e}")
        row = _save_req(s, pid, req)
        p.plot_json = req.plot.model_dump()
        s.commit()
        env = compute_envelope(req.plot, req.floors)
        return {"version": row.version, "requirements": req.model_dump(mode="json"),
                "envelope": env.model_dump(mode="json"), "problems": check_requirements(req, env)}


@router.get("/projects/{pid}/requirements")
def get_requirements(pid: int, user: User = Depends(current_user)):
    with SessionLocal() as s:
        _project(s, pid, user)
        row = _latest_req(s, pid)
        if not row:
            raise HTTPException(404, "No requirements yet")
        req = Requirements.model_validate(row.json)
        env = compute_envelope(req.plot, req.floors)
        return {"version": row.version, "requirements": row.json, "envelope": env.model_dump(mode="json"),
                "problems": check_requirements(req, env)}


@router.get("/projects/{pid}/envelope")
def get_envelope(pid: int, user: User = Depends(current_user)):
    with SessionLocal() as s:
        p = _project(s, pid, user)
        row = _latest_req(s, pid)
        if row:
            req = Requirements.model_validate(row.json)
            env = compute_envelope(req.plot, req.floors)
        elif p.plot_json:
            env = compute_envelope(Plot(**p.plot_json), 1)
        else:
            raise HTTPException(400, "Enter plot details first")
        return env.model_dump(mode="json")


# ------------------------------------------------------------------ generation jobs
class GenerateIn(BaseModel):
    n: int = Field(default=PLANS_PER_RUN, ge=1, le=8)


def _store_plans(pid: int, req_row_id: int, plans: list[Plan], *, kind="generated", parent: PlanRow | None = None) -> list[str]:
    run_id = uuid.uuid4().hex[:10]
    ids = []
    with SessionLocal() as s:
        for i, pl in enumerate(plans):
            row = PlanRow(id=pl.plan_id, project_id=pid, requirements_id=req_row_id, run_id=run_id,
                          version=(parent.version + 1) if parent else 1, parent_plan_id=parent.id if parent else None,
                          root_plan_id=parent.root_plan_id if parent else pl.plan_id, kind=kind, rank=i + 1,
                          overall=pl.scores.get("overall", 0), plan_json=pl.model_dump(mode="json"), scores_json=pl.scores)
            s.add(row)
            ids.append(pl.plan_id)
        p = s.get(Project, pid)
        p.updated_at = p.updated_at  # touch
        s.commit()
    return ids


@router.post("/projects/{pid}/generate")
def generate(pid: int, body: GenerateIn = GenerateIn(), user: User = Depends(current_user)):
    with SessionLocal() as s:
        _project(s, pid, user)
        row = _latest_req(s, pid)
        if not row:
            raise HTTPException(400, "Save requirements first")
        req = Requirements.model_validate(row.json)
        rates = rates_dict(s)
        req_id = row.id

    def work(progress):
        out = generate_plans(req, n=body.n, progress=progress, rates=rates)
        ids = _store_plans(pid, req_id, out["plans"])
        return {"plan_ids": ids, "problems": out["problems"], "seconds": out["seconds"]}

    return {"job_id": jobs.submit("generate", user.id, work)}


@router.get("/jobs/{jid}")
def job_status(jid: str, user: User = Depends(current_user)):
    j = jobs.get(jid)
    if not j or j["owner_id"] != user.id:
        raise HTTPException(404, "Job not found")
    return {k: v for k, v in j.items() if k != "owner_id"}


@router.websocket("/jobs/{jid}/stream")
async def job_stream(ws: WebSocket, jid: str):
    await ws.accept()
    try:
        last = None
        while True:
            j = jobs.get(jid)
            if not j:
                await ws.send_json({"status": "error", "error": "Job not found"})
                break
            view = {k: v for k, v in j.items() if k not in ("owner_id", "result")}
            if view != last:
                await ws.send_json(view)
                last = view
            if j["status"] in ("done", "error"):
                break
            await asyncio.sleep(0.4)
    except WebSocketDisconnect:
        return
    await ws.close()


# ------------------------------------------------------------------ plans
@router.get("/projects/{pid}/plans")
def list_plans(pid: int, all_versions: bool = False, user: User = Depends(current_user)):
    with SessionLocal() as s:
        _project(s, pid, user)
        q = s.query(PlanRow).filter_by(project_id=pid).order_by(PlanRow.created_at.desc())
        rows = q.all()
        if not all_versions and rows:
            latest_run = next((r.run_id for r in rows if r.kind == "generated"), rows[0].run_id)
            rows = sorted([r for r in rows if r.run_id == latest_run], key=lambda r: r.rank)
        return [_summary(r) for r in rows]


def _plan_out(s, row: PlanRow) -> dict:
    req_row = s.get(RequirementsRow, row.requirements_id)
    return {"summary": _summary(row), "plan": row.plan_json, "requirements": req_row.json if req_row else None}


@router.get("/plans/{plan_id}")
def get_plan(plan_id: str, user: User = Depends(current_user)):
    with SessionLocal() as s:
        return _plan_out(s, _plan_row(s, plan_id, user))


@router.get("/plans/{plan_id}/versions")
def plan_versions(plan_id: str, user: User = Depends(current_user)):
    with SessionLocal() as s:
        row = _plan_row(s, plan_id, user)
        rows = s.query(PlanRow).filter_by(root_plan_id=row.root_plan_id).order_by(PlanRow.created_at).all()
        edits = {e.new_plan_id: e for e in s.query(EditRow).filter(EditRow.new_plan_id.in_([r.id for r in rows])).all()}
        out = []
        for r in rows:
            e = edits.get(r.id)
            out.append({**_summary(r), "instruction": e.instruction if e else None, "log": e.log if e else []})
        return out


class EditIn(BaseModel):
    instruction: Optional[str] = None
    ops: Optional[list[dict]] = None  # direct edits, e.g. [{"op":"fix_rect","room":"kitchen","rect":[x,y,w,h]}]


@router.post("/plans/{plan_id}/edit")
def edit_plan(plan_id: str, body: EditIn, user: User = Depends(current_user)):
    if not body.instruction and not body.ops:
        raise HTTPException(400, "Send an instruction or ops")
    with SessionLocal() as s:
        row = _plan_row(s, plan_id, user)
        req = Requirements.model_validate(s.get(RequirementsRow, row.requirements_id).json)
        plan = Plan.model_validate(row.plan_json)
        rates = rates_dict(s)
        pid = row.project_id
        parent = row
        if body.ops:
            try:
                ops, source = [EditOp.model_validate(o) for o in body.ops], "direct"
            except Exception as e:  # noqa: BLE001
                raise HTTPException(422, f"Bad ops: {e}")
        else:
            ops, source = parse_edit(body.instruction, req)
        if not ops:
            return {"job_id": None, "understood": False,
                    "message": "Sorry, I couldn't understand that edit. Try e.g. 'make the master bedroom bigger', "
                               "'move the kitchen to the south-east', 'two bedrooms on the ground floor', "
                               "'move the stairs outside', 'add a study'."}
        new_req, log = apply_ops(req, ops, plan)
        if new_req.model_dump() == req.model_dump():
            # understood, but nothing can change (e.g. it doesn't fit): explain instead of re-planning
            return {"job_id": None, "understood": True, "ops": [o.model_dump(exclude_none=True) for o in ops],
                    "log": log, "message": " ".join(log) or "That's already how the plan is.", "source": source}
        edit = EditRow(plan_id=plan_id, instruction=body.instruction or "direct edit",
                       constraint_diff=[o.model_dump(exclude_none=True) for o in ops], log=log, source=source)
        s.add(edit)
        s.commit()
        edit_id = edit.id

    def work(progress):
        nonlocal new_req
        progress(0.1, "Re-planning with your change")
        out = replan(new_req, plan, rates=rates, free=touched_rooms(ops), swaps=swap_pairs(ops), progress=progress)
        sized = [o for o in ops if o.op == "set_size" and o.room]
        if not out["plans"] and sized:
            # the exact size doesn't fit: offer the closest size that does
            for k in (0.9, 0.8, 0.7):
                progress(0.5, f"That size doesn't fit; trying {round(k * 100)}% of it")
                shrunk = [o.model_copy(update={"value": [v * k ** 0.5 for v in o.value]}) for o in sized]
                trial_req, trial_log = apply_ops(req, [o for o in ops if o not in sized] + shrunk, plan)
                out = replan(trial_req, plan, rates=rates, free=touched_rooms(ops), swaps=swap_pairs(ops), progress=progress)
                if out["plans"]:
                    new_req = trial_req
                    log.append(f"The exact size didn't fit with the other rooms, so this is the closest that does "
                               f"({round(k * 100)}% of the area you asked for)")
                    log.extend(trial_log)
                    break
        if not out["plans"]:
            return {"plan_id": None, "log": log, "problems": out["problems"] or ["No valid layout with this change"]}
        with SessionLocal() as s2:
            rrow = _save_req(s2, pid, new_req)
            s2.commit()
            rid = rrow.id
        new_id = _store_plans(pid, rid, out["plans"][:1], kind="edit", parent=parent)[0]
        with SessionLocal() as s2:
            e = s2.get(EditRow, edit_id)
            e.new_plan_id = new_id
            s2.commit()
        best = out["plans"][0]
        return {"plan_id": new_id, "log": log, "problems": [], "quality": best.scores.get("quality"),
                "design_issues": best.scores.get("design_issues") or []}

    return {"job_id": jobs.submit("edit", user.id, work), "understood": True, "ops": [o.model_dump(exclude_none=True) for o in ops],
            "log": log, "source": source}


@router.get("/plans/{plan_id}/cost")
def plan_cost(plan_id: str, finish: Optional[str] = Query(default=None, pattern="^(basic|standard|premium)$"),
              user: User = Depends(current_user)):
    with SessionLocal() as s:
        row = _plan_row(s, plan_id, user)
        req = Requirements.model_validate(s.get(RequirementsRow, row.requirements_id).json)
        plan = Plan.model_validate(row.plan_json)
        return estimate_cost(plan, req, rates_dict(s), finish=finish)


class BudgetOptionIn(BaseModel):
    action: str  # finish_level | scale_area | floors
    value: Any


@router.post("/plans/{plan_id}/budget-option")
def budget_option(plan_id: str, body: BudgetOptionIn, user: User = Depends(current_user)):
    with SessionLocal() as s:
        row = _plan_row(s, plan_id, user)
        req = Requirements.model_validate(s.get(RequirementsRow, row.requirements_id).json)
        plan = Plan.model_validate(row.plan_json)
        rates = rates_dict(s)
        pid, parent = row.project_id, row
    if body.action == "finish_level":
        ops = [EditOp(op="set", field="finish_level", value=body.value)]
    elif body.action == "scale_area":
        f = float(body.value)
        ops = [EditOp(op="scale_area", room=r.id, factor=f) for r in req.rooms if r.type not in ("stair", "parking")]
    elif body.action == "floors":
        ops = [EditOp(op="set", field="floors", value=int(body.value))]
    else:
        raise HTTPException(400, "Unknown action")
    new_req, log = apply_ops(req, ops, plan)

    def work(progress):
        if body.action == "finish_level":
            new_plan = plan.model_copy(deep=True)
            new_plan.plan_id = f"p_{uuid.uuid4().hex[:8]}"
            new_plan.cost = estimate_cost(new_plan, new_req, rates)
            plans = [new_plan]
        else:
            out = replan(new_req, None if body.action == "floors" else plan, rates=rates,
                         free={r.id for r in new_req.rooms})
            plans = out["plans"]
            if not plans:
                return {"plan_id": None, "problems": out["problems"]}
        with SessionLocal() as s2:
            rrow = _save_req(s2, pid, new_req)
            s2.commit()
            rid = rrow.id
        new_id = _store_plans(pid, rid, plans[:1], kind="edit", parent=parent)[0]
        with SessionLocal() as s2:
            s2.add(EditRow(plan_id=plan_id, new_plan_id=new_id, instruction=f"budget: {body.action}={body.value}",
                           constraint_diff=[o.model_dump(exclude_none=True) for o in ops], log=log, source="budget"))
            s2.commit()
        return {"plan_id": new_id, "log": log}

    return {"job_id": jobs.submit("budget", user.id, work)}


def _export(plan: Plan, fmt: str, floor: int, title: str) -> Response:
    fmt = fmt.lower()
    if fmt == "svg":
        floor = max(0, min(floor, len(plan.floors) - 1))
        return Response(floor_svg(plan, floor), media_type="image/svg+xml",
                        headers={"Content-Disposition": f'inline; filename="{title}-floor{floor}.svg"'})
    if fmt == "pdf":
        return Response(plan_pdf(plan), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{title}.pdf"'})
    if fmt == "dxf":
        return Response(plan_dxf(plan), media_type="application/dxf",
                        headers={"Content-Disposition": f'attachment; filename="{title}.dxf"'})
    if fmt in ("gltf", "glb"):
        return Response(plan_glb(plan), media_type="model/gltf-binary",
                        headers={"Content-Disposition": f'attachment; filename="{title}.glb"'})
    if fmt == "json":
        return Response(plan.model_dump_json(indent=2), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{title}.json"'})
    raise HTTPException(400, "format must be svg, pdf, dxf, gltf/glb or json")


@router.get("/plans/{plan_id}/export")
def export(plan_id: str, format: str = "svg", floor: int = 0, user: User = Depends(current_user)):
    with SessionLocal() as s:
        row = _plan_row(s, plan_id, user)
        plan = Plan.model_validate(row.plan_json)
    return _export(plan, format, floor, f"house-plan-{plan_id}")


@router.post("/plans/{plan_id}/share")
def share(plan_id: str, user: User = Depends(current_user)):
    with SessionLocal() as s:
        _plan_row(s, plan_id, user)
        link = s.query(ShareLink).filter_by(plan_id=plan_id, revoked=False).first()
        if not link:
            link = ShareLink(token=secrets.token_urlsafe(16), plan_id=plan_id)
            s.add(link)
            s.commit()
        return {"token": link.token, "url": f"{PUBLIC_URL}/share/{link.token}"}


@router.delete("/plans/{plan_id}/share")
def unshare(plan_id: str, user: User = Depends(current_user)):
    with SessionLocal() as s:
        _plan_row(s, plan_id, user)
        for link in s.query(ShareLink).filter_by(plan_id=plan_id).all():
            link.revoked = True
        s.commit()
    return {"ok": True}


def _shared(s, token: str) -> PlanRow:
    link = s.get(ShareLink, token)
    if not link or link.revoked:
        raise HTTPException(404, "This link is invalid or was revoked")
    return _plan_row(s, link.plan_id, None)


@router.get("/share/{token}")
def shared_plan(token: str):
    with SessionLocal() as s:
        row = _shared(s, token)
        proj = s.get(Project, row.project_id)
        return {**_plan_out(s, row), "project_title": proj.title if proj else ""}


@router.get("/share/{token}/export")
def shared_export(token: str, format: str = "svg", floor: int = 0):
    with SessionLocal() as s:
        row = _shared(s, token)
        plan = Plan.model_validate(row.plan_json)
    return _export(plan, format, floor, f"house-plan-{row.id}")


# ------------------------------------------------------------------ rates
@router.get("/rates")
def get_rates():
    with SessionLocal() as s:
        return rates_dict(s)


class RateIn(BaseModel):
    item: str
    finish_level: str = Field(pattern="^(basic|standard|premium)$")
    rate_inr: float = Field(gt=0)


@router.put("/rates")
def put_rates(body: list[RateIn], user: User = Depends(current_user)):
    from datetime import date
    with SessionLocal() as s:
        for r in body:
            row = s.get(Rate, (r.item, r.finish_level))
            if not row:
                raise HTTPException(404, f"Unknown rate item {r.item}")
            row.rate_inr = r.rate_inr
            row.as_of = date.today().strftime("%Y-%m")
        s.commit()
        return rates_dict(s)
