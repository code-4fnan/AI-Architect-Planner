"""Database tables (SQLAlchemy 2.0). SQLite by default; PostgreSQL via DATABASE_URL."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.config import DATABASE_URL


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str] = mapped_column(String(300))
    is_guest: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    city: Mapped[str] = mapped_column(String(50), default="bengaluru")
    plot_json: Mapped[dict] = mapped_column(JSON)
    brief_text: Mapped[str] = mapped_column(Text, default="")
    brief_fields: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class RequirementsRow(Base):
    __tablename__ = "requirements"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    json: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PlanRow(Base):
    __tablename__ = "plans"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    requirements_id: Mapped[int] = mapped_column(ForeignKey("requirements.id"))
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    parent_plan_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    root_plan_id: Mapped[str] = mapped_column(String(40), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="generated")  # generated | edit
    rank: Mapped[int] = mapped_column(Integer, default=0)
    overall: Mapped[float] = mapped_column(Float, default=0)
    plan_json: Mapped[dict] = mapped_column(JSON)
    scores_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BylawPack(Base):
    __tablename__ = "bylaw_packs"
    city: Mapped[str] = mapped_column(String(50), primary_key=True)
    version: Mapped[str] = mapped_column(String(40))
    yaml: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(String(300), default="")


class Rate(Base):
    __tablename__ = "rates"
    item: Mapped[str] = mapped_column(String(60), primary_key=True)
    finish_level: Mapped[str] = mapped_column(String(20), primary_key=True)
    unit: Mapped[str] = mapped_column(String(20))
    label: Mapped[str] = mapped_column(String(200), default="")
    rate_inr: Mapped[float] = mapped_column(Float)
    as_of: Mapped[str] = mapped_column(String(20))


class EditRow(Base):
    __tablename__ = "edits"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(40), index=True)
    new_plan_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    instruction: Mapped[str] = mapped_column(Text, default="")
    constraint_diff: Mapped[list] = mapped_column(JSON, default=list)
    log: Mapped[list] = mapped_column(JSON, default=list)
    source: Mapped[str] = mapped_column(String(20), default="rules")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ShareLink(Base):
    __tablename__ = "share_links"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(40), index=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db():
    Base.metadata.create_all(engine)
    seed()


def seed():
    from pathlib import Path

    import yaml

    from planner.bylaws.engine import PACK_DIR
    from planner.cost.estimator import default_rates

    with SessionLocal() as s:
        for p in Path(PACK_DIR).glob("*.yaml"):
            data = yaml.safe_load(p.read_text())
            row = s.get(BylawPack, p.stem)
            if not row:
                s.add(BylawPack(city=p.stem, version=str(data.get("version", "")), yaml=p.read_text(),
                                source_url=data.get("source_url", "")))
        if not s.query(Rate).first():
            r = default_rates()
            for item, v in r["items"].items():
                for lvl in ("basic", "standard", "premium"):
                    s.add(Rate(item=item, finish_level=lvl, unit=v["unit"], label=v["label"], rate_inr=v[lvl], as_of=r["as_of"]))
        s.commit()


def rates_dict(s) -> dict:
    """Rate table in the estimator's format (DB values override the YAML defaults)."""
    from planner.cost.estimator import default_rates

    base = default_rates()
    items = {k: dict(v) for k, v in base["items"].items()}
    as_of = base["as_of"]
    for row in s.query(Rate).all():
        items.setdefault(row.item, {"unit": row.unit, "label": row.label})
        items[row.item][row.finish_level] = row.rate_inr
        as_of = max(as_of, row.as_of)
    return {**base, "items": items, "as_of": as_of}
