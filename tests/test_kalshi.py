import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from sspi.models import Family
from sspi.sources import kalshi

FIX = Path(__file__).parent / "fixtures" / "kalshi"
SERIES = json.loads((FIX / "series.json").read_text())
MILESTONES = json.loads((FIX / "milestones.json").read_text())
EVENTS = json.loads((FIX / "events.json").read_text())
MILESTONE = MILESTONES["milestones"][0]
GAME_EVENTS = [e for e in EVENTS["events"] if e["event_ticker"].endswith("-26DEC12NORSOU")]
FEES = {s["ticker"]: float(s["fee_multiplier"]) for s in SERIES["series"]}
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
N, S = "Northfield", "Southport"
HOME, AWAY = "aaaaaaaa-0000-0000-0000-000000000001", "aaaaaaaa-0000-0000-0000-000000000002"


def parse(events=GAME_EVENTS, milestone=MILESTONE):
    return {m.market_id: m for m in kalshi.parse_game(events, milestone, FEES)}


@pytest.fixture(scope="module")
def parsed():
    return parse()


T = "-26DEC12NORSOU-"
# ticker: (family, period, team, line, yes_label, no_label)
EXPECTED = {
    f"KXTSTGAME{T}NOR": (Family.WINNER, "full", N, None, f"{N} to win", f"{N} not to win"),
    f"KXTSTGAME{T}SOU": (Family.WINNER, "full", S, None, f"{S} to win", f"{S} not to win"),
    f"KXTSTGAME{T}TIE": (Family.DRAW, "full", None, None, "Draw", "No draw"),
    f"KXTST1H{T}SOU": (Family.WINNER, "1h", S, None, f"{S} to win (1st half)", f"{S} not to win (1st half)"),
    f"KXTST2H{T}TIE": (Family.DRAW, "2h", None, None, "Draw (2nd half)", "No draw (2nd half)"),
    f"KXTSTSPREAD{T}NOR2": (Family.SPREAD, "full", N, -1.5, f"{N} -1.5", f"{S} +1.5"),
    f"KXTST1HSPREAD{T}SOU1": (Family.SPREAD, "1h", S, -0.5, f"{S} -0.5 (1st half)", f"{N} +0.5 (1st half)"),
    f"KXTST2HSPREAD{T}NOR2": (Family.SPREAD, "2h", N, -1.5, f"{N} -1.5 (2nd half)", f"{S} +1.5 (2nd half)"),
    f"KXTSTTOTAL{T}3": (Family.TOTAL, "full", None, 2.5, "Over 2.5 goals", "Under 2.5 goals"),
    f"KXTST1HTOTAL{T}1": (Family.TOTAL, "1h", None, 0.5, "Over 0.5 goals (1st half)", "Under 0.5 goals (1st half)"),
    f"KXTST2HTOTAL{T}2": (Family.TOTAL, "2h", None, 1.5, "Over 1.5 goals (2nd half)", "Under 1.5 goals (2nd half)"),
    f"KXTSTBTTS{T}BTTS": (Family.BTTS, "full", None, None, "Both teams to score", "Not both teams to score"),
    f"KXTST1HBTTS{T}BTTS": (Family.BTTS, "1h", None, None, "Both teams to score (1st half)", "Not both teams to score (1st half)"),
    f"KXTST2HBTTS{T}BTTS": (Family.BTTS, "2h", None, None, "Both teams to score (2nd half)", "Not both teams to score (2nd half)"),
    f"KXTSTTEAMTOTAL{T}SOU1": (Family.TEAM_TOTAL, "full", S, 0.5, f"{S} over 0.5 goals", f"{S} under 0.5 goals"),
    f"KXTSTFTTS{T}NOR": (Family.FIRST_TO_SCORE, "full", N, None, f"{N} scores first", f"{N} doesn't score first"),
    f"KXTSTFTTS{T}NONE": (Family.NO_GOAL, "full", None, None, "No goal", "A goal is scored"),
    f"KXTSTCORNERS{T}10": (Family.CORNERS, "full", None, 9.5, "Over 9.5 corners", "Under 9.5 corners"),
    f"KXTSTTCORNERS{T}NOR5": (Family.TEAM_CORNERS, "full", N, 4.5, f"{N} over 4.5 corners", f"{N} under 4.5 corners"),
    f"KXTSTGOAL{T}SOKAFOR1": (Family.PLAYER_GOALS, "full", N, 0.5, "Sam Okafor 1+ goals", "Sam Okafor under 1 goals"),
    f"KXTSTAST{T}LBRANDT1": (Family.PLAYER_ASSISTS, "full", S, 0.5, "Leo Brandt 1+ assists", "Leo Brandt under 1 assists"),
    f"KXTSTSOA{T}SOKAFOR": (Family.PLAYER_SCORE_OR_ASSIST, "full", N, 0.5, "Sam Okafor to score or assist", "Sam Okafor no goal or assist"),
}


@pytest.mark.parametrize("ticker", EXPECTED)
def test_family_period_team_line_labels(parsed, ticker):
    m = parsed[ticker]
    assert (m.family, m.period, m.team, m.line, m.yes_label, m.no_label) == EXPECTED[ticker]
    assert m.skip_reason is None


def test_one_name_pair_and_ids_for_the_whole_game(parsed):
    # FTTS's own title says "Northfield FC vs Southport Athletic"; the GAME event's names win.
    for m in parsed.values():
        assert m.venue == "kalshi"
        assert m.game_id == "TST-26DEC12NORSOU" and m.league == "TST"
        assert (m.home, m.away, m.home_id, m.away_id) == (N, S, HOME, AWAY)
        assert m.kickoff == datetime(2026, 12, 12, 15, tzinfo=UTC)
        assert m.fee_multiplier == 1.0 and m.fee_theta is None
    assert parsed[f"KXTSTFTTS{T}NOR"].team == N


def test_team_ids_and_player(parsed):
    assert parsed[f"KXTSTSPREAD{T}NOR2"].team_id == HOME
    assert parsed[f"KXTSTGAME{T}TIE"].team_id is None
    g = parsed[f"KXTSTGOAL{T}SOKAFOR1"]
    assert (g.player, g.team_id) == ("Sam Okafor", HOME)


def test_names_fall_back_to_first_event_in_fixed_order():
    evs = [copy.deepcopy(e) for e in GAME_EVENTS if e["series_ticker"] != "KXTSTGAME"]
    next(e for e in evs if e["series_ticker"] == "KXTSTTOTAL")["title"] = "Northfield Town vs Southport United: Total Goals"
    ms = parse(evs).values()
    assert {(m.home, m.away) for m in ms} == {("Northfield Town", "Southport United")}
    assert parse(evs)[f"KXTSTTCORNERS{T}NOR5"].team == "Northfield Town"


def test_game_title_disagreeing_with_milestone_home_is_ambiguous():
    evs = copy.deepcopy(GAME_EVENTS)
    evs[0]["title"] = "Southport vs Northfield"
    ms = parse(evs).values()
    assert all(m.skip_reason == "ambiguous home/away" and m.family is None for m in ms)


def test_prices_and_no_ask(parsed):
    m = parsed[f"KXTSTTOTAL{T}3"]
    assert (m.yes_ask, m.yes_bid, m.no_ask) == (0.53, 0.51, 0.49)
    # yes_bid 0 / no_ask 1.00 = no real NO ask -> no NO leg
    m = parsed[f"KXTSTTOTAL{T}6"]
    assert (m.yes_ask, m.yes_bid, m.no_ask) == (0.03, None, None)


def test_rules_text_kept(parsed):
    r = parsed[f"KXTSTGOAL{T}SOKAFOR1"].rules
    assert "extra time" in r and "never enters the game" in r


@pytest.mark.parametrize(
    "ticker,reason",
    [
        (f"KXTSTFIRSTGOAL{T}SOKAFOR", "not a threshold market: first goalscorer"),
        (f"KXTSTSCORE{T}10", "not a threshold market: exact score"),
        (f"KXTST1HSCORE{T}00", "not a threshold market: exact score"),
        (f"KXTSTADVANCE{T}NOR", "not a threshold market: to advance"),
        (f"KXTSTSHOT{T}SOKAFOR3", "unknown market type: KXTSTSHOT"),
        (f"KXTSTTCORNERS{T}XYZ5", "ambiguous team"),
    ],
)
def test_skip_reasons(parsed, ticker, reason):
    assert parsed[ticker].family is None
    assert parsed[ticker].skip_reason == reason


def test_inactive_market_dropped(parsed):
    assert f"KXTSTTOTAL{T}7" not in parsed


# ---------- discovery ----------

class Sleeps(list):
    def __call__(self, s):
        self.append(s)


def handler_for(events_pages=None, milestone=MILESTONE, fail=None):
    pages = events_pages or [EVENTS["events"]]
    calls = {"events": 0, "n": 0}

    def handler(req):
        calls["n"] += 1
        path = req.url.path
        if fail and fail[0] in path and fail[1](calls):
            if fail[2] == "timeout":
                raise httpx.ReadTimeout("slow", request=req)
            return httpx.Response(fail[2])
        if path.endswith("/series"):
            return httpx.Response(200, json=SERIES)
        if path.endswith("/milestones"):
            return httpx.Response(200, json={"milestones": [milestone], "cursor": ""})
        if path.endswith("/events"):
            i = int(req.url.params.get("cursor") or 0)
            calls["events"] += 1
            nxt = str(i + 1) if i + 1 < len(pages) else ""
            return httpx.Response(200, json={"events": pages[i], "cursor": nxt})
        return httpx.Response(404)

    return handler, calls


def run(handler):
    sleeps = Sleeps()
    with httpx.Client(transport=httpx.MockTransport(handler), base_url=kalshi.BASE) as c:
        ms, st = kalshi.discover(c, NOW, sleep=sleeps)
    return ms, st, sleeps


def test_discover_keeps_soccer_game_drops_unmatched_events():
    h, _ = handler_for()
    ms, st, _ = run(h)
    assert st.ok and st.message is None and st.source == "kalshi"
    assert {m.game_id for m in ms} == {"TST-26DEC12NORSOU"}
    assert len(ms) == len(parse())
    assert st.dropped == {"KXTSTTOP": 1}  # futures event: no milestone; basketball never counted


def test_event_paging_follows_cursor_and_stops():
    evs = EVENTS["events"]
    h, calls = handler_for([evs[:10], evs[10:20], evs[20:]])
    ms, _st, _ = run(h)
    assert calls["events"] == 3
    assert len(ms) == len(parse())


@pytest.mark.parametrize("start", [NOW - timedelta(minutes=1), NOW + timedelta(days=7, minutes=1)])
def test_games_outside_window_excluded(start):
    m = copy.deepcopy(MILESTONE)
    m["start_date"] = start.strftime("%Y-%m-%dT%H:%M:%SZ")
    h, _ = handler_for(milestone=m)
    ms, st, _ = run(h)
    assert ms == [] and st.ok
    assert st.dropped == {"KXTSTTOP": 1}


def test_429_retry_after_is_waited_out():
    h, _ = handler_for(fail=("/series", lambda c: c["n"] == 1, 429))
    ms, st, sleeps = run(h)
    assert st.ok and ms
    assert 10 in sleeps  # no Retry-After header -> default 10 s


def test_429_with_retry_after_header():
    state = {"n": 0}
    inner, _ = handler_for()

    def h(req):
        state["n"] += 1
        if state["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "7"})
        return inner(req)

    ms, st, sleeps = run(h)
    assert 7 in sleeps and st.ok and ms


@pytest.mark.parametrize("where,kind", [("/series", 500), ("/milestones", "timeout"), ("/milestones", 500)])
def test_list_failure_gives_error_and_no_rows(where, kind):
    h, _ = handler_for(fail=(where, lambda c: True, kind))
    ms, st, _ = run(h)
    assert ms == [] and st.ok is False and st.message


def test_failed_events_page_keeps_earlier_rows_and_reports_partial():
    evs = EVENTS["events"]
    h, _ = handler_for([evs[:10], evs[10:]], fail=("/events", lambda c: c["events"] >= 1, 500))
    ms, st, _ = run(h)
    assert st.ok and st.message == "partial: events page 2 failed"
    assert 0 < len(ms) < len(parse())


def test_series_split_collision_resolved_by_league():
    assert kalshi.split_series("KXTSTCORNERS", {"TST"}) == ("TST", "CORNERS")
    assert kalshi.split_series("KXTSTTCORNERS", {"TST"}) == ("TST", "TCORNERS")
    assert kalshi.split_series("KXUEL2HTOTAL") == ("UEL", "2HTOTAL")
    assert kalshi.split_series("KXTSTCORNERS", {"TS", "TST"}) is None  # two leagues fit: ambiguous
    assert kalshi.split_series("KXTSTSHOT", {"TST"}) is None


def test_cup_game_reg_time_prefix_is_not_ambiguous():
    # cup ties: GAME sides read "Reg Time: <team>" (seen live 2026-12-09)
    evs = copy.deepcopy(GAME_EVENTS)
    for mk in evs[0]["markets"]:
        mk["yes_sub_title"] = "Reg Time: " + mk["yes_sub_title"]
    ms = parse(evs)
    assert ms[f"KXTSTGAME{T}NOR"].skip_reason is None
    assert ms[f"KXTSTGAME{T}NOR"].team == N


def test_dropped_futures_counted_by_series_ticker_not_a_guessed_split():
    ev = copy.deepcopy(next(e for e in EVENTS["events"] if e["series_ticker"] == "KXTSTTOP"))
    ev.update(series_ticker="KXEPLLAST", event_ticker="KXEPLLAST-26")  # ends in "AST" but is no player series
    h, _ = handler_for([EVENTS["events"] + [ev]])
    series = copy.deepcopy(SERIES)
    series["series"].append({"ticker": "KXEPLLAST", "tags": ["Soccer"], "fee_multiplier": 1})
    inner = h

    def h2(req):
        return httpx.Response(200, json=series) if req.url.path.endswith("/series") else inner(req)

    _, st, _ = run(h2)
    assert st.dropped == {"KXTSTTOP": 1, "KXEPLLAST": 1}


def test_milestone_league_name_and_knockout_flag_carried():
    assert {(m.league_name, m.knockout) for m in parse().values()} == {("Test League", None)}
    ms = copy.deepcopy(MILESTONE)
    ms["details"]["is_ko"] = True
    assert {m.knockout for m in parse(milestone=ms).values()} == {True}
