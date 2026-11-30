"""Layout proposal model: a small relational graph neural network (pure PyTorch).

Nodes are rooms; two edge types: required adjacency and same-floor. The model
predicts a normalised box (x, y, w, h) per room inside the buildable envelope.
Its proposals are used as *hints* for the CP-SAT solver, which then makes the
layout exactly valid. Dense batched implementation (<= 24 rooms per house), so
no PyTorch Geometric dependency is needed.
"""
from __future__ import annotations

import torch
from torch import nn


class RGLayer(nn.Module):
    def __init__(self, d: int):
        super().__init__()
        self.self_lin = nn.Linear(d, d)
        self.adj_lin = nn.Linear(d, d, bias=False)
        self.floor_lin = nn.Linear(d, d, bias=False)
        self.norm = nn.LayerNorm(d)

    def forward(self, h, A1, A2, mask):
        def agg(A):
            deg = A.sum(-1, keepdim=True).clamp(min=1)
            return (A @ h) / deg
        out = self.self_lin(h) + self.adj_lin(agg(A1)) + self.floor_lin(agg(A2))
        out = torch.relu(self.norm(out)) * mask.unsqueeze(-1)
        return h + out


class LayoutGNN(nn.Module):
    def __init__(self, n_feat: int, hidden: int = 128, layers: int = 4):
        super().__init__()
        self.inp = nn.Linear(n_feat, hidden)
        self.layers = nn.ModuleList([RGLayer(hidden) for _ in range(layers)])
        self.head = nn.Sequential(nn.Linear(hidden * 2, hidden), nn.ReLU(), nn.Linear(hidden, 4))

    def forward(self, X, A1, A2, mask):
        h = torch.relu(self.inp(X)) * mask.unsqueeze(-1)
        for layer in self.layers:
            h = layer(h, A1, A2, mask)
        pooled = (h * mask.unsqueeze(-1)).sum(1, keepdim=True) / mask.sum(1, keepdim=True).unsqueeze(-1).clamp(min=1)
        h = torch.cat([h, pooled.expand_as(h)], -1)
        return torch.sigmoid(self.head(h))


def overlap_penalty(pred, A2, mask):
    """Soft total pairwise overlap area between rooms on the same floor."""
    x, y, w, h = pred.unbind(-1)
    x2, y2 = x + w, y + h
    ox = (torch.minimum(x2.unsqueeze(2), x2.unsqueeze(1)) - torch.maximum(x.unsqueeze(2), x.unsqueeze(1))).clamp(min=0)
    oy = (torch.minimum(y2.unsqueeze(2), y2.unsqueeze(1)) - torch.maximum(y.unsqueeze(2), y.unsqueeze(1))).clamp(min=0)
    m = mask.unsqueeze(2) * mask.unsqueeze(1) * A2
    return (ox * oy * m).sum((1, 2)) / 2


def bounds_penalty(pred, mask):
    x, y, w, h = pred.unbind(-1)
    out = (x + w - 1).clamp(min=0) + (y + h - 1).clamp(min=0)
    return (out * mask).sum(1)
