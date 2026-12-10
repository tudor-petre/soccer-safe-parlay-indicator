"""Ledger stats (SPEC 8.5). Every expected number is worked out by hand in the comment next to it."""

import math
from datetime import UTC, datetime, timedelta

import pytest

from sspi.config import MODEL_VERSION
from sspi.ledger import stats

T = datetime(2026, 12, 12, 10, tzinfo=UTC)


def row(key, match, cost, result, p_adj=0.8, cls="safe", family="team_total", leagues=("47", "47"),
        first_cost=None, t=T, version=MODEL_VERSION):
    snap = {"t": t.isoformat(), "cost": cost, "p_adj": p_adj, "class": cls, "model_version": version}
    return {"key": key, "match_id": match, "family": family, "leagues": list(leagues), "result": result,
            "first_seen": {**snap, "cost": cost if first_cost is None else first_cost}, "last_pre_kickoff": snap}


# Two matches. A: c 0.8 hit, c 0.8 hit. B: c 0.5 hit, c 0.5 miss.
TWO = [row("a1", "A", 0.8, "hit"), row("a2", "A", 0.8, "hit"), row("b1", "B", 0.5, "hit"), row("b2", "B", 0.5, "miss")]


def test_z_yield_and_cluster_case():
    g = stats.group(TWO)
    assert (g["n"], g["n_matches"], g["wins"]) == (4, 2, 3)
    assert g["sum_c"] == pytest.approx(2.6)
    # naive: var = 0.16 + 0.16 + 0.25 + 0.25 = 0.82, z = 0.4 / sqrt(0.82) = 0.4417
    assert g["z_naive"] == pytest.approx(0.4 / math.sqrt(0.82))
    assert g["z_naive"] == pytest.approx(0.4417, abs=1e-4)
    # clustered: residuals A 2 - 1.6 = 0.4, B 1 - 1.0 = 0 -> var 0.16, z = 0.4 / 0.4 = 1.0
    assert g["z_cluster"] == pytest.approx(1.0)
    assert g["yield"] == pytest.approx(3 / 2.6 - 1)   # 0.1538
    # cluster bootstrap: {A,A} 4/3.2 - 1 = 0.25, {A,B} 0.1538, {B,B} 2/2 - 1 = 0, each extreme ~1/4 of draws
    lo, hi = g["yield_ci95"]
    assert lo == pytest.approx(0.0) and hi == pytest.approx(0.25)


def test_bootstrap_is_seeded_and_contains_the_point():
    assert stats.group(TWO)["yield_ci95"] == stats.group(TWO)["yield_ci95"]
    g = stats.group(TWO)
    assert g["yield_ci95"][0] <= g["yield"] <= g["yield_ci95"][1]


def test_same_outcome_everywhere_gives_a_point_ci():
    g = stats.group([row("a", "A", 0.5, "hit"), row("b", "B", 0.5, "hit")])
    assert g["yield"] == pytest.approx(1.0)              # 2 / 1.0 - 1
    assert g["yield_ci95"] == pytest.approx([1.0, 1.0])
    assert g["z_cluster"] == pytest.approx(1 / math.sqrt(0.5))   # residuals 0.5, 0.5 -> var 0.5


def test_calibration_bins_of_005():
    g = stats.group([row("a", "A", 0.7, "hit", p_adj=0.81), row("b", "B", 0.7, "miss", p_adj=0.83),
                     row("c", "C", 0.7, "hit", p_adj=0.85)])   # 0.85 starts the next bin
    assert g["calibration"][0] == {"bin": [0.8, 0.85], "n": 2, "predicted": pytest.approx(0.82), "actual": 0.5}
    assert g["calibration"][1]["bin"] == [0.85, 0.9] and g["calibration"][1]["n"] == 1


def test_price_move_voids_and_ungraded():
    g = stats.group([row("a", "A", 0.74, "hit", first_cost=0.70), row("v", "A", 0.5, "void"),
                     row("u", "B", 0.5, None)])
    assert g["price_move"] == pytest.approx(0.04 / 3)    # (+0.04 + 0 + 0) / 3
    assert (g["n"], g["voids"], g["ungraded"]) == (1, 1, 1)


def test_dedupe_keeps_the_newest_snapshot():
    old, new = row("k", "A", 0.6, "miss"), row("k", "A", 0.7, "hit", t=T + timedelta(hours=1))
    assert stats.dedupe([new, old]) == [new]
    assert stats.summarize([old, new])["versions"][MODEL_VERSION]["all_legs"]["n"] == 1


def test_groups_split_by_version_class_league_type_family():
    rows = [row("a", "A", 0.8, "hit"), row("b", "A", 0.6, "miss", cls="risky", leagues=("47", None)),
            row("c", "B", 0.3, "hit", p_adj=0.15, family="player_goals", cls="risky"),
            row("d", "B", 0.8, "hit", version="1.0.0")]
    s = stats.summarize(rows)
    assert sorted(s["versions"]) == ["1.0.0", MODEL_VERSION]
    v = s["versions"][MODEL_VERSION]
    assert [(g["class"], g["league_type"], g["family"]) for g in v["groups"]] == [
        ("risky", "cross", "team_total"), ("risky", "player", "player_goals"), ("safe", "same", "team_total")]
    assert v["all_legs"]["n"] == 3
    assert v["player_legs"]["n"] == v["p_adj_below_0.2"]["n"] == 1
    assert v["by_class"]["risky"]["n_matches"] == 2
    assert "stake c, payout 1" in s["yield_note"]
    assert any("risky: n 2 (2 matches)" in line for line in stats.text(s))


def test_thin_legs_left_out_of_every_stat_and_counted():
    # a: safe hit at 0.8; t1, t2: thin (empty-book p_adj 0 at 0.98, and too few games): never in any group
    rows = [row("a", "A", 0.8, "hit"), row("t1", "B", 0.98, "miss", p_adj=0.0, cls="thin", family="player_goals"),
            row("t2", "B", 0.6, "hit", cls="thin")]
    v = stats.summarize(rows)["versions"][MODEL_VERSION]
    assert v["thin_excluded"] == 2
    assert v["all_legs"]["n"] == 1 and v["player_legs"]["n"] == v["p_adj_below_0.2"]["n"] == 0
    assert "thin" not in v["by_class"] and all(g["class"] != "thin" for g in v["groups"])
    assert "note" not in v
    assert any("2 thin left out" in line for line in stats.text(stats.summarize(rows)))


def test_pre_rule_version_marked_reference_only():
    v = stats.summarize([row("d", "B", 0.8, "hit", version="1.1.0")])["versions"]["1.1.0"]
    assert v["note"] == "pre-empty-book rule (reference only)"
