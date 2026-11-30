"""FastAPI entry point.  Run:  uvicorn app.main:app --reload  (from backend/)"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.config import CORS_ORIGINS
from app.db.models import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="AI House Planner API", version="1.0.0", lifespan=lifespan,
              description="Draft, bylaw-aware house plans from a plot and a brief. Drafts only: "
                          "a licensed architect must review any plan used for construction or approval.")
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(router)


@app.get("/health")
def health():
    return {"ok": True}
