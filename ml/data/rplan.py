"""Convert the RPLAN dataset into the training format (optional pre-training).

RPLAN (~80k real floor plans) is free for research but must be requested from
its authors: http://staff.ustc.edu.cn/~fuxm/projects/DeepLayout/index.html
Each plan is a 256x256 PNG with 4 channels:
  0: boundary (exterior wall 127, front door 255), 1: room category,
  2: room instance index, 3: inside mask.
Categories (channel 1): 0 living, 1 master room, 2 kitchen, 3 bathroom,
4 dining, 5 child room, 6 study, 7 second room, 8 guest room, 9 balcony,
10 entrance, 11 storage, 12 wall-in, 13 external, 14 exterior wall,
15 front door, 16 interior wall, 17 interior door.

    python -m ml.data.rplan --src path/to/rplan/floorplan_dataset --out ml/data/rplan.jsonl --limit 20000

RPLAN has no scale; we assume the plan's inside area spans ``--metres`` along
its longer side (default 16 m), a typical apartment size in the dataset.
Plans are treated as single-floor, east-facing, with no Vastu zones.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

CAT_TO_TYPE = {0: "living", 1: "bedroom", 2: "kitchen", 3: "bath", 4: "dining", 5: "bedroom", 6: "study",
               7: "bedroom", 8: "bedroom", 9: None, 10: "foyer", 11: "utility"}
MIN_AREA = {"living": 12, "bedroom": 9.5, "kitchen": 5.5, "bath": 2.8, "dining": 6.5, "study": 7, "foyer": 3, "utility": 2.5}


def convert(img: np.ndarray, metres: float = 16.0) -> dict | None:
    inside = img[..., 3] > 0
    if inside.sum() < 100:
        return None
    ys, xs = np.where(inside)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    span = max(x1 - x0, y1 - y0)
    mm_per_px = metres * 1000 / span
    W, D = int((x1 - x0) * mm_per_px), int((y1 - y0) * mm_per_px)
    rooms, target = [], {}
    counts: dict[str, int] = {}
    for inst in np.unique(img[..., 2]):
        if inst == 0:
            continue
        m = img[..., 2] == inst
        cats = img[..., 1][m]
        cat = int(np.bincount(cats).argmax())
        typ = CAT_TO_TYPE.get(cat)
        if not typ:
            continue
        ry, rx = np.where(m)
        bx0, bx1, by0, by1 = rx.min(), rx.max() + 1, ry.min(), ry.max() + 1
        counts[typ] = counts.get(typ, 0) + 1
        rid = f"{typ}_{counts[typ]}" if counts[typ] > 1 or typ in ("bedroom", "bath") else typ
        area = (bx1 - bx0) * (by1 - by0) * mm_per_px ** 2 / 1e6
        rooms.append({"id": rid, "type": typ, "floor": 0, "unit": "owner",
                      "min_area": round(min(area, MIN_AREA[typ] * 1.5), 1), "zone": None, "attached": False})
        # image y grows downward; our y grows from the front (bottom) -> flip
        target[rid] = [(bx0 - x0) / (x1 - x0), (y1 - by1) / (y1 - y0), (bx1 - bx0) / (x1 - x0), (by1 - by0) / (y1 - y0)]
    if len(rooms) < 3:
        return None
    adjacency = []
    for i, a in enumerate(rooms):
        for b in rooms[i + 1:]:
            ta, tb = target[a["id"]], target[b["id"]]
            touch_x = abs(ta[0] + ta[2] - tb[0]) < 0.03 or abs(tb[0] + tb[2] - ta[0]) < 0.03
            touch_y = abs(ta[1] + ta[3] - tb[1]) < 0.03 or abs(tb[1] + tb[3] - ta[1]) < 0.03
            ov_y = min(ta[1] + ta[3], tb[1] + tb[3]) - max(ta[1], tb[1]) > 0.05
            ov_x = min(ta[0] + ta[2], tb[0] + tb[2]) - max(ta[0], tb[0]) > 0.05
            if (touch_x and ov_y) or (touch_y and ov_x):
                adjacency.append([a["id"], b["id"]])
    return {"plot": {"w": W, "d": D, "facing": "E"}, "env": {"x0": 0, "y0": 0, "w": W, "d": D}, "floors": 1,
            "rooms": rooms, "adjacency": adjacency, "target": target, "source": "rplan"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", default="ml/data/rplan.jsonl")
    ap.add_argument("--limit", type=int, default=20000)
    ap.add_argument("--metres", type=float, default=16.0)
    a = ap.parse_args()
    from PIL import Image
    files = sorted(Path(a.src).glob("*.png"))[: a.limit]
    ok = 0
    with open(a.out, "w") as f:
        for p in files:
            s = convert(np.array(Image.open(p)), a.metres)
            if s:
                f.write(json.dumps(s) + "\n")
                ok += 1
    print(f"converted {ok}/{len(files)} plans -> {a.out}")


if __name__ == "__main__":
    main()
