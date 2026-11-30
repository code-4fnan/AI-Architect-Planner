"""Inference wrapper for the trained layout GNN; returns solver hints."""
from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

from planner.layout.features import featurize, requirements_to_sample
from planner.layout.solver import G

ROOT = Path(__file__).resolve().parents[3]
MODEL_PATH = Path(os.getenv("PROPOSER_MODEL", ROOT / "ml" / "models" / "proposer.pt"))


@lru_cache(maxsize=1)
def _load():
    import torch
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from ml.models.gnn import LayoutGNN
    if not MODEL_PATH.exists():
        return None
    ck = torch.load(MODEL_PATH, map_location="cpu", weights_only=False)
    m = LayoutGNN(ck["n_feat"], hidden=ck["hidden"])
    m.load_state_dict(ck["state"])
    m.eval()
    return m


def model_available() -> bool:
    try:
        return _load() is not None
    except Exception:
        return False


def propose(req, env, seed: int = 0, noise: float = 0.04) -> dict | None:
    """Room id -> (x, y, w, h) in solver grid cells, or None if no model."""
    import torch
    model = _load()
    if model is None:
        return None
    X, A1, A2, M, ids = featurize(requirements_to_sample(req, env))
    with torch.no_grad():
        p = model(*(torch.tensor(v[None]) for v in (X, A1, A2, M)))[0].numpy()
    rng = np.random.default_rng(seed)
    if seed:
        p = np.clip(p + rng.normal(0, noise, p.shape), 0, 1)
    BW, BD = env.width / G, env.depth / G
    return {rid: (p[i, 0] * BW, p[i, 1] * BD, max(1, p[i, 2] * BW), max(1, p[i, 3] * BD)) for i, rid in enumerate(ids)}
