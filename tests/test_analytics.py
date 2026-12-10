"""SPEC 7.3 formulas with numbers worked out by hand."""

from datetime import UTC, datetime, timedelta

import pytest

from sspi import analytics as an

approx = pytest.approx


def test_hit_rate_and_streak():
    assert an.hit_rate(19, 20) == 0.95
    assert an.hit_rate(0, 0) is None
    assert an.streak([True, True, False, True]) == 2
    assert an.streak([False, True]) == 0
    assert an.streak([]) == 0


def test_squares_mark_the_season_break():
    t = datetime(2026, 12, 1, tzinfo=UTC)
    ks = [t - timedelta(days=7 * i) for i in range(12)]  # newest first
    hits = [i % 3 != 0 for i in range(12)]
    season = t - timedelta(days=7 * 4 - 1)  # squares 0-3 this season, 4+ last season
    assert an.squares(hits, ks, season) == (hits[:10], 4)
    assert an.squares(hits, ks, t - timedelta(days=365)) == (hits[:10], None)  # no break in the last 10
    assert an.squares([True], [t], t) == ([True], None)                         # kickoff == start: this season


def test_shrink():
    assert an.shrink(19, 20) == approx(0.9)    # (19 + 10*0.8) / 30, m' = 0.8
    assert an.shrink(12, 20) == approx(0.6)    # m' = min(0.8, 0.6): (12 + 6) / 30
    assert an.shrink(10, 10) == approx(0.9)    # (10 + 8) / 20
    assert an.shrink(0, 5) == approx(2 / 15)   # low side: 1 - s(5, 5) = 1 - (5 + 8)/15
    assert an.shrink(1, 20) == approx(0.1)     # 1 - s(19, 20) = 1 - 0.9
    assert an.shrink(5, 10) == approx(0.5)     # h/n = 0.5 is the computed side: m' = 0.5
    assert an.shrink(0, 0) is None


def test_shrink_one_sided():
    assert an.shrink_one_sided(19, 20) == approx(0.9)   # same as shrink on the >= 0.5 side
    assert an.shrink_one_sided(1, 14) == approx(1 / 14)  # m' = 1/14: not pulled up (shrink would give 0.125)
    assert an.shrink_one_sided(0, 0) is None


def test_complements_sum_to_one():
    for n in range(1, 41):
        for h in range(n + 1):
            assert an.shrink(h, n) + an.shrink(n - h, n) == approx(1, abs=1e-9)
            for no in range(1, 21):
                for ho in range(no + 1):
                    yes, no_ = an.blend(h, n, ho, no), an.blend(n - h, n, no - ho, no)
                    assert yes[0] + no_[0] == approx(1, abs=1e-9) and yes[1] + no_[1] == approx(1, abs=1e-9)


def test_blend_worked_example():
    """SPEC 7.3: Man City scored 1+ in 19/20, Chelsea conceded 1+ in 12/20."""
    p_adj, p_raw, n = an.blend(19, 20, 12, 20)
    assert p_adj == approx(0.750)   # 0.5*0.9 + 0.5*0.6
    assert p_raw == approx(0.775)   # 0.5*0.95 + 0.5*0.60
    assert n == 20


def test_blend_weights_and_n():
    p_adj, p_raw, n = an.blend(8, 10, 5, 15, w=0.75)
    # s_t = (8+8)/20 = 0.8, s_o = (5 + 10/3)/25 = 1/3; p_adj = 0.6 + 1/12; p_raw = 0.6 + 1/12 too
    assert p_adj == approx(0.75 * 0.8 + 0.25 / 3)
    assert p_raw == approx(0.75 * 0.8 + 0.25 / 3)
    assert n == 10
    assert an.blend(5, 5, 0, 0) is None


def test_fees_and_cost():
    assert an.polymarket_fee(0.80, 0.11) == approx(0.0176)     # 0.11 * 0.8 * 0.2
    assert an.kalshi_fee(0.80) == approx(0.0112)               # 0.07 * 0.8 * 0.2
    assert an.kalshi_fee(0.50, 2) == approx(0.035)             # 0.07 * 2 * 0.25
    assert an.cost("polymarket", 0.80, 0.11) == approx(0.8176)
    assert an.cost("kalshi", 0.80, 1) == approx(0.8112)


def test_cheaper_and_edge():
    assert an.cheaper({"polymarket": 0.8176, "kalshi": 0.8112}) == ["kalshi"]
    assert an.cheaper({"a": 0.80, "b": 0.8005, "c": 0.81}) == ["a", "b"]   # 0.0005 < 0.001: tied
    assert an.cheaper({"a": 0.80, "b": 0.801}) == ["a"]                    # gap = tolerance: not tied
    assert an.cheaper({"a": None, "b": 0.7, "c": float("nan")}) == ["b"]   # one price = that one
    assert an.cheaper({"a": None}) == []
    assert an.edge(0.75, 0.8112) == approx(-0.0612)
    assert an.edge(None, 0.5) is None and an.edge(0.5, None) is None


def test_usable_empty_book_rule():
    assert an.usable(0.98, None) is False          # Kalshi 3+ goals: ask 0.98, no bid
    assert an.usable(0.98, 0.98) is False          # bid 0.00: spread 0.98 > 0.50
    assert an.usable(0.95, None) is False          # ask 0.95 counts (>=)
    assert an.usable(0.94, None) is True           # below 0.95 with no bid: a real one-sided price
    assert an.usable(0.70, 0.50) is True           # spread exactly 0.50 is kept
    assert an.usable(0.70, 0.51) is False
    assert an.usable(0.3 + 0.65, 0.3) is True      # 0.9500000000000001 > 0.95 in floats, but it has a bid
    assert an.usable(0.3 + 0.65, None) is False
    assert an.usable(None, 0.02) is False


def test_combo_worked_example():
    # Polymarket YES ask 0.80 spread 0.02 (cost 0.8176), Kalshi ask 0.50 spread 0.04 (cost 0.50 + 0.07*0.25 = 0.5175)
    c = an.combo([{"p_adj": 0.9, "ask": 0.80, "spread": 0.02, "cost": 0.8176},
                  {"p_adj": 0.8, "ask": 0.50, "spread": 0.04, "cost": 0.5175}])
    assert c["p_all"] == approx(0.72)                 # 0.9 * 0.8
    assert c["cost"] == approx(0.423108)              # 0.8176 * 0.5175
    assert c["ask"] == approx(0.40)                   # 0.80 * 0.50
    assert c["mid"] == approx(0.3792)                 # 0.79 * 0.48
    assert c["edge"] == approx(0.296892)              # 0.72 - 0.423108
    assert c["fees"] == approx(0.023108)              # 0.423108 - 0.40
    assert c["spread_take"] == approx(0.0208)         # 0.40 - 0.3792


def test_combo_without_a_spread_has_no_midpoint():
    c = an.combo([{"p_adj": 0.9, "ask": 0.8, "spread": None, "cost": 0.8176},
                  {"p_adj": 0.8, "ask": 0.5, "spread": 0.04, "cost": 0.5175}])
    assert c["mid"] is None and c["spread_take"] is None and c["cost"] == approx(0.423108)
