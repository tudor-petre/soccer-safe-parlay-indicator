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


def test_leg_vectors_hand_worked():
    # Polymarket 0.80 + 0.11*0.8*0.2 = 0.8176; Kalshi 0.806 + 0.07*0.806*0.194 = 0.81694548 -> 0.816945: within 0.001, so
    # both are "cheapest" and the first contract in order (Polymarket) is chosen
    tie = V["legs"][-1]
    assert [c["cost"] for c in tie["priced"]] == [0.8176, 0.816945] and tie["best"] == 0
    assert tie["edge_adj"] == pytest.approx(0.9 - 0.8176)
    # SPEC 7.3 example: Polymarket 0.60 -> 0.6264 beats Kalshi 0.62 -> 0.636492; edge 0.75 - 0.6264
    first = V["legs"][0]
    assert first["best"] == 0 and first["edge_adj"] == 0.1236 and not first["above_max"]
    assert V["legs"][8]["above_max"]  # chosen ask 0.96 > MAX_PRICE 0.95


def test_combo_vectors():
    assert len(V["combo"]) >= 5
    for c in V["combo"]:
        got = an.combo(c["legs"])
        for k in ("p_all", "cost", "ask", "mid", "edge", "fees", "spread_take"):
            assert got[k] == (None if c[k] is None else pytest.approx(c[k], abs=1e-12)), k
    # a NO leg's midpoint is 1 - (YES ask + YES bid)/2: Polymarket NO ask 0.96 on YES 0.31/0.04 -> 0.825
    no_leg = V["combo"][3]["legs"][1]
    assert no_leg["ask"] - no_leg["spread"] / 2 == pytest.approx(1 - (0.31 + 0.04) / 2)
