"""Forward-test ledger (SPEC 8.5): record/freeze, grading, voids, storage. Synthetic legs and matches only."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from sspi import ledger as lg
from sspi.config import MODEL_VERSION
from sspi.models import Goal, Match, PlayerMatch

KO = datetime(2026, 12, 12, 15, tzinfo=UTC)  # 10:00 New York, Dec 12
H, A = "10", "20"


def leg(key="5001|full|team_total|home|0.5|yes", t=KO - timedelta(hours=5), cost=0.70, p_adj=0.8, cls="safe",
        family="team_total", team_id=H, player_id=None, line=0.5, side="yes", venue="polymarket", kickoff=KO,
        incl_et=False):
    return {"key": key, "game": "5001", "kickoff": kickoff.isoformat(), "league": "47", "family": family,
            "period": "full", "team_id": team_id, "player_id": player_id, "line": line, "side": side,
            "incl_et": incl_et, "label": key, "leagues": ["47", "47"], "p_adj": p_adj, "p_raw": 0.85,
            "class": cls, "flags": [], "best": 0,
            "contracts": [{"venue": venue, "ask": round(cost - 0.02, 2), "bid": round(cost - 0.04, 2), "spread": 0.02,
                           "cost": cost, "fetched_at": t.isoformat()}]}


def final(ft=(2, 1), players=None, corners=(6, 3), corners_et=None, goals=None):
    corners_et = corners_et or corners
    goals = goals if goals is not None else [Goal(minute=10, team_id=H)] * ft[0] + [Goal(minute=50, team_id=A)] * ft[1]
    return Match(id="5001", kickoff=KO, league_id="47", home_id=H, home="Northfield", away_id=A, away="Southport",
                 ft_home=ft[0], ft_away=ft[1], ht_home=0, ht_away=0, goals=goals, corners_home=corners[0],
                 corners_away=corners[1], corners_incl_et_home=corners_et[0], corners_incl_et_away=corners_et[1],
                 players=players, fetched_at=KO + timedelta(hours=3))


def recorded(*legs):
    rows = []
    lg.record(rows, list(legs))
    return rows


# --- record / freeze ---

def test_first_sight_appends_with_both_snapshots_equal_and_version():
    rows = recorded(leg())
    assert len(rows) == 1
    r = rows[0]
    assert r["first_seen"] == r["last_pre_kickoff"]
    assert r["first_seen"]["model_version"] == MODEL_VERSION
    assert r["first_seen"]["edge"] == pytest.approx(0.8 - 0.70)
    assert r["result"] is None and r["final"] is False


def test_snapshot_stores_the_chosen_contracts_ask_bid_spread():
    s = recorded(leg(cost=0.70))[0]["first_seen"]
    assert (s["ask"], s["bid"], s["spread"], s["cost"], s["venue"]) == (0.68, 0.66, 0.02, 0.70, "polymarket")


def test_leg_without_a_chosen_contract_records_null_prices():
    s = recorded({**leg(cls="thin"), "best": None})[0]["first_seen"]
    assert s["class"] == "thin" and s["t"] == (KO - timedelta(hours=5)).isoformat()
    assert [s[k] for k in ("venue", "ask", "bid", "spread", "cost", "edge")] == [None] * 6


def test_later_snapshot_moves_only_last_pre_kickoff():
    rows = recorded(leg(cost=0.70))
    assert lg.record(rows, [leg(t=KO - timedelta(hours=1), cost=0.74, cls="risky")]) == (0, 1)
    r = rows[0]
    assert r["first_seen"]["cost"] == 0.70 and r["last_pre_kickoff"]["cost"] == 0.74
    assert r["last_pre_kickoff"]["class"] == "risky"


def test_older_or_equal_snapshot_does_not_overwrite():
    rows = recorded(leg(cost=0.70))
    assert lg.record(rows, [leg(cost=0.99)]) == (0, 0)                          # same t
    assert lg.record(rows, [leg(t=KO - timedelta(hours=6), cost=0.99)]) == (0, 0)  # older
    assert rows[0]["last_pre_kickoff"]["cost"] == 0.70


@pytest.mark.parametrize("t", [KO, KO + timedelta(minutes=1)])
def test_nothing_recorded_or_updated_at_or_after_kickoff(t):
    assert recorded(leg(t=t)) == []                      # never appended
    rows = recorded(leg(cost=0.70))
    assert lg.record(rows, [leg(t=t, cost=0.99)]) == (0, 0)
    assert rows[0]["last_pre_kickoff"]["cost"] == 0.70   # frozen


def test_moved_kickoff_cannot_unfreeze_a_row():
    rows = recorded(leg())
    later = leg(t=KO + timedelta(hours=1), kickoff=KO + timedelta(days=1), cost=0.99)  # postponed, still "pre-kickoff"
    assert lg.record(rows, [later]) == (0, 0)


# --- grading ---

def graded(row_legs, m, now=KO + timedelta(hours=4)):
    rows = recorded(*row_legs)
    lg.grade(rows, lambda _: m, now)
    return rows


@pytest.mark.parametrize("kw,expected", [
    ({}, "hit"),                                                       # home 2 goals > 0.5
    ({"side": "no"}, "miss"),                                          # under 0.5: no
    ({"team_id": A, "line": 1.5}, "miss"),                             # away 1 goal
    ({"family": "total", "team_id": None, "line": 2.5}, "hit"),        # pooled: 3 goals
    ({"family": "btts", "team_id": None, "line": None}, "hit"),
    ({"family": "corners", "team_id": None, "line": 9.5, "venue": "kalshi"}, "miss"),            # 9 regulation
    ({"family": "corners", "team_id": None, "line": 9.5, "venue": "kalshi", "incl_et": True}, "hit"),  # 11 incl ET
])
def test_grade_uses_the_board_hit_functions(kw, expected):
    m = final(corners=(6, 3), corners_et=(7, 4))
    assert graded([leg(**kw)], m)[0]["result"] == expected


def test_not_graded_before_the_match_should_be_over():
    rows = graded([leg()], final(), now=KO + timedelta(hours=2))  # MATCH_DONE_HOURS = 3
    assert rows[0]["result"] is None and rows[0]["ungraded_reason"] is None


def test_grading_is_idempotent_and_follows_a_corrected_record():
    rows = recorded(leg())
    now = KO + timedelta(hours=4)
    assert lg.grade(rows, lambda _: final(ft=(1, 0)), now) == 1
    snap = json.dumps(rows)
    assert lg.grade(rows, lambda _: final(ft=(1, 0)), now + timedelta(minutes=20)) == 0
    assert json.dumps(rows) == snap                        # second run: nothing changes, not even graded_at
    lg.grade(rows, lambda _: final(ft=(0, 0), goals=[]), now + timedelta(hours=1))   # FotMob corrected: 0-0
    assert rows[0]["result"] == "miss"


def test_missing_record_or_field_leaves_ungraded_with_reason():
    assert graded([leg()], None)[0]["ungraded_reason"] == "no final record"
    r = graded([leg(family="corners", team_id=None, line=9.5)], final(corners=(None, None)))[0]
    assert (r["result"], r["ungraded_reason"]) == (None, "missing corners")


def test_missing_record_never_overwrites_a_result_within_the_window():
    rows = graded([leg()], final())
    assert rows[0]["result"] == "hit"
    lg.grade(rows, lambda _: None, KO + timedelta(hours=10))
    assert rows[0]["result"] == "hit" and rows[0]["ungraded_reason"] is None
    lg.grade(rows, lambda _: final(corners=(None, None)), KO + timedelta(hours=11))
    assert rows[0]["result"] == "hit"


def test_final_after_72_hours_and_never_touched_again():
    rows = graded([leg()], final(ft=(1, 0)), now=KO + timedelta(hours=71))
    assert rows[0]["final"] is False
    lg.grade(rows, lambda _: final(ft=(1, 0)), KO + timedelta(hours=72))
    assert rows[0]["final"] is True and rows[0]["result"] == "hit"
    snap = json.dumps(rows)
    assert lg.grade(rows, lambda _: final(ft=(0, 0), goals=[]), KO + timedelta(hours=80)) == 0
    assert json.dumps(rows) == snap


def test_row_first_graded_after_the_window_is_graded_once_then_final():
    rows = graded([leg()], None, now=KO + timedelta(days=5))
    assert (rows[0]["result"], rows[0]["final"]) == (None, True)   # stays ungraded, never guessed


def pm(pid, started, goals):
    return PlayerMatch(player_id=pid, team_id=H, started=started, goals=goals, assists=0)


@pytest.mark.parametrize("venue,players,expected", [
    ("polymarket", [pm("p9", True, 1)], "hit"),
    ("polymarket", [pm("p9", True, 0)], "miss"),
    ("polymarket", [pm("p9", False, 1)], "void"),    # came on, scored: Polymarket refunds a non-start
    ("kalshi", [pm("p9", False, 1)], "hit"),         # Kalshi counts sub appearances
    ("kalshi", [pm("p1", True, 0)], "void"),         # never appeared (bench or not in squad): fair price
    ("polymarket", [pm("p1", True, 0)], "void"),
])
def test_player_legs_and_voids(venue, players, expected):
    r = graded([leg(family="player_goals", player_id="p9", venue=venue)], final(players=players))[0]
    assert r["result"] == expected


def test_player_leg_without_lineups_is_ungraded():
    r = graded([leg(family="player_goals", player_id="p9")], final(players=None))[0]
    assert (r["result"], r["ungraded_reason"]) == (None, "missing lineups")


# --- storage ---

def test_shards_by_new_york_kickoff_date_and_rewrite_only_changed(tmp_path):
    late = KO.replace(hour=3) + timedelta(days=1)   # 03:00 UTC Dec 13 = 22:00 New York Dec 12
    other = KO + timedelta(days=2)                  # Dec 14
    rows = recorded(leg(key="a", kickoff=late, t=KO), leg(key="b", kickoff=other, t=KO))
    assert lg.save(tmp_path, rows) == 2
    assert sorted(p.name for p in (tmp_path / "legs").iterdir()) == ["2026-12-12.jsonl", "2026-12-14.jsonl"]
    assert lg.save(tmp_path, rows) == 0             # nothing changed
    rows[1]["result"] = "hit"
    assert lg.save(tmp_path, rows) == 1             # only Dec 14 rewritten
    assert lg.load(tmp_path) == rows


def test_update_writes_shards_and_summary(tmp_path):
    rep = lg.update(tmp_path, [leg()], lambda _: final(), KO + timedelta(hours=4))
    assert (rep["new"], rep["graded"], rep["shards_written"]) == (1, 1, 1)
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert "stake c, payout 1" in summary["yield_note"]
    assert summary["versions"][MODEL_VERSION]["all_legs"]["wins"] == 1
    assert "stake c, payout 1" in rep["text"][0]
    rep = lg.update(tmp_path, [leg()], lambda _: final(), KO + timedelta(hours=5))
    assert (rep["new"], rep["updated"], rep["graded"], rep["shards_written"]) == (0, 0, 0, 0)
