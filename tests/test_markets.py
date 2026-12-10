"""Table 7.2 hit functions, opponent mirrors, settlement periods, samples and Skip reasons.

Synthetic matches only; every expected value is worked out by hand in the comment next to it.
"""

from datetime import UTC, datetime, timedelta

import pytest

from sspi import markets as mk
from sspi.models import Family, Goal, Match, PlayerMatch

F = Family
T0 = datetime(2026, 12, 1, 15, tzinfo=UTC)
A, B, C, D = "1", "2", "3", "4"


def g(minute, team, added=None, own=False, scorer=None):
    return Goal(minute=minute, added=added, team_id=team, scorer_id=scorer, own_goal=own)


def match(id_, home=A, away=B, ft=(0, 0), ht=(0, 0), goals=(), corners=(5, 4), corners_et=None, et=False,
          players=None, days=0):
    ft, ht, corners = ft or (None, None), ht or (None, None), corners or (None, None)
    corners_et = corners_et or corners
    return Match(id=str(id_), kickoff=T0 - timedelta(days=days), league_id="47", home_id=home, home=f"T{home}",
                 away_id=away, away=f"T{away}", ft_home=ft[0], ft_away=ft[1], ht_home=ht[0], ht_away=ht[1],
                 goals=None if goals is None else list(goals), corners_home=corners[0], corners_away=corners[1],
                 corners_incl_et_home=corners_et[0], corners_incl_et_away=corners_et[1], extra_time=et,
                 players=players, fetched_at=T0)


# A 2-1 B. HT 1-1 (A 10', B 30'), 2nd half 1-0 (A 80'). Corners 6-3.
M = match("m", ft=(2, 1), ht=(1, 1), goals=[g(10, A), g(30, B), g(80, A)], corners=(6, 3))


@pytest.mark.parametrize("family,period,team,line,expected", [
    (F.TEAM_TOTAL, "full", A, 1.5, True),    # A 2 >= 2
    (F.TEAM_TOTAL, "full", B, 1.5, False),   # B 1 < 2
    (F.TEAM_TOTAL, "1h", A, 0.5, True),      # A 1 at HT
    (F.TEAM_TOTAL, "1h", A, 1.5, False),
    (F.WINNER, "full", A, None, True),       # 2-1
    (F.WINNER, "full", B, None, False),
    (F.WINNER, "1h", A, None, False),        # 1-1
    (F.WINNER, "2h", A, None, True),         # 2nd half 1-0
    (F.DRAW, "full", None, None, False),
    (F.DRAW, "1h", None, None, True),
    (F.SPREAD, "full", A, -0.5, True),       # margin 1 - 0.5 > 0
    (F.SPREAD, "full", A, -1.5, False),      # 1 - 1.5 < 0
    (F.SPREAD, "full", B, 1.5, True),        # -1 + 1.5 > 0
    (F.SPREAD, "1h", B, -0.5, False),        # 0 - 0.5
    (F.TOTAL, "full", None, 2.5, True),      # 3 goals
    (F.TOTAL, "full", None, 3.5, False),
    (F.TOTAL, "1h", None, 1.5, True),        # 2 by HT
    (F.TOTAL, "2h", None, 0.5, True),        # 1 in 2nd half
    (F.TOTAL, "2h", None, 1.5, False),
    (F.BTTS, "full", None, None, True),
    (F.BTTS, "1h", None, None, True),
    (F.BTTS, "2h", None, None, False),       # 1-0 in 2nd half
    (F.FIRST_TO_SCORE, "full", A, None, True),   # A 10'
    (F.FIRST_TO_SCORE, "full", B, None, False),
    (F.FIRST_TO_SCORE, "2h", A, None, True),     # A 80'
    (F.NO_GOAL, "full", None, None, False),
    (F.NO_GOAL, "2h", None, None, False),
    (F.CORNERS, "full", None, 8.5, True),    # 9 corners
    (F.CORNERS, "full", None, 9.5, False),
    (F.TEAM_CORNERS, "full", A, 5.5, True),  # A 6
    (F.TEAM_CORNERS, "full", B, 3.5, False), # B 3
])
def test_hit_yes_and_no(family, period, team, line, expected):
    assert mk.hit(family, period, M, team, line) is expected
    assert mk.hit(family, period, M, team, line, side="no") is (not expected)


@pytest.mark.parametrize("family,period,line,expected", [
    (F.TEAM_TOTAL, "full", 1.5, True),        # B conceded 2 >= 2
    (F.TEAM_TOTAL, "full", 2.5, False),       # B conceded 2 < 3
    (F.TEAM_TOTAL, "1h", 0.5, True),          # B conceded 1 by HT
    (F.WINNER, "full", None, True),           # B behind at FT
    (F.WINNER, "1h", None, False),            # B level at HT
    (F.SPREAD, "full", -0.5, True),           # B margin -1 - (-0.5) = -0.5 < 0
    (F.SPREAD, "full", -1.5, False),          # -1 + 1.5 = 0.5, not < 0
    (F.FIRST_TO_SCORE, "full", None, True),   # B conceded the first goal
    (F.TEAM_CORNERS, "full", 5.5, True),      # B conceded 6 corners
])
def test_mirror_from_the_opponents_match(family, period, line, expected):
    """M seen as one of B's (the opponent's) matches."""
    assert mk.mirror(family, period, M, B, line) is expected
    assert mk.mirror(family, period, M, B, line, side="no") is (not expected)


def test_stoppage_time_and_own_goals():
    # B 45+2 (1st half), A 46', A own goal by a B player credited to A at 90+4 (regulation)
    m = match("s", ft=(2, 1), ht=(0, 1), goals=[g(46, A), g(45, B, added=2), g(90, A, added=4, own=True)])
    assert mk.hit(F.FIRST_TO_SCORE, "1h", m, B, None) is True
    assert mk.hit(F.FIRST_TO_SCORE, "2h", m, A, None) is True
    assert mk.hit(F.FIRST_TO_SCORE, "full", m, B, None) is True   # 45+2 before 46'
    own = match("o", ft=(1, 0), ht=(1, 0), goals=[g(20, A, own=True, scorer="b9")])
    assert mk.hit(F.FIRST_TO_SCORE, "full", own, A, None) is True  # credited team


# 1-1 after 90 (A 30', B 60'), A wins 2-1 in extra time (105'). Stored FT is the after-extra-time score on purpose.
ET = match("e", ft=(2, 1), ht=(1, 0), goals=[g(30, A), g(60, B), g(105, A)], et=True)


def test_extra_time_match_uses_regulation_score_from_goal_events():
    assert mk.hit(F.WINNER, "full", ET, A, None) is False      # 1-1 at 90
    assert mk.hit(F.DRAW, "full", ET, None, None) is True
    assert mk.hit(F.TOTAL, "full", ET, None, 2.5) is False     # 2 goals
    assert mk.hit(F.TOTAL, "full", ET, None, 2.5, side="no") is True  # under 2.5
    assert mk.hit(F.SPREAD, "full", ET, A, -0.5) is False      # 0 - 0.5
    assert mk.hit(F.WINNER, "2h", ET, B, None) is True         # 2nd half 0-1 = (1,1) - (1,0)
    assert mk.hit(F.TEAM_TOTAL, "full", ET, A, 1.5) is False   # A 1 in regulation


def test_extra_time_match_credits_own_goals_in_regulation_and_drops_extra_time_ones():
    # A 30', own goal by an A player credited to B at 90+3 (regulation: 1-1), own goal credited to A at 100' (ET)
    m = match("eo", ft=(2, 1), ht=(1, 0), et=True,
              goals=[g(30, A), g(90, B, added=3, own=True, scorer="a5"), g(100, A, own=True, scorer="b4")])
    assert mk.hit(F.DRAW, "full", m, None, None) is True           # 1-1 after 90, the 100' own goal left out
    assert mk.hit(F.TEAM_TOTAL, "full", m, B, 0.5) is True         # B credited with the 90+3 own goal
    assert mk.hit(F.TEAM_TOTAL, "full", m, A, 1.5) is False        # A 1 in regulation, not 2


def test_extra_time_match_without_goal_events_is_missing():
    m = match("x", ft=(2, 1), ht=(1, 0), goals=None, et=True)
    with pytest.raises(mk.Missing, match="regulation score"):
        mk.hit(F.WINNER, "full", m, A, None)
    assert mk.hit(F.WINNER, "1h", m, A, None) is True          # HT score is still there
    plain = match("p", ft=(2, 1), ht=(1, 0), goals=None)
    assert mk.hit(F.WINNER, "full", plain, A, None) is True    # no extra time: stored FT


def test_extra_time_inclusive_definitions():
    # 0-0 after 90, A scores 110'. Corners 4-4 in regulation, 6-5 with extra time.
    m = match("k", goals=[g(110, A)], corners=(4, 4), corners_et=(6, 5), et=True)
    assert mk.hit(F.NO_GOAL, "full", m, None, None) is True
    assert mk.hit(F.NO_GOAL, "full", m, None, None, incl_et=True) is False
    assert mk.hit(F.FIRST_TO_SCORE, "full", m, A, None) is False
    assert mk.hit(F.FIRST_TO_SCORE, "full", m, A, None, incl_et=True) is True
    assert mk.hit(F.CORNERS, "full", m, None, 9.5) is False                 # 8
    assert mk.hit(F.CORNERS, "full", m, None, 9.5, incl_et=True) is True    # 11
    assert mk.hit(F.TEAM_CORNERS, "full", m, B, 4.5, incl_et=True) is True  # 5


def test_missing_fields_raise():
    with pytest.raises(mk.Missing, match="corners"):
        mk.hit(F.CORNERS, "full", match("c", corners=None), None, 8.5)
    with pytest.raises(mk.Missing, match="half-time score"):
        mk.hit(F.TOTAL, "2h", match("h", ft=(1, 0), ht=None), None, 0.5)
    with pytest.raises(mk.Missing, match="goal events"):
        mk.hit(F.FIRST_TO_SCORE, "full", match("g", goals=None), A, None)


@pytest.mark.parametrize("venue,family,side,can_et,expected", [
    ("kalshi", F.CORNERS, "yes", True, "et"),
    ("kalshi", F.CORNERS, "no", True, "skip"),
    ("kalshi", F.TEAM_CORNERS, "yes", True, "et"),
    ("kalshi", F.TEAM_CORNERS, "no", True, "skip"),
    ("kalshi", F.FIRST_TO_SCORE, "yes", True, "et"),
    ("kalshi", F.FIRST_TO_SCORE, "no", True, "skip"),
    ("kalshi", F.NO_GOAL, "no", True, "et"),
    ("kalshi", F.NO_GOAL, "yes", True, "skip"),
    ("kalshi", F.CORNERS, "no", False, "reg"),
    ("kalshi", F.NO_GOAL, "yes", False, "reg"),
    ("kalshi", F.TOTAL, "no", True, "reg"),          # team markets: 90 min + stoppage on both venues
    ("kalshi", F.WINNER, "no", True, "reg"),
    ("polymarket", F.CORNERS, "no", True, "reg"),    # Polymarket always regulation
    ("polymarket", F.NO_GOAL, "yes", True, "reg"),
])
def test_et_rule(venue, family, side, can_et, expected):
    assert mk.et_rule(venue, family, side, can_et) == expected


def sample(family, line=None, side="yes", venue="polymarket", period="full", team_hist=(), opp_hist=(),
           team=A, opp=B, can_et=False, complete=(True, True)):
    return mk.team_sample(venue, family, period, side, line, team, opp, list(team_hist), list(opp_hist),
                          team_complete=complete[0], opp_complete=complete[1], can_go_to_et=can_et)


@pytest.mark.parametrize("family,line", [
    (F.TOTAL, 2.0), (F.TEAM_TOTAL, 1.25), (F.CORNERS, 9.0), (F.TEAM_CORNERS, 4.0), (F.SPREAD, -1.0),
    (F.SPREAD, None), (F.TOTAL, None),
])
def test_unsupported_line(family, line):
    assert sample(family, line, team_hist=[M], opp_hist=[M]) == mk.SKIP_LINE


def test_half_lines_accepted():
    for family, line in [(F.TOTAL, 2.5), (F.SPREAD, -1.5), (F.SPREAD, 0.5), (F.CORNERS, 10.5)]:
        assert isinstance(sample(family, line, team_hist=[M], opp_hist=[M]), mk.TeamSample)


def test_team_sample_with_mirror():
    # A's matches: scored 2, 0, 1 (newest first). B's matches (vs C, D): conceded 1, 0.
    a = [match(1, A, C, ft=(2, 0), days=1), match(2, C, A, ft=(1, 0), days=8), match(3, A, D, ft=(1, 1), days=15)]
    b = [match(4, B, C, ft=(0, 1), days=2), match(5, D, B, ft=(0, 3), days=9)]
    s = sample(F.TEAM_TOTAL, 0.5, team_hist=a, opp_hist=b)
    assert s.team.hits == [True, False, True]
    assert s.team.kickoffs == [m.kickoff for m in a]
    assert s.opp.hits == [True, False]   # B conceded 1 (to C), 0 (D scored 0)
    assert s.pooled is None
    no = sample(F.TEAM_TOTAL, 0.5, side="no", team_hist=a, opp_hist=b)
    assert no.team.hits == [False, True, False] and no.opp.hits == [False, True]


def test_pooled_counts_head_to_head_once():
    h2h = match(1, A, B, ft=(2, 1), days=20)
    a = [match(2, A, C, ft=(1, 0), days=1), h2h]
    b = [match(3, D, B, ft=(2, 2), days=3), h2h]
    s = sample(F.TOTAL, 2.5, team_hist=a, opp_hist=b)
    assert s.team.hits == [False, True]
    assert s.opp.hits == [True, True]
    assert s.pooled.hits == [False, True, True]   # 1, 4, 3 goals by date: match 2, 3, h2h
    assert [k for k in s.pooled.kickoffs] == [a[0].kickoff, b[0].kickoff, h2h.kickoff]


def test_missing_field_dropped_and_counted():
    a = [match(1, A, C, corners=(5, 5)), match(2, A, C, corners=None, days=7), match(3, C, A, corners=(1, 2), days=14)]
    s = sample(F.CORNERS, 8.5, team_hist=a, opp_hist=[match(4, B, D, corners=(6, 6))])
    assert s.pooled.hits == [True, True, False]   # 10, 12, 3 corners by date; corners-less match dropped
    assert s.team.missing == {"corners": 1} and s.pooled.missing == {"corners": 1}


def test_kalshi_corners_in_a_tie_that_can_go_to_extra_time():
    m = match(1, A, C, corners=(4, 4), corners_et=(6, 5), et=True)
    over = sample(F.CORNERS, 9.5, venue="kalshi", team_hist=[m], opp_hist=[], can_et=True)
    assert over.pooled.hits == [True]   # 11 incl extra time
    assert sample(F.CORNERS, 9.5, side="no", venue="kalshi", team_hist=[m], can_et=True) == mk.SKIP_ET
    poly = sample(F.CORNERS, 9.5, side="no", team_hist=[m], can_et=True)
    assert poly.pooled.hits == [True]   # Polymarket: regulation 8, under 9.5


def test_skip_reasons():
    assert sample(F.TOTAL, 2.5, team_hist=[M], opp_hist=[M], complete=(True, False)) == mk.SKIP_LOADING
    assert sample(F.TOTAL, 2.5, team_hist=[M], opp_hist=[M], complete=(False, True)) == mk.SKIP_LOADING
    no_corners = [match(1, A, C, corners=None), match(2, A, D, corners=None, days=7)]
    assert sample(F.CORNERS, 8.5, team_hist=no_corners) == "stats source lacks corners for this league"
    assert sample(F.TEAM_CORNERS, 4.5, team_hist=no_corners, opp_hist=[M]) == \
        "stats source lacks corners for this league"
    assert sample(F.TEAM_TOTAL, 0.5, team_hist=[M], opp_hist=[]) == mk.SKIP_MIRROR
    assert sample(F.TEAM_CORNERS, 4.5, team_hist=[M], opp_hist=[match(5, B, D, corners=None)]) == mk.SKIP_MIRROR
    assert sample(F.TOTAL, 2.5) == mk.SKIP_NO_PAST
    assert sample(F.WINNER, team_hist=[], opp_hist=[M]) == mk.SKIP_NO_PAST


def pm(pid, team=A, started=True, goals=0, assists=0):
    return PlayerMatch(player_id=pid, team_id=team, started=started, goals=goals, assists=assists)


def test_player_windows_and_stats():
    hist = [
        match(1, players=[pm("p", goals=1)], days=1),
        match(2, players=[pm("p", started=False, goals=2)], days=8),   # sub appearance
        match(3, players=[pm("q")], days=15),                         # p didn't play
        match(4, players=[pm("p", goals=0, assists=1)], days=22),
    ]
    poly = mk.player_sample("polymarket", F.PLAYER_GOALS, 0.5, "p", hist)
    assert poly.hits == [True, False] and poly.kickoffs == [hist[0].kickoff, hist[3].kickoff]  # starts only
    kal = mk.player_sample("kalshi", F.PLAYER_GOALS, 0.5, "p", hist)
    assert kal.hits == [True, True, False]                    # sub appearance counts
    assert mk.player_sample("kalshi", F.PLAYER_GOALS, 1.5, "p", hist).hits == [False, True, False]
    assert mk.player_sample("kalshi", F.PLAYER_ASSISTS, 0.5, "p", hist).hits == [False, False, True]
    assert mk.player_sample("kalshi", F.PLAYER_SCORE_OR_ASSIST, 0.5, "p", hist).hits == [True, True, True]


def test_player_window_cap_and_missing():
    hist = [match(i, players=[pm("p", goals=i % 2)], days=i) for i in range(25)]
    assert mk.player_sample("polymarket", F.PLAYER_GOALS, 0.5, "p", hist).n == 20
    gaps = [match(1, players=None), match(2, players=[pm("p", goals=1)], days=7)]
    r = mk.player_sample("polymarket", F.PLAYER_GOALS, 0.5, "p", gaps)
    assert r.hits == [True] and r.missing == {"lineups": 1}
    lower = [match(i, players=[PlayerMatch(player_id="p", team_id=A, started=True, goals=1)], days=i)
             for i in range(3)]  # `lower` coverage: goals from events, no assists
    assert mk.player_sample("kalshi", F.PLAYER_GOALS, 0.5, "p", lower).hits == [True] * 3
    assert mk.player_sample("kalshi", F.PLAYER_ASSISTS, 0.5, "p", lower) == \
        "stats source lacks player stats for this league"
    assert mk.player_sample("kalshi", F.PLAYER_GOALS, 0.5, "zz", lower) == mk.SKIP_NO_PAST


# ---------- window rows: the value compared with the line (step 6) ----------

@pytest.mark.parametrize("family,period,team,expected", [
    (F.TEAM_TOTAL, "full", A, "2"),      # A scored 2
    (F.TEAM_TOTAL, "full", B, "1"),
    (F.TEAM_TOTAL, "1h", A, "1"),
    (F.TOTAL, "full", None, "3"),        # 2 + 1
    (F.TOTAL, "2h", None, "1"),
    (F.WINNER, "full", B, "1-2"),        # score from B's side
    (F.SPREAD, "full", A, "2-1"),
    (F.BTTS, "2h", None, "1-0"),         # pooled: home first
    (F.DRAW, "1h", None, "1-1"),
    (F.FIRST_TO_SCORE, "full", A, "scored first"),
    (F.FIRST_TO_SCORE, "full", B, "conceded first"),
    (F.NO_GOAL, "full", None, "3 goals"),
    (F.CORNERS, "full", None, "9"),      # 6 + 3
    (F.TEAM_CORNERS, "full", B, "3"),
])
def test_value(family, period, team, expected):
    assert mk.value(family, period, M, team) == expected


def test_value_first_to_score_without_goals_and_missing():
    nil = match("z", ft=(0, 0), ht=(0, 0), goals=[])
    assert mk.value(F.FIRST_TO_SCORE, "full", nil, A) == "no goal"
    with pytest.raises(mk.Missing):
        mk.value(F.CORNERS, "full", match("c", corners=None), None)


def test_records_keep_matches_and_values():
    a = [match(1, A, C, ft=(2, 0), days=1), match(2, A, C, ft=(0, 0), corners=None, days=8)]
    s = sample(F.TEAM_CORNERS, 4.5, team_hist=a, opp_hist=[match(3, B, D, corners=(2, 7))])
    assert [m.id for m in s.team.matches] == ["1"] and s.team.values == ["5"]   # corners-less match dropped
    assert s.opp.values == ["7"]   # mirror: corners conceded by B = D's 7
    r = mk.player_sample("kalshi", F.PLAYER_GOALS, 0.5, "p", [match(4, players=[pm("p", goals=2)])])
    assert [m.id for m in r.matches] == ["4"] and r.values == ["2"]


def test_mirror_rows_read_from_the_opponents_side():
    # B lost 0-2 at home to C: the mirror of "A to win" (B behind) hit, shown as B's score 0-2
    s = sample(F.WINNER, team_hist=[M], opp_hist=[match(9, B, C, ft=(0, 2), ht=(0, 1), goals=[g(5, C), g(50, C)])])
    assert s.opp.hits == [True] and s.opp.values == ["0-2"]


def test_pooled_rows_read_from_the_team_that_played():
    # B (the away team of the leg) lost 0-2 away at C: pooled BTTS row shows B's side "0-2"
    s = sample(F.BTTS, team_hist=[], opp_hist=[match(9, C, B, ft=(2, 0), ht=(0, 0), goals=[g(50, C), g(60, C)])])
    assert s.pooled.values == ["0-2"] and s.pooled.hits == [False]
