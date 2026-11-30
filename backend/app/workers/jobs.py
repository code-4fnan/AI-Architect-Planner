"""Background jobs with progress (in-process thread pool).

Plan generation takes seconds, so it runs as a job: the API returns a job id,
the client polls GET /jobs/{id} or listens on the WebSocket stream. A thread
pool needs no extra services (Redis/Celery), which keeps hosting free; the
interface is the same, so a Celery backend can be swapped in later.
"""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from app.config import JOB_WORKERS


class JobManager:
    def __init__(self, workers: int = JOB_WORKERS):
        self.pool = ThreadPoolExecutor(max_workers=workers)
        self.jobs: dict[str, dict] = {}
        self.lock = threading.Lock()

    def submit(self, kind: str, owner_id: int, fn: Callable[[Callable[[float, str], None]], Any]) -> str:
        jid = uuid.uuid4().hex[:12]
        with self.lock:
            self.jobs[jid] = {"id": jid, "kind": kind, "owner_id": owner_id, "status": "queued", "progress": 0.0,
                              "message": "Queued", "result": None, "error": None, "created": time.time()}

        def progress(p: float, msg: str):
            with self.lock:
                self.jobs[jid].update(progress=round(float(p), 3), message=msg)

        def run():
            with self.lock:
                self.jobs[jid]["status"] = "running"
            try:
                res = fn(progress)
                with self.lock:
                    self.jobs[jid].update(status="done", progress=1.0, message="Done", result=res)
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                with self.lock:
                    self.jobs[jid].update(status="error", error=str(e), message="Failed")

        self.pool.submit(run)
        self._gc()
        return jid

    def get(self, jid: str) -> dict | None:
        with self.lock:
            j = self.jobs.get(jid)
            return dict(j) if j else None

    def _gc(self, max_age: float = 3600):
        cutoff = time.time() - max_age
        with self.lock:
            for k in [k for k, v in self.jobs.items() if v["created"] < cutoff and v["status"] in ("done", "error")]:
                del self.jobs[k]


jobs = JobManager()
