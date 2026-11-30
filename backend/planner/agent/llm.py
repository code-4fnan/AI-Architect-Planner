"""Zero-cost LLM access through a local Ollama server.

Ollama (https://ollama.com) runs open models such as Qwen 2.5 on your own
machine for free. If it isn't running, every agent falls back to a
rule-based parser, so the app always works.

Env vars:
  OLLAMA_URL           default http://localhost:11434
  OLLAMA_MODEL         default qwen2.5:7b-instruct   (text)
  OLLAMA_VISION_MODEL  default qwen2.5vl:7b          (plot sketch reading)
  LLM_DISABLED=1       force the rule-based fallback
"""
from __future__ import annotations

import base64
import json
import os
from typing import Optional

import httpx

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct")
VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "qwen2.5vl:7b")


def llm_available() -> bool:
    if os.getenv("LLM_DISABLED") == "1":
        return False
    try:
        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=1.5)
        return r.status_code == 200
    except Exception:
        return False


def chat_json(system: str, user: str, schema: dict, *, model: Optional[str] = None,
              images: Optional[list[bytes]] = None, retries: int = 2, timeout: float = 90) -> Optional[dict]:
    """Ask the local model for JSON matching ``schema``. Returns None if unavailable or invalid."""
    if not llm_available():
        return None
    msg = {"role": "user", "content": user}
    if images:
        msg["images"] = [base64.b64encode(b).decode() for b in images]
    body = {
        "model": model or MODEL,
        "messages": [{"role": "system", "content": system}, msg],
        "format": schema,
        "stream": False,
        "options": {"temperature": 0},
    }
    for _ in range(retries + 1):
        try:
            r = httpx.post(f"{OLLAMA_URL}/api/chat", json=body, timeout=timeout)
            r.raise_for_status()
            return json.loads(r.json()["message"]["content"])
        except Exception:
            continue
    return None
