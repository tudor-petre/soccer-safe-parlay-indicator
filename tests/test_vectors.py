"""tests/vectors/pricing.json (SPEC 7.4): the Python side of the shared pricing vectors."""

import json
import runpy
from pathlib import Path

import pytest

from sspi import analytics as an

ROOT = Path(__file__).resolve().parents[1]
V = json.loads((ROOT / "tests/vectors/pricing.json").read_text())


def test_file_is_current():
    render = runpy.run_path(str(ROOT / "scripts/dev/vectors.py"))["render"]
    assert (ROOT / "tests/vectors/pricing.json").read_text() == render(), "run scripts/dev/vectors.py"


def test_functions_match_vectors():
    for c in V["polymarket_fee"]:
        assert an.polymarket_fee(c["ask"], c["theta"]) == pytest.approx(c["fee"], abs=1e-12)
    for c in V["kalshi_fee"]:
        assert an.kalshi_fee(c["ask"], c["multiplier"]) == pytest.approx(c["fee"], abs=1e-12)
    for c in V["cost"]:
        assert an.cost(c["venue"], c["ask"], c["coef"]) == pytest.approx(c["cost"], abs=1e-12)
    for c in V["edge"]:
        assert an.edge(c["p"], c["cost"]) == (None if c["edge"] is None else pytest.approx(c["edge"], abs=1e-12))
    for c in V["cheaper"]:
        assert an.cheaper(c["costs"], V["cheaper_tol"]) == c["cheaper"]


def test_vectors_hold_the_hand_worked_numbers():
    assert {"ask": 0.8, "theta": 0.11, "fee": pytest.approx(0.0176)} in V["polymarket_fee"]
    assert {"costs": {"polymarket": 0.8176, "kalshi": 0.8112}, "cheaper": ["kalshi"]} in V["cheaper"]
