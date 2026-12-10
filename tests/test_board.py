"""Board assembly (step 6) on synthetic games and histories. Numbers worked out by hand in the comments."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from sspi import board as bd
from sspi import ledger
from sspi.config import MODEL_VERSION
from sspi.matching import Game
from sspi.models import Family, Goal, Market, Match, PlayerMatch, SourceStatus
from sspi.sources.fotmob import Fixture

F = Family
KO = datetime(2026, 12, 12, 15, tzinfo=UTC)
NOW = KO - timedelta(days=1)
HOME, AWAY = "10", "20"
FX = Fixture(id="5001", kickoff=KO, league_id="47", home_id=HOME, home="Northfield", away_id=AWAY, away="Southport",
             can_go_to_et=False)
NO_ALIASES = {"teams": {}, "players": {}}
STATUSES = [SourceStatus(source=s, ok=True, fetched_at=NOW) for s in ("polymarket", "kalshi", "fotmob")]


def market(venue="polymarket", family=F.TEAM_TOTAL, team="home", line=0.5, yes=0.60, bid=0.58, no=None, mid="m",
           **kw):
    pre = venue[0]
    ids = {"home": f"{pre}h", "away": f"{pre}a"}
    return Market(venue=venue, market_id=f"{venue}-{mid}", game_id=f"{venue}-g", kickoff=KO,
                  league="epl" if venue == "polymarket" else "EPL", home="Northfield", away="Southport",
                  home_id=ids["home"], away_id=ids["away"], family=family, period="full", team_id=ids.get(team),
                  team=team, line=line, yes_ask=yes, yes_bid=bid, no_ask=no, yes_label=f"{mid} yes",
                  no_label=f"{mid} no", fee_theta=0.11 if venue == "polymarket" else None,
                  fee_multiplier=1.0 if venue == "kalshi" else None, rules=f"rules {mid}", **kw)


def m(i, home, away, ft, days):
    goals = [Goal(minute=10, team_id=home)] * ft[0] + [Goal(minute=20, team_id=away)] * ft[1]
    return Match(id=str(i), kickoff=KO - timedelta(days=days), league_id="47", competition="Premier League",
                 home_id=home, home=f"T{home}", away_id=away, away=f"T{away}", ft_home=ft[0], ft_away=ft[1],
                 ht_home=0, ht_away=0, goals=goals, corners_home=5, corners_away=5, fetched_at=NOW)


# Northfield (10), at home every match: scored 1-0 in 19, 0-0 in the oldest -> scored 1+ in 19/20, over 2.5 in 0/20.
# Southport (20), at home every match: lost 0-3 in 12 (conceded 1+, 3 goals), 0-0 in 8 -> conceded 1+ 12/20,
# over 2.5 in 12/20. No head-to-head, so the pooled window is 40 matches.
HIST = {
    HOME: [m(100 + i, HOME, "30", (1, 0) if i < 19 else (0, 0), 4 + 7 * i) for i in range(20)],
    AWAY: [m(200 + i, AWAY, "40", (0, 3) if i < 12 else (0, 0), 5 + 7 * i) for i in range(20)],
}


def assemble(markets, incomplete=(), hist=HIST, fixture=FX, skip=None):
    g = Game(markets, fixture, can_go_to_et=False, skip=skip)
    return bd.assemble([g], hist, set(incomplete), {}, STATUSES, NOW, NO_ALIASES)


def legs(out):
    return {leg["label"]: leg for leg in out["board"]["legs"]}


def test_team_leg_blend_and_cheapest_of_two_venues():
    out = assemble([market("polymarket", yes=0.60, mid="p"), market("kalshi", yes=0.62, bid=0.60, mid="k")])
    (leg,) = out["board"]["legs"]
    # SPEC 7.3 worked example: s_t = (19 + 8)/30 = 0.9, s_o = (12 + 6)/30 = 0.6 -> p_adj 0.75; p_raw (0.95+0.6)/2
    assert leg["p_adj"] == pytest.approx(0.75) and leg["p_raw"] == pytest.approx(0.775) and leg["n"] == 20
    assert (leg["team_h"], leg["team_n"], leg["opp_h"], leg["opp_n"]) == (19, 20, 12, 20)
    # Polymarket 0.60 + 0.11*0.6*0.4 = 0.6264; Kalshi 0.62 + 0.07*0.62*0.38 = 0.636492 -> Polymarket
    assert [c["venue"] for c in leg["contracts"]] == ["polymarket", "kalshi"] and leg["best"] == 0
    assert leg["contracts"][0]["cost"] == pytest.approx(0.6264)
    assert leg["contracts"][1]["cost"] == pytest.approx(0.636492)
    assert leg["edge_adj"] == pytest.approx(0.75 - 0.6264) and leg["edge_raw"] == pytest.approx(0.775 - 0.6264)
    assert leg["class"] == "risky"   # p_adj 0.75 passes (float-safe), but p_raw 0.775 < 0.80
    assert leg["streak"] == 19 and leg["last10"] == [True] * 10
    assert leg["contracts"][0]["fetched_at"] == NOW.isoformat()
    assert out["matches"]["5001"]["game"]["polymarket"] == "polymarket-g"  # live price layer fetches this slug


def test_no_leg_priced_at_the_venue_no_ask():
    out = assemble([market("polymarket", yes=0.60, no=0.41, mid="p")])
    leg = legs(out)["p no"]
    # team 1/20 -> 1 - s(19, 20) = 0.1; mirror 8/20 -> 1 - s(12, 20) = 0.4 -> p_adj 0.25 = 1 - 0.75 (yes leg)
    assert leg["p_adj"] == pytest.approx(0.25) and leg["p_raw"] == pytest.approx(0.225)
    assert leg["side"] == "no" and leg["contracts"][0]["ask"] == 0.41
    assert leg["contracts"][0]["cost"] == pytest.approx(0.41 + 0.11 * 0.41 * 0.59)  # 0.436609
    assert leg["class"] == "risky" and leg["flag"] == "orange"   # 5% vs 40% disagree by 35 points


def test_pooled_leg():
    out = assemble([market("polymarket", family=F.TOTAL, team=None, line=2.5, yes=0.30, mid="t")])
    leg = legs(out)["t yes"]
    # over 2.5: Northfield 0/20, Southport 12/20, pooled 12/40 -> p_raw 0.3, 1 - s(28, 40) = 1 - (28 + 7)/50 = 0.3
    assert (leg["n"], leg["p_raw"], leg["p_adj"]) == (40, pytest.approx(0.3), pytest.approx(0.3))
    assert (leg["team_h"], leg["team_n"], leg["opp_h"], leg["opp_n"]) == (0, 20, 12, 20)


def test_every_published_leg_and_its_complement_sum_to_one():
    # both sides of: a winner (team leg), team totals home and away (team + mirror), a spread with a home and an
    # away contract on one key, totals at two lines (pooled), plus BTTS (pooled)
    w = dict(yes=0.40, bid=0.38, no=0.62)
    out = assemble([market(family=F.WINNER, line=None, mid="w", **w),
                    market(family=F.TEAM_TOTAL, line=0.5, mid="th", **w),
                    market(family=F.TEAM_TOTAL, team="away", line=1.5, mid="ta", **w),
                    market(family=F.SPREAD, line=-1.5, mid="sh", **w),
                    market("kalshi", family=F.SPREAD, team="away", line=1.5, mid="sa", yes=0.60, bid=0.58),
                    market(family=F.TOTAL, team=None, line=2.5, mid="t25", **w),
                    market(family=F.TOTAL, team=None, line=0.5, mid="t05", **w),
                    market(family=F.BTTS, team=None, line=None, mid="b", **w)])
    by_key = {leg["key"]: leg for leg in out["board"]["legs"]}
    pairs = [(leg, by_key.get(leg["key"][:-4] + "|no")) for k, leg in by_key.items() if k.endswith("|yes")]
    pairs = [(a, b) for a, b in pairs if b]
    assert len(pairs) >= 6, sorted(by_key)
    for a, b in pairs:
        assert a["p_adj"] + b["p_adj"] == pytest.approx(1, abs=1e-9), a["key"]
        assert a["p_raw"] + b["p_raw"] == pytest.approx(1, abs=1e-9), a["key"]


def test_player_leg_keeps_the_one_sided_shrink():
    # Ann Striker started Northfield's last 14 matches (absent before) and scored 2+ in 1 of them
    hist = {**HIST, HOME: [x.model_copy(update={"players": [PlayerMatch(
        player_id="p1", name="Ann Striker", team_id=HOME, started=True, goals=2 if i == 0 else 0, assists=0)]
        if i < 14 else []}) for i, x in enumerate(HIST[HOME])]}
    out = assemble([market(family=F.PLAYER_GOALS, line=1.5, player="Ann Striker", yes=0.03, bid=0.02, mid="pg")],
                   hist=hist)
    leg = legs(out)["pg yes"]
    assert (leg["n"], leg["p_raw"]) == (14, pytest.approx(1 / 14))
    assert leg["p_adj"] == pytest.approx(1 / 14)   # 0.071, not 1 - s(13, 14) = 0.125


def test_empty_book_is_never_chosen():
    # Polymarket 0.60 with a 0.55 spread is cheaper (0.6264) but has no usable price: Kalshi 0.62 is chosen
    out = assemble([market("polymarket", yes=0.60, bid=0.05, mid="p"), market("kalshi", yes=0.62, bid=0.60, mid="k")])
    (leg,) = out["board"]["legs"]
    assert leg["best"] == 1 and leg["edge_adj"] == pytest.approx(0.1135)  # 0.75 - 0.636492, rounded to 4
    assert "no_usable_price" not in [f["code"] for f in leg["flags"]]


def test_leg_with_only_empty_books_is_thin_with_no_chosen_contract():
    # the 2026-12-09 case: one Kalshi contract, YES ask 0.98, no bid
    out = assemble([market("kalshi", yes=0.98, bid=None, mid="k")])
    (leg,) = out["board"]["legs"]
    assert leg["class"] == "thin" and leg["best"] is None
    assert leg["edge_adj"] is None and leg["edge_raw"] is None
    assert [f["code"] for f in leg["flags"] if f["level"] == "grey"] == ["no_usable_price"]
    assert "no usable price: ask 0.98, no bid" in [f["text"] for f in leg["flags"]]
    assert not [f for f in leg["flags"] if f["code"] in ("wide_spread", "big_edge")]


def test_skips_no_ask_loading_and_player():
    out = assemble([market("kalshi", family=F.WINNER, line=None, yes=None, bid=None, mid="w"),
                    market("polymarket", family=F.TOTAL, team=None, line=2.5, mid="t"),
                    market("polymarket", family=F.PLAYER_GOALS, line=0.5, player="Nobody", mid="pg")],
                   incomplete={AWAY})
    reasons = {i["label"]: i["reason"] for i in out["skipped"]["items"]}
    # the player's team (home) is complete, so the player is looked up and isn't found
    assert reasons == {"w yes": "no ask", "t yes": "history loading", "pg yes": "no stats match: player"}
    assert out["board"]["legs"] == []
    out = assemble([market("polymarket", family=F.PLAYER_GOALS, line=0.5, player="Nobody", mid="pg")],
                   incomplete={HOME})
    assert out["skipped"]["counts"] == {"history loading": 1}


def test_whole_game_and_market_skips():
    g1 = Game([market(mid="a"), market(mid="b")], skip="league not mapped")
    m2 = market(mid="c", skip_reason="not a threshold market: exact score")
    g2 = Game([m2, market(mid="d")], FX, can_go_to_et=False)
    out = bd.assemble([g1, g2], HIST, set(), {}, STATUSES, NOW, NO_ALIASES)
    assert out["skipped"]["counts"] == {"league not mapped": 2, "not a threshold market: exact score": 1}


@pytest.mark.parametrize("p_adj,p_raw,n,major,over,capped,expected", [
    (0.75, 0.80, 8, True, False, False, "safe"),
    (0.749, 0.90, 20, True, False, False, "risky"),   # p_adj below 0.75
    (0.90, 0.79, 20, True, False, False, "risky"),    # raw below 0.80
    (0.90, 0.95, 7, True, False, False, "thin"),      # under 8 games
    (0.90, 0.95, 20, True, True, False, "over_price"),
    (0.90, 0.90, 10, False, False, False, "safe"),    # obscure: >= 90% over >= 10
    (0.90, 0.89, 30, False, False, False, None),      # obscure below 90%: Skipped
    (0.95, 1.00, 9, False, False, False, None),       # obscure under 10 games
    (0.90, 0.95, 20, True, False, True, "risky"),     # records from different leagues: risky at most
    (0.90, 0.95, 7, True, False, True, "thin"),
    (0.90, 0.95, 20, False, False, True, None),       # obscure legs are never risky: Skipped
])
def test_classify(p_adj, p_raw, n, major, over, capped, expected):
    assert bd.classify(p_adj, p_raw, n, major, over, capped) == expected


def test_over_price_boundary_is_the_chosen_ask_above_max_price():
    at = legs(assemble([market(yes=0.95, bid=0.94, mid="at")]))["at yes"]
    above = legs(assemble([market(yes=0.96, bid=0.95, mid="up")]))["up yes"]
    assert at["class"] != "over_price" and above["class"] == "over_price"


def test_kalshi_player_goal_legs_carry_the_own_goal_flag_polymarket_ones_do_not():
    hist = {**HIST, HOME: [x.model_copy(update={"players": [PlayerMatch(
        player_id="p1", name="Ann Striker", team_id=HOME, started=True, goals=1 if i < 10 else 0, assists=0)]})
        for i, x in enumerate(HIST[HOME])]}
    pg = dict(family=F.PLAYER_GOALS, line=0.5, player="Ann Striker", yes=0.40, bid=0.39)
    out = legs(assemble([market(mid="pm", **pg), market(venue="kalshi", mid="ks", **pg)], hist=hist))
    codes = {k: {f["code"] for f in out[k]["flags"]} for k in ("pm yes", "ks yes")}
    assert "own_goal_rule" in codes["ks yes"] and "own_goal_rule" not in codes["pm yes"]


def test_primary_league_skips_cups_and_european_matches():
    def c(i, league, comp):
        return m(i, HOME, "30", (1, 0), i).model_copy(update={"league_id": league, "competition": comp})
    ms = [c(1, "42", "Champions League")] * 5 + [c(2, "133", "EFL Cup")] * 4 + [c(3, "47", "Premier League")] * 3 \
        + [c(4, "132", "FA Cup")] * 2
    assert bd.primary_league(ms) == ("47", "Premier League")
    assert bd.primary_league([c(1, "42", "Champions League")]) is None


def test_different_primary_leagues_flag_and_cap_safe_legs():
    # Southport's matches are LaLiga: every team and pooled leg gets the orange flag and can't be safe
    hist = {HOME: HIST[HOME], AWAY: [x.model_copy(update={"league_id": "87", "competition": "LaLiga"})
                                     for x in HIST[AWAY]]}
    out = assemble([market("polymarket", yes=0.60, mid="p"),
                    market("polymarket", family=F.TOTAL, team=None, line=4.5, yes=0.08, bid=0.07, no=0.93, mid="u")],
                   hist=hist)
    by = legs(out)
    assert [f["code"] for f in by["p yes"]["flags"]][:1] == ["different_leagues"]
    under = by["u no"]   # under 4.5: 40/40 -> p_adj (40 + 8)/50 = 0.96, raw 1.0: safe on its numbers
    assert under["class"] == "risky" and under["flag"] == "orange"
    assert legs(assemble([market("polymarket", family=F.TOTAL, team=None, line=4.5, yes=0.08, bid=0.07, no=0.93,
                                 mid="u")]))["u no"]["class"] == "safe"   # same league: not capped


def test_match_file_lists_each_match_once_and_legs_reference_them(tmp_path):
    out = assemble([market("polymarket", yes=0.60, mid="p", no=0.41),
                    market("polymarket", family=F.TOTAL, team=None, line=2.5, yes=0.30, mid="t")])
    mf = out["matches"]["5001"]
    home_rows, away_rows = mf["matches"]
    assert len(home_rows) == 20 and len(away_rows) == 20   # once each, shared by every leg
    assert home_rows[0] == {"date": "2026-12-08", "opponent": "T30", "ha": "H", "competition": "Premier League",
                            "score": "1-0", "ht": "0-0", "corners": "5-5"}
    assert away_rows[0]["score"] == "0-3"   # Southport's side
    by = {leg["label"]: leg for leg in mf["legs"]}
    w = by["p yes"]["window"]
    assert w["team"]["refs"][:2] == [[0, 0], [0, 1]] and w["team"]["hits"][:2] == [True, True]
    assert w["opp"]["refs"][0] == [1, 0] and w["opp"]["hits"][0] is True   # Southport conceded 3
    pooled = by["t yes"]["window"]["team"]
    assert pooled["refs"][:2] == [[0, 0], [1, 0]] and len(pooled["refs"]) == 40   # newest first, both tables
    assert mf["rules"][by["p yes"]["contracts"][0]["rules"]] == "rules p"
    assert by["p no"]["contracts"][0]["rules"] == by["p yes"]["contracts"][0]["rules"]   # same text stored once
    assert w["team"]["values"][:2] == ["1", "1"] and w["opp"]["values"][0] == "3"   # goals vs the 0.5 line
    # 7.3 worked example: 19/20 -> (19 + 8)/30 = 0.900, 12/20 -> (12 + 6)/30 = 0.600, blend 0.750
    c = by["p yes"]["components"]
    assert (c["team_s"], c["opp_s"], c["w"]) == (pytest.approx(0.9), pytest.approx(0.6), 0.5)
    assert abs(c["w"] * c["team_s"] + (1 - c["w"]) * c["opp_s"] - by["p yes"]["p_adj"]) < 1e-12
    assert "components" not in by["t yes"]   # pooled: p_adj = s(h, n), nothing to blend
    assert "components" not in legs(out)["p yes"]   # detail only, the day file is unchanged
    assert mf["h2h"] == []   # Northfield and Southport never met in the synthetic windows
    form = mf["form"][HOME]["scored 1+"]
    assert (form["h"], form["n"]) == (19, 20)
    text = json.dumps(out)
    for raw in ('"players"', '"goals"', '"lineup"', '"ft_home"', '"corners_home"'):
        assert raw not in text


def test_h2h_lists_each_meeting_once_newest_first():
    # meeting 900 (newest, in both windows) and 901 (only in Southport's window, Northfield's shortened to 19)
    meet = m(900, HOME, AWAY, (2, 1), 1)
    old = m(901, AWAY, HOME, (0, 0), 200)
    hist = {HOME: [meet] + HIST[HOME][:18], AWAY: [meet] + HIST[AWAY][:18] + [old]}
    mf = assemble([market("polymarket", yes=0.60, mid="p", no=0.41)], hist=hist)["matches"]["5001"]
    assert mf["h2h"] == [[0, 0], [1, 19]]
    assert mf["matches"][0][0]["score"] == "2-1" and mf["matches"][1][19]["ha"] == "H"


def test_write_creates_files_and_clears_stale_ones(tmp_path):
    (tmp_path / "match").mkdir()
    (tmp_path / "match" / "old.json").write_text("{}")
    (tmp_path / "board.json").write_text("{}")   # pre-split layout
    (tmp_path / "league").mkdir()   # league cards are no longer published
    late = FX.model_copy(update={"id": "5002", "kickoff": datetime(2026, 12, 13, 3, tzinfo=UTC)})  # 22:00 ET Dec 12
    g1, g2 = Game([market(mid="p")], FX, can_go_to_et=False), Game([market(mid="q")], late, can_go_to_et=False)
    bd.write(bd.assemble([g1, g2], HIST, set(), {}, STATUSES, NOW, NO_ALIASES), tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["board", "match", "skipped.json"]
    assert sorted(p.name for p in (tmp_path / "match").iterdir()) == ["5001.json", "5002.json"]
    assert sorted(p.name for p in (tmp_path / "board").iterdir()) == ["2026-12-12.json", "index.json"]
    index = json.loads((tmp_path / "board" / "index.json").read_text())
    assert [s["source"] for s in index["sources"]] == ["polymarket", "kalshi", "fotmob"]
    assert index["games"][0]["home"] == {"id": HOME, "name": "Northfield", "abbr": "NOR"}
    assert index["dates"] == [{"date": "2026-12-12", "games": 2, "legs": 2}]   # both are Dec 12 in New York
    assert index["model_version"] == MODEL_VERSION
    assert index["thresholds"]["SAFE_P_MIN"] == 0.75 and index["thresholds"]["LOW_P"] == 0.2
    assert "47" in index["major_leagues"]
    day = json.loads((tmp_path / "board" / "2026-12-12.json").read_text())
    assert [leg["game"] for leg in day["legs"]] == ["5001", "5002"]


def test_ledger_records_and_grades_assembled_legs():
    """Assemble -> ledger: every class recorded with the grading ids; Northfield over 0.5 hits in a 1-0 win."""
    out = assemble([market(mid="p", yes=0.60, no=0.42)])
    rows = []
    assert ledger.record(rows, out["board"]["legs"]) == (2, 0)   # YES and NO side
    yes = next(r for r in rows if r["side"] == "yes")
    assert (yes["team_id"], yes["player_id"], yes["incl_et"], yes["leagues"]) == (HOME, None, False, ["47", "47"])
    assert yes["last_pre_kickoff"]["model_version"] == MODEL_VERSION
    played = m("5001", HOME, AWAY, (1, 0), 0)
    ledger.grade(rows, lambda _: played, KO + timedelta(hours=4))
    assert {r["side"]: r["result"] for r in rows} == {"yes": "hit", "no": "miss"}


def test_fill_needed():
    # EARLY_SKIP_HOURS = 36: fill when a game is close or any team's history is incomplete
    assert bd.fill_needed([NOW + timedelta(hours=36)], NOW, incomplete=False)
    assert not bd.fill_needed([NOW + timedelta(hours=36, minutes=1)], NOW, incomplete=False)
    assert bd.fill_needed([NOW + timedelta(days=5)], NOW, incomplete=True)   # first fill keeps going on quiet days
    assert not bd.fill_needed([], NOW, incomplete=False)


def test_abbreviation_normalization_and_overrides():
    """Accents, numeric tokens and club-form tokens are dropped before the rule or an override applies."""
    assert bd._abbr_candidates("Bayer 04 Leverkusen") == ["LEV"]  # override on "bayer leverkusen"
    assert bd._abbr_candidates("Stade Rennais FC 1901") == ["REN"]  # override on "stade rennais"
    assert bd._abbr_candidates("FC Internazionale Milano") == ["INT"]
    assert bd._abbr_candidates("Bayern München") == ["BAY"]
    assert bd._abbr_candidates("VfB Stuttgart")[0] == "STU"
    assert bd._abbr_candidates("Real Betis")[:2] == ["REA", "RBE"]  # first word, then first letter + next word


def test_abbreviations_unique_and_readable():
    teams = {"1": "Real Betis", "2": "Real Sociedad", "3": "Real Madrid", "4": "Manchester United",
             "5": "Manchester City", "6": "Paris Saint-Germain FC", "7": "Paris FC", "8": "BV Borussia 09 Dortmund",
             "9": "Borussia Mönchengladbach", "10": "Borac Banja Luka", "11": "Lille", "12": "Lillestrøm",
             "13": "Union Berlin", "14": "Union St.Gilloise", "15": "Leeds United", "16": "Levante",
             "17": "Bayer 04 Leverkusen", "18": "Monaco", "19": "Monza"}
    got = bd.abbreviations(teams)
    assert len(set(got.values())) == len(teams)
    # the REA collision: all three Reals move to first letter + two of the next word (Real Madrid by override)
    assert [got[i] for i in "123"] == ["RBE", "RSO", "RMA"]
    assert [got[i] for i in ("4", "5", "6", "7", "8", "9", "10")] == ["MUN", "MCI", "PSG", "PAR", "BVB", "BMG", "BOR"]
    assert [got[i] for i in ("11", "12", "13", "14")] == ["LIL", "LST", "UBE", "UST"]
    # Leeds keeps its first choice: Levante, pushed off LEV by Leverkusen's override, moves on instead
    assert [got[i] for i in ("15", "16", "17")] == ["LEE", "LVN", "LEV"]
    assert [got[i] for i in ("18", "19")] == ["MNC", "MNZ"]


def test_abbreviations_ignore_input_order_and_break_exact_ties_by_id():
    teams = {"30": "Northfield", "4": "Northfield", "200": "Northern", "7": "Southport"}
    got = bd.abbreviations(teams)
    assert got == bd.abbreviations(dict(reversed(list(teams.items()))))
    assert len(set(got.values())) == 4 and got["7"] == "SOU"
    two_overrides = bd.abbreviations({"9": "Inter", "1": "FC Internazionale Milano"})
    assert two_overrides == {"1": "INT", "9": "IN2"}  # nobody can move: lowest id keeps it
