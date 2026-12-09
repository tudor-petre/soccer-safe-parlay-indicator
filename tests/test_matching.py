from datetime import UTC, datetime, timedelta

import pytest

from sspi import matching as mt
from sspi.config import KICKOFF_TOL, NAME_DROP_TOKENS
from sspi.markets import SKIP_LOADING
from sspi.models import Family, Match, PlayerMatch
from sspi.sources.fotmob import Fixture

F = Family
KO = datetime(2026, 12, 12, 15, 0, tzinfo=UTC)
NOW = KO - timedelta(days=2)
LEAGUES = {"polymarket:tst": "900", "kalshi:TST": "900", "polymarket:oth": "901", "kalshi:OTH": "901",
           "polymarket:nul": None}
NO_ALIASES = {"teams": {}, "players": {}}


def mk(venue="polymarket", game="g1", home="Northfield", away="Southport", ko=KO, league=None, mid="m",
       family=F.TOTAL, period="full", team=None, line=2.5, yes=0.5, no=0.45, **kw):
    league = league or ("tst" if venue == "polymarket" else "TST")
    ids = {"home": f"{venue}-h", "away": f"{venue}-a"}
    return mt.Market(venue=venue, market_id=f"{venue}-{mid}", game_id=game, kickoff=ko, league=league, home=home,
                     away=away, home_id=ids["home"], away_id=ids["away"], family=family, period=period,
                     team_id=ids.get(team), team=team, line=line, yes_ask=yes, no_ask=no, **kw)


def fx(fid="5001", home="Northfield", away="Southport", ko=KO, league="900", et=False, **kw):
    return Fixture(id=fid, kickoff=ko, league_id=league, home_id="10", home=home, away_id="20", away=away,
                   can_go_to_et=et, **kw)


def build(markets, fixtures=None, leagues=LEAGUES, aliases=NO_ALIASES):
    fixtures = {"900": [fx()], "901": []} if fixtures is None else fixtures
    return mt.build_games(markets, fixtures, leagues, aliases)


# ---------- names ----------

def test_norm_folds_accents_special_letters_punctuation_and_tokens():
    assert mt.norm("FK Bodø/Glimt") == "bodo glimt"
    assert mt.norm("Jagiellonia Białystok") == "jagiellonia bialystok"
    assert mt.norm("FC Nordsjælland") == "nordsjaelland"
    assert mt.norm("Kasımpaşa SK") == "kasimpasa"
    assert mt.norm("Atlético de Madrid") == "atletico de madrid"
    assert mt.norm("A.F.C. Bournemouth") == "a f c bournemouth"  # no guessing beyond tokens: alias it
    assert mt.norm("FC") == "" and mt.norm(None) == ""


def test_norm_keeps_team_qualifiers():
    assert not {"ii", "b", "u19", "u21", "u23", "w", "women", "femenino", "reserves", "castilla"} & NAME_DROP_TOKENS
    assert mt.norm("Real Madrid") != mt.norm("Real Madrid II")
    assert mt.norm("Real Madrid") != mt.norm("Real Madrid Castilla")
    assert mt.norm("Arsenal") != mt.norm("Arsenal Women")
    assert mt.norm("Barcelona") != mt.norm("Barcelona B")


def test_aliases_normalize_both_sides(tmp_path):
    p = tmp_path / "aliases.yaml"
    p.write_text("teams:\n  Man City: Manchester City FC\nplayers:\n  Vini Jr.: Vinícius Júnior\n")
    a = mt.load_aliases(p)
    assert mt.norm("MAN CITY", a["teams"]) == "manchester city"
    assert mt.norm("vini jr", a["players"]) == "vinicius junior"
    assert mt.load_aliases(tmp_path / "missing.yaml") == NO_ALIASES


def test_load_leagues_null_means_not_on_fotmob(tmp_path):
    p = tmp_path / "leagues.yaml"
    p.write_text("polymarket:epl: 47\nkalshi:FRO: null\n")
    assert mt.load_leagues(p) == {"polymarket:epl": "47", "kalshi:FRO": None}


# ---------- game matching ----------

def T(home, away, ko=KO, league="900"):
    return mt.Teams(ko, frozenset({mt.norm(home)}), frozenset({mt.norm(away)}), league)


def test_one_team_equal_by_position_within_tolerance_matches():
    a = T("Northfield", "Southport Ath")
    assert mt.fixture_ok(a, T("Northfield FC", "Southport Athletic"))
    assert mt.fixture_ok(a, T("Northfield", "X", ko=KO + KICKOFF_TOL))
    assert not mt.fixture_ok(a, T("Northfield", "X", ko=KO + KICKOFF_TOL + timedelta(seconds=1)))
    assert not mt.fixture_ok(a, T("Southport Ath", "Northfield"))  # swapped positions
    assert not mt.fixture_ok(a, T("Northfield", "Southport Ath", league="901"))  # another league's fixture
    assert not mt.fixture_ok(T("", "Southport Ath"), T("", "Other"))  # empty names never equal


def test_pairing_needs_same_fotmob_league_or_both_names():
    assert mt.pair_ok(T("Nacional", "A"), T("Nacional", "B"))  # same mapped league: one name is enough
    # two "Nacional" home games at one kickoff in different leagues are not paired
    assert not mt.pair_ok(T("Nacional", "A"), T("Nacional", "B", league="901"))
    assert not mt.pair_ok(T("Nacional", "A", league=None), T("Nacional", "B"))
    assert mt.pair_ok(T("Nacional", "A", league=None), T("Nacional", "A"))  # unmapped: both names equal


def test_match_games_exactly_one_candidate_and_one_claimant():
    cands = [T("A", "B"), T("C", "D"), T("A", "E")]
    out, amb = mt.match_games([[T("C", "X")], [T("A", "Z")], [T("Q", "R")]], cands, mt.fixture_ok)
    assert out == [1, mt.SKIP_AMBIGUOUS, None] and amb == {0, 2}
    out, amb = mt.match_games([[T("A", "X")], [T("Y", "B")]], [T("A", "B")], mt.fixture_ok)
    assert out == [mt.SKIP_AMBIGUOUS, mt.SKIP_AMBIGUOUS] and amb == {0}  # one fixture claimed twice


def test_two_nacional_games_in_different_leagues_are_not_paired():
    pm = mk(game="p1", home="Nacional", away="Alpha", league="tst")
    k = mk("kalshi", game="k1", home="Nacional", away="Beta", league="OTH")
    fixtures = {"900": [fx(home="Nacional", away="Alpha")], "901": [fx("6001", "Nacional", "Beta", league="901")]}
    games = build([pm, k], fixtures)
    assert sorted((g.fixture.id, tuple(m.venue for m in g.markets)) for g in games) == [
        ("5001", ("polymarket",)), ("6001", ("kalshi",))]


def test_venues_paired_and_matched_to_one_fixture():
    pm = mk(home="Northfield FC", away="Southport Athletic")
    k = mk("kalshi", game="TST-X", home="Northfield", away="Southport Ath")
    (g,) = build([pm, k])
    assert g.skip is None and g.fixture.id == "5001" and {m.venue for m in g.markets} == {"polymarket", "kalshi"}
    assert g.can_go_to_et is False


def test_unpaired_venues_matching_one_fixture_are_one_game():
    # no name equal across venues, but each matches the fixture by a different team
    pm = mk(home="Racing Club de Lens", away="FK Bodø/Glimt")
    k = mk("kalshi", game="k", home="Lens", away="Bodoe/Glimt")
    (g,) = build([pm, k], {"900": [fx(home="Lens", away="Bodø/Glimt")], "901": []})
    assert g.skip is None and g.fixture.id == "5001" and {m.venue for m in g.markets} == {"polymarket", "kalshi"}


def test_two_games_of_one_venue_claiming_one_fixture_are_ambiguous():
    games = build([mk(game="a", away="X"), mk(game="b", home="Y")])
    assert [g.skip for g in games] == [mt.SKIP_AMBIGUOUS, mt.SKIP_AMBIGUOUS]


def test_venues_pointing_to_different_fixtures_are_ambiguous():
    pm = mk(home="Northfield", away="Southport")
    k = mk("kalshi", game="k", home="Northfield", away="Other")
    fixtures = {"900": [fx("1", "Northfield", "Nobody"), fx("2", "Someone", "Southport")], "901": []}
    (g,) = build([pm, k], fixtures)
    assert g.skip == mt.SKIP_AMBIGUOUS


def test_game_skip_reasons():
    games = {g.markets[0].game_id: g.skip for g in build([
        mk(game="nofix", home="Nobody", away="Noone"),
        mk(game="unmapped", league="zzz"),
        mk(game="null", league="nul"),
        mk(game="future", skip_reason=mt.SKIP_NOT_A_GAME),
        mk("kalshi", game="loading", league="OTH", ko=KO + timedelta(days=1)),
    ], {"900": [fx()], "901": None})}
    assert games == {"nofix": mt.SKIP_NO_TEAM, "unmapped": mt.SKIP_UNMAPPED, "null": mt.SKIP_NO_LEAGUE,
                     "future": mt.SKIP_NOT_A_GAME, "loading": SKIP_LOADING}


def test_fotmob_team_by_position():
    (g,) = build([mk(family=F.TEAM_TOTAL, team="away", line=0.5)])
    assert g.fotmob_team(g.markets[0]) == "20"


# ---------- extra time ----------

@pytest.mark.parametrize("fm, knockout, advance, expected", [
    (False, None, False, False),  # numbered league round
    (False, False, False, False),
    (None, False, False, False),  # Kalshi says not knockout
    (None, None, False, True),  # unknown
    (True, None, False, True),  # FotMob bracket
    (False, True, False, True),  # Kalshi knockout wins: any sign of a knockout
    (False, None, True, True),  # a to-advance market on a venue
])
def test_can_go_to_et(fm, knockout, advance, expected):
    ms = [mk("kalshi", knockout=knockout)]
    if advance:
        ms.append(mk(family=None, skip_reason=mt.TO_ADVANCE))
    assert mt.can_go_to_et(ms, fx(et=fm)) is expected
    assert mt.can_go_to_et([mk()], None) is True


# ---------- players ----------

def _hist(*players):
    return [Match(id="1", kickoff=NOW, league_id="900", home_id="10", home="N", away_id="20", away="S",
                  players=[PlayerMatch(player_id=i, name=n, team_id=t, started=True) for i, n, t in players],
                  fetched_at=NOW)]


def test_match_player_exact_unique_within_teams():
    h = {"10": _hist(("p1", "Sam Okafor", "10"), ("p2", "Léo Brandt", "10"), ("p3", "Leo Brandt", "10"),
                     ("p5", "Ivo Ruiz", "20")),  # the opponent's players in team 10's matches don't count for 10
         "20": _hist(("p4", "Sam Okafor", "20"), ("p5", "Ivo Ruiz", "20"))}
    assert mt.match_player("SAM OKAFOR", ["10"], h, NO_ALIASES) == "p1"  # p4 played for the other team
    assert mt.match_player("Leo Brandt", ["10"], h, NO_ALIASES) == mt.SKIP_AMBIGUOUS_PLAYER
    assert mt.match_player("S. Okafor", ["10"], h, NO_ALIASES) == mt.SKIP_NO_PLAYER
    assert mt.match_player("S. Okafor", ["10"], h, {"players": {"s okafor": "sam okafor"}}) == "p1"
    assert mt.match_player("Ivo Ruiz", ["10"], h, NO_ALIASES) == mt.SKIP_NO_PLAYER
    assert mt.match_player("Ivo Ruiz", ["10", "20"], h, NO_ALIASES) == "p5"  # no venue team: both searched
    assert mt.match_player("Sam Okafor", ["10", "20"], h, NO_ALIASES) == mt.SKIP_AMBIGUOUS_PLAYER


# ---------- outcome keys and dedupe ----------

def _keys(game):
    return {leg.key[1:]: sorted(f"{m.venue}:{s}" for m, s in leg.contracts) for leg in mt.dedupe(game)}


def test_under_equals_kalshi_no_on_over():
    g = mt.Game([mk(mid="u"), mk("kalshi", mid="o")], fx(), False)
    assert _keys(g) == {("full", "total", None, 2.5, "yes"): ["kalshi:yes", "polymarket:yes"],
                        ("full", "total", None, 2.5, "no"): ["kalshi:no", "polymarket:no"]}


def test_spreads_in_home_terms():
    # Polymarket "Northfield -1.5" market; Kalshi "Southport wins by more than 1.5" (Southport -1.5).
    # Polymarket NO = Southport +1.5 (home margin < 1.5); Kalshi NO = Southport margin <= 1 = home +1.5 YES.
    pm = mk(mid="s", family=F.SPREAD, team="home", line=-1.5)
    k = mk("kalshi", mid="s", family=F.SPREAD, team="away", line=-1.5)
    k2 = mk("kalshi", mid="s2", family=F.SPREAD, team="home", line=-1.5)
    assert _keys(mt.Game([pm, k, k2], fx(), False)) == {
        ("full", "spread", "home", -1.5, "yes"): ["kalshi:yes", "polymarket:yes"],  # home -1.5
        ("full", "spread", "home", -1.5, "no"): ["kalshi:no", "polymarket:no"],  # away +1.5
        ("full", "spread", "home", 1.5, "no"): ["kalshi:yes"],  # away -1.5
        ("full", "spread", "home", 1.5, "yes"): ["kalshi:no"],  # home +1.5
    }


def test_winner_no_merges_across_venues_and_draw_has_no_team():
    ms = [mk(mid="w", family=F.WINNER, team="home", line=None), mk("kalshi", mid="w", family=F.WINNER,
                                                                    team="home", line=None),
          mk(mid="d", family=F.DRAW, line=None, no=None)]
    keys = _keys(mt.Game(ms, fx(), False))
    assert keys[("full", "winner", "home", None, "no")] == ["kalshi:no", "polymarket:no"]
    assert keys[("full", "draw", None, None, "yes")] == ["polymarket:yes"]
    assert ("full", "draw", None, None, "no") not in keys  # no real NO ask = no NO leg


def test_et_families_merge_only_when_the_match_cant_go_to_extra_time():
    ms = [mk(mid="c", family=F.CORNERS, line=9.5), mk("kalshi", mid="c", family=F.CORNERS, line=9.5)]
    assert len(mt.dedupe(mt.Game(ms, fx(), False))) == 2
    assert len(mt.dedupe(mt.Game(ms, fx(), True))) == 4
    totals = [mk(mid="t"), mk("kalshi", mid="t")]
    assert len(mt.dedupe(mt.Game(totals, fx(), True))) == 2  # regulation families still merge


def test_player_markets_never_merged_and_yes_only():
    ms = [mk(mid="p", family=F.PLAYER_GOALS, line=0.5, player="Sam Okafor"),
          mk("kalshi", mid="p", family=F.PLAYER_GOALS, line=0.5, player="Sam Okafor")]
    legs = mt.dedupe(mt.Game(ms, fx(), False))
    assert len(legs) == 2 and all(len(leg.contracts) == 1 and leg.contracts[0][1] == "yes" for leg in legs)


def test_skipped_markets_are_not_legs():
    assert mt.dedupe(mt.Game([mk(family=F.TOTAL, skip_reason="unknown market type: x")], fx(), False)) == []
