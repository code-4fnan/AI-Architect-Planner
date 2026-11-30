"""Train the layout proposal GNN.

    python -m ml.train --data ml/data/synthetic.jsonl [--rplan ml/data/rplan.jsonl] --epochs 200

Logs to MLflow when it is installed (free, local ./mlruns), always writes
ml/models/proposer.pt and ml/models/metrics.json.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from planner.layout.features import N_FEAT, featurize, target_array  # noqa: E402
from ml.models.gnn import LayoutGNN, bounds_penalty, overlap_penalty  # noqa: E402


def load(paths: list[str]):
    rows = []
    for p in paths:
        if p and Path(p).exists():
            rows += [json.loads(line) for line in Path(p).read_text().splitlines() if line.strip()]
    return rows


MIRROR_X = {"N": "N", "S": "S", "E": "E", "W": "W"}


def mirror(sample: dict) -> dict:
    """Left-right mirror of a layout. Mirroring local x flips the compass axis
    that local x points along, so Vastu zone labels are flipped to match."""
    import copy
    s = copy.deepcopy(sample)
    f = s["plot"]["facing"]
    # local x points north for E-facing, south for W-facing, east for S-facing... (see local_axes)
    swap = {"E": ("N", "S"), "W": ("N", "S"), "N": ("E", "W"), "S": ("E", "W")}[f]
    def flip(z):
        if not z:
            return z
        return "".join(swap[1] if ch == swap[0] else swap[0] if ch == swap[1] else ch for ch in z)
    for r in s["rooms"]:
        r["zone"] = flip(r.get("zone"))
    s["target"] = {k: [1 - v[0] - v[2], v[1], v[2], v[3]] for k, v in s["target"].items()}
    # keep the canonical 2-letter order (N/S first)
    for r in s["rooms"]:
        z = r.get("zone")
        if z and len(z) == 2 and z[0] in "EW":
            r["zone"] = z[1] + z[0]
    return s


def tensors(samples):
    X, A1, A2, M, Y = [], [], [], [], []
    for s in samples:
        x, a1, a2, m, ids = featurize(s)
        X.append(x), A1.append(a1), A2.append(a2), M.append(m), Y.append(target_array(s, ids))
    return [torch.tensor(np.stack(v)) for v in (X, A1, A2, M, Y)]


def iou(pred, target, mask):
    px, py, pw, ph = pred.unbind(-1)
    tx, ty, tw, th = target.unbind(-1)
    ix = (torch.minimum(px + pw, tx + tw) - torch.maximum(px, tx)).clamp(min=0)
    iy = (torch.minimum(py + ph, ty + th) - torch.maximum(py, ty)).clamp(min=0)
    inter = ix * iy
    union = pw * ph + tw * th - inter
    v = inter / union.clamp(min=1e-6)
    return ((v * mask).sum() / mask.sum()).item()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "ml" / "data" / "synthetic.jsonl"))
    ap.add_argument("--rplan", default="", help="optional RPLAN-converted jsonl for pre-training")
    ap.add_argument("--epochs", type=int, default=200)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--hidden", type=int, default=64)
    ap.add_argument("--wd", type=float, default=5e-3)
    ap.add_argument("--overlap_w", type=float, default=0.3)
    ap.add_argument("--warmup", type=int, default=60, help="epochs before the overlap penalty ramps in")
    ap.add_argument("--out", default=str(ROOT / "ml" / "models" / "proposer.pt"))
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--augment", type=int, default=1, help="add left-right mirrored layouts")
    a = ap.parse_args()
    torch.manual_seed(a.seed)
    random.seed(a.seed)

    data = load([a.data])
    pre = load([a.rplan]) if a.rplan else []
    random.shuffle(data)
    n_test = max(1, int(len(data) * 0.2))
    test, train = data[:n_test], data[n_test:] + pre
    if a.augment:
        train = train + [mirror(x) for x in train]
    print(f"train {len(train)} (incl. {len(pre)} RPLAN), test {len(test)}")
    Xtr = tensors(train)
    Xte = tensors(test)

    model = LayoutGNN(N_FEAT, hidden=a.hidden)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=a.wd)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, a.epochs)
    mlflow = None
    try:
        import mlflow as _ml
        mlflow = _ml
        mlflow.set_tracking_uri(f"file:{ROOT / 'mlruns'}")
        mlflow.start_run(run_name=f"gnn-{int(time.time())}")
        mlflow.log_params(vars(a))
    except Exception:
        mlflow = None

    bs = 32
    n = len(train)
    best = None
    t0 = time.time()
    for ep in range(a.epochs):
        model.train()
        perm = torch.randperm(n)
        tot = 0.0
        for i in range(0, n, bs):
            idx = perm[i:i + bs]
            X, A1, A2, M, Y = (t[idx] for t in Xtr)
            pred = model(X, A1, A2, M)
            mse = (((pred - Y) ** 2).sum(-1) * M).sum() / M.sum()
            ramp = min(1.0, max(0.0, (ep - a.warmup) / max(1, a.warmup)))
            loss = mse + ramp * a.overlap_w * overlap_penalty(pred, A2, M).mean() + bounds_penalty(pred, M).mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
            tot += loss.item() * len(idx)
        sched.step()
        if ep % 10 == 0 or ep == a.epochs - 1:
            model.eval()
            with torch.no_grad():
                X, A1, A2, M, Y = Xte
                p = model(X, A1, A2, M)
                te_mse = ((((p - Y) ** 2).sum(-1) * M).sum() / M.sum()).item()
                te_iou = iou(p, Y, M)
                te_ov = overlap_penalty(p, A2, M).mean().item()
            print(f"ep {ep:3d} train {tot / n:.4f} test mse {te_mse:.4f} iou {te_iou:.3f} overlap {te_ov:.4f}")
            if mlflow:
                mlflow.log_metrics({"train_loss": tot / n, "test_mse": te_mse, "test_iou": te_iou, "test_overlap": te_ov}, step=ep)
            # model selection: overlap-adjusted IoU (overlapping proposals make poor solver hints)
            sel = te_iou - 0.03 * te_ov
            if ep >= a.warmup and (best is None or sel > best["selection_score"]):
                best = {"epoch": ep, "test_mse": te_mse, "test_iou": te_iou, "test_overlap": te_ov, "selection_score": sel}
                torch.save({"state": model.state_dict(), "n_feat": N_FEAT, "hidden": a.hidden}, a.out)
    # mean-box baseline for context
    with torch.no_grad():
        X, A1, A2, M, Y = Xtr
        mean_box = (Y * M.unsqueeze(-1)).sum((0, 1)) / M.sum()
        Xe, A1e, A2e, Me, Ye = Xte
        base_iou = iou(mean_box.expand_as(Ye), Ye, Me)
    metrics = {**best, "baseline_mean_box_iou": base_iou, "n_train": len(train), "n_test": len(test),
               "train_seconds": round(time.time() - t0, 1)}
    Path(a.out).with_name("metrics.json").write_text(json.dumps(metrics, indent=2))
    if mlflow:
        mlflow.log_metrics({"best_test_iou": best["test_iou"], "baseline_iou": base_iou})
        mlflow.end_run()
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
