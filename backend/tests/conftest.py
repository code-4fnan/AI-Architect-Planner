import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("LLM_DISABLED", "1")
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="ahp-test-"))

import pytest  # noqa: E402

from planner.layout.graph import build_requirements  # noqa: E402
from planner.schemas import Plot  # noqa: E402

FT = 304.8


@pytest.fixture(scope="session")
def plot_30x40():
    return Plot(width_mm=int(30 * FT), depth_mm=int(40 * FT), facing="E")


@pytest.fixture(scope="session")
def g1_3bhk(plot_30x40):
    return build_requirements(plot_30x40, bhk=3, floors=2, budget_inr=4_000_000)


@pytest.fixture(scope="session")
def g1_plans(g1_3bhk):
    from planner.pipeline import generate_plans
    return generate_plans(g1_3bhk, n=2, use_model=False)
