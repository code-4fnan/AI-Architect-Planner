"""Settings from environment variables (all optional, sensible free defaults)."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("DATA_DIR", BASE / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'app.db'}")  # or postgresql+psycopg://...
STORAGE_DIR = Path(os.getenv("STORAGE_DIR", DATA_DIR / "files"))
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

_secret_file = DATA_DIR / ".secret_key"
if os.getenv("SECRET_KEY"):
    SECRET_KEY = os.environ["SECRET_KEY"]
else:
    if not _secret_file.exists():
        _secret_file.write_text(secrets.token_urlsafe(48))
    SECRET_KEY = _secret_file.read_text().strip()

TOKEN_DAYS = int(os.getenv("TOKEN_DAYS", "30"))
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()]
JOB_WORKERS = int(os.getenv("JOB_WORKERS", "2"))
PLANS_PER_RUN = int(os.getenv("PLANS_PER_RUN", "5"))
PUBLIC_URL = os.getenv("PUBLIC_URL", "http://localhost:3000")
