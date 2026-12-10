"""SPEC 7.5 flags: display only. Thresholds: OPP_DISAGREE 0.30, CONGESTION_DAYS 3, WIDE_SPREAD 0.05,
SMALL_SAMPLE 10, HOME_AWAY_SPLIT 0.20, BIG_EDGE 0.10. Every boundary worked out by hand."""

from datetime import UTC, datetime, timedelta

from sspi.flags import flags, worst

KO = datetime(2026, 12, 12, 15, tzinfo=UTC)
CALM = dict(kickoff=KO, n=20, spread=0.02, last_played=[KO - timedelta(days=6)])


def codes(**kw):
    return [f["code"] for f in flags(**{**CALM, **kw})]


def test_no_flags_on_a_calm_leg():
    assert flags(**CALM) == [] and worst([]) is None


def test_opp_disagree_orange():
    assert codes(team_raw=0.95, opp_raw=0.60) == ["opp_disagree"]   # 35 points
    assert codes(team_raw=0.90, opp_raw=0.60) == ["opp_disagree"]   # exactly 30 points: >= 30 (float-safe)
    assert codes(team_raw=0.89, opp_raw=0.60) == []                 # 29 points
    f = flags(**CALM, team_raw=0.95, opp_raw=0.60)[0]
    assert f["level"] == "orange" and "95%" in f["text"] and "60%" in f["text"]


def test_congestion_yellow():
    assert codes(last_played=[KO - timedelta(days=3)]) == ["congestion"]              # 3 days: <= 3
    assert codes(last_played=[KO - timedelta(days=3, minutes=1)]) == []
    assert codes(last_played=[KO - timedelta(days=9), KO - timedelta(days=2)]) == ["congestion"]  # either team


def test_wide_spread_yellow():
    assert codes(spread=0.06) == ["wide_spread"]
    assert codes(spread=0.05) == []        # not > 0.05
    assert codes(spread=None) == ["wide_spread"]   # no bid: no real spread


def test_no_usable_price_grey_replaces_wide_spread():
    assert codes(spread=None, no_price="ask 0.98, no bid") == ["no_usable_price"]


def test_small_sample_yellow():
    assert codes(n=9) == ["small_sample"]
    assert codes(n=10) == []


def test_grey_flags():
    assert codes(home_away=(0.90, 0.65)) == ["home_away"]   # 25 points > 20
    assert codes(home_away=(0.90, 0.70)) == []              # exactly 20
    assert codes(home_away=(0.90, None)) == []              # one side has no matches
    assert codes(player=True) == ["lineup_not_checked"]
    assert codes(own_goal_rule=True) == ["own_goal_rule"]


def test_worst_picks_most_serious_and_orders_flags():
    fs = flags(**{**CALM, "n": 5, "player": True, "team_raw": 1.0, "opp_raw": 0.5})
    assert [f["level"] for f in fs] == ["orange", "yellow", "grey"]
    assert worst(fs) == "orange"


def test_different_leagues_orange():
    assert codes(leagues=("Premier League", "Premier League")) == []
    assert codes(leagues=("Premier League", "LaLiga")) == ["different_leagues"]
    assert codes(leagues=("Premier League", None)) == ["different_leagues"]   # unknown: can't vouch for it
    f = flags(**CALM, leagues=("Premier League", "LaLiga"))[0]
    assert f["level"] == "orange" and "Premier League" in f["text"] and "LaLiga" in f["text"]


def test_big_edge_orange():
    assert codes(edge=0.11) == ["big_edge"]
    assert codes(edge=0.10) == []   # not > 0.10
    assert codes(edge=None) == []
