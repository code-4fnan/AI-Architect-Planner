"""Graph featurisation shared by ML training (ml/) and inference (proposer.py)."""
from __future__ import annotations

import numpy as np

from planner.schemas import ROOM_TYPES

ZONES = ["N", "NE", "E", "SE", "S", "SW", "W", "NW", "C"]
FACINGS = ["N", "E", "S", "W"]
MAX_NODES = 24
N_FEAT = len(ROOM_TYPES) + 3 + 1 + 1 + 1 + len(ZONES) + 4 + len(FACINGS) + 1


def featurize(sample: dict):
    """sample: dict in the synthetic-data format (plot, env, floors, rooms, adjacency).

    Returns (X [N,F], A_adj [N,N], A_floor [N,N], mask [N], ids).
    """
    rooms = sample["rooms"][:MAX_NODES]
    ids = [r["id"] for r in rooms]
    n = len(rooms)
    X = np.zeros((MAX_NODES, N_FEAT), dtype=np.float32)
    p, e = sample["plot"], sample["env"]
    glob = [p["w"] / 15000, p["d"] / 25000, e["w"] / 15000, e["d"] / 25000]
    fac = [1.0 if p["facing"] == f else 0.0 for f in FACINGS]
    for i, r in enumerate(rooms):
        v = []
        v += [1.0 if r["type"] == t else 0.0 for t in ROOM_TYPES]
        v += [1.0 if r["floor"] == k else 0.0 for k in range(3)]
        v += [1.0 if r["unit"] == "rental" else 0.0]
        v += [r["min_area"] / 40.0]
        v += [1.0 if r.get("attached") else 0.0]
        v += [1.0 if r.get("zone") == z else 0.0 for z in ZONES]
        v += glob + fac + [sample["floors"] / 3]
        X[i] = v
    A1 = np.zeros((MAX_NODES, MAX_NODES), dtype=np.float32)
    A2 = np.zeros((MAX_NODES, MAX_NODES), dtype=np.float32)
    idx = {rid: i for i, rid in enumerate(ids)}
    for a, b in sample["adjacency"]:
        if a in idx and b in idx:
            A1[idx[a], idx[b]] = A1[idx[b], idx[a]] = 1
    for i, ri in enumerate(rooms):
        for j, rj in enumerate(rooms):
            if i != j and (ri["floor"] == rj["floor"] or "stair" in (ri["type"], rj["type"])):
                A2[i, j] = 1
    mask = np.zeros(MAX_NODES, dtype=np.float32)
    mask[:n] = 1
    return X, A1, A2, mask, ids


def target_array(sample: dict, ids: list[str]) -> np.ndarray:
    Y = np.zeros((MAX_NODES, 4), dtype=np.float32)
    for i, rid in enumerate(ids):
        Y[i] = sample["target"][rid]
    return Y


def requirements_to_sample(req, env) -> dict:
    return {
        "plot": {"w": req.plot.width_mm, "d": req.plot.depth_mm, "facing": req.plot.facing},
        "env": {"x0": env.x0, "y0": env.y0, "w": env.width, "d": env.depth},
        "floors": req.floors,
        "rooms": [{"id": r.id, "type": r.type, "floor": r.floor, "unit": r.unit, "min_area": r.min_area_m2,
                   "zone": r.zone, "attached": bool(r.attached_to)} for r in req.rooms],
        "adjacency": [list(p) for p in req.adjacency],
    }
