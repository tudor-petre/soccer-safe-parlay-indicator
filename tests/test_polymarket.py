import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from sspi.models import Family
from sspi.sources import polymarket

FIX = Path(__file__).parent / "fixtures" / "polymarket"
EVENT = json.loads((FIX / "event.json").read_text())["event"]
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
N, S = "Northfield FC", "Southport Athletic"


def by_id(markets):
    return {m.market_id.split("-2026-12-12-")[1]: m for m in markets}


@pytest.fixture(scope="module")
def parsed():
    return by_id(polymarket.parse_event(EVENT))


# key: (family, period, team, line, yes_label, no_label)
EXPECTED = {
    "nor": (Family.WINNER, "full", N, None, f"{N} to win", f"{N} not to win"),
    "draw": (Family.DRAW, "full", None, None, "Draw", "No draw"),
    "fh-sou": (Family.WINNER, "1h", S, None, f"{S} to win (1st half)", f"{S} not to win (1st half)"),
    "sh-draw": (Family.DRAW, "2h", None, None, "Draw (2nd half)", "No draw (2nd half)"),
    "pos-1pt5": (Family.SPREAD, "full", S, 1.5, f"{S} +1.5", f"{N} -1.5"),
    "fh-neg-0pt5": (Family.SPREAD, "1h", N, -0.5, f"{N} -0.5 (1st half)", f"{S} +0.5 (1st half)"),
    "sh-neg-1pt5": (Family.SPREAD, "2h", N, -1.5, f"{N} -1.5 (2nd half)", f"{S} +1.5 (2nd half)"),
    "2pt5": (Family.TOTAL, "full", None, 2.5, "Over 2.5 goals", "Under 2.5 goals"),
    "fh-0pt5": (Family.TOTAL, "1h", None, 0.5, "Over 0.5 goals (1st half)", "Under 0.5 goals (1st half)"),
    "sh-1pt5": (Family.TOTAL, "2h", None, 1.5, "Over 1.5 goals (2nd half)", "Under 1.5 goals (2nd half)"),
    "ttg-nor-0pt5": (Family.TEAM_TOTAL, "full", N, 0.5, f"{N} over 0.5 goals", f"{N} under 0.5 goals"),
    "ttg-fh-sou-0pt5": (Family.TEAM_TOTAL, "1h", S, 0.5, f"{S} over 0.5 goals (1st half)", f"{S} under 0.5 goals (1st half)"),
    "btts": (Family.BTTS, "full", None, None, "Both teams to score", "Not both teams to score"),
    "fh-btts": (Family.BTTS, "1h", None, None, "Both teams to score (1st half)", "Not both teams to score (1st half)"),
    "sh-btts": (Family.BTTS, "2h", None, None, "Both teams to score (2nd half)", "Not both teams to score (2nd half)"),
    "cor-all-gt9pt5": (Family.CORNERS, "full", None, 9.5, "Over 9.5 corners", "Under 9.5 corners"),
    "ftts-nor": (Family.FIRST_TO_SCORE, "full", N, None, f"{N} scores first", f"{N} doesn't score first"),
    "ftts-none": (Family.NO_GOAL, "full", None, None, "No goal", "A goal is scored"),
    "fh-ftts-sou": (Family.FIRST_TO_SCORE, "1h", S, None, f"{S} scores first (1st half)", f"{S} doesn't score first (1st half)"),
    "sh-ftts-nor": (Family.FIRST_TO_SCORE, "2h", N, None, f"{N} scores first (2nd half)", f"{N} doesn't score first (2nd half)"),
    "g-tstsamoka-gte1": (Family.PLAYER_GOALS, "full", N, 0.5, "Sam Okafor 1+ goals", "Sam Okafor under 1 goals"),
    "g-tstleobra-gte2": (Family.PLAYER_GOALS, "full", S, 1.5, "Leo Brandt 2+ goals", "Leo Brandt under 2 goals"),
}


@pytest.mark.parametrize("key", EXPECTED)
def test_family_period_team_line_labels(parsed, key):
    m = parsed[key]
    assert (m.family, m.period, m.team, m.line, m.yes_label, m.no_label) == EXPECTED[key]
    assert m.skip_reason is None


def test_game_fields_on_every_market(parsed):
    for m in parsed.values():
        assert m.venue == "polymarket"
        assert m.game_id == "tst-nor-sou-2026-12-12"
        assert m.league == "tst"
        assert (m.home, m.away, m.home_id, m.away_id) == (N, S, "9001", "9002")
        assert m.kickoff == datetime(2026, 12, 12, 15, tzinfo=UTC)
        assert m.fee_theta == 0.11 and m.fee_multiplier is None


def test_team_ids_and_player(parsed):
    assert parsed["pos-1pt5"].team_id == "9002"
    assert parsed["draw"].team_id is None
    assert parsed["g-tstsamoka-gte1"].player == "Sam Okafor"
    assert parsed["g-tstsamoka-gte1"].team_id == "9001"


def test_prices_and_no_ask(parsed):
    m = parsed["nor"]
    assert (m.yes_ask, m.yes_bid, m.no_ask) == (0.55, 0.53, 0.47)
    # no YES bid -> venue publishes no NO quote -> no NO leg
    assert (parsed["btts"].yes_bid, parsed["btts"].no_ask) == (None, None)
    # no YES ask, NO ask present
    assert (parsed["fh-btts"].yes_ask, parsed["fh-btts"].no_ask) == (None, 0.91)


def test_rules_text_kept(parsed):
    assert "90 minutes plus stoppage time" in parsed["2pt5"].rules


@pytest.mark.parametrize(
    "key,reason",
    [
        ("exact-score-1-0", "not a threshold market: exact score"),
        ("fh-exact-score-0-0", "not a threshold market: exact score"),
        ("adv-nor", "not a threshold market: to advance"),
        ("cards-gt3pt5", "unknown market type: soccer_game_total_cards"),
    ],
)
def test_skip_reasons(parsed, key, reason):
    assert parsed[key].family is None
    assert parsed[key].skip_reason == reason


def test_closed_market_dropped(parsed):
    assert "4pt5" not in parsed
    assert len(parsed) == 26


def test_spread_line_mismatch_is_skipped_not_guessed():
    ev = copy.deepcopy(EVENT)
    ev["markets"] = [m for m in ev["markets"] if m["id"] == "5"]
    ev["markets"][0]["line"] = 2.5
    (m,) = polymarket.parse_event(ev)
    assert m.family is None and m.skip_reason.startswith("spread line")


def test_home_away_order_disagreeing_with_title_skips_game():
    ev = copy.deepcopy(EVENT)
    ev["title"] = "Southport Athletic vs. Northfield FC"
    ms = polymarket.parse_event(ev)
    assert ms and all(m.skip_reason == "ambiguous home/away" and m.family is None for m in ms)


def test_home_away_order_ignores_accents_and_case():
    ev = copy.deepcopy(EVENT)
    ev["title"] = "NORTHFÏELD FC vs. southport athletic"
    ev["teams"][0]["name"] = "Northfield FC"
    assert all(m.skip_reason != "ambiguous home/away" for m in polymarket.parse_event(ev))


# ---------- discovery ----------

def listed(slug, start, closed=False, full=False):
    """A tag-list event: only the winner market is listed; full=True means the venue has more."""
    ev = copy.deepcopy(EVENT)
    ev.update(slug=slug, startDate=start, closed=closed)
    ev["markets"] = ev["markets"][:1]
    ev["marketCounts"] = {"numMarkets": 27 if full else 1}
    return ev


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler), base_url=polymarket.BASE)


class Sleeps(list):
    def __call__(self, s):
        self.append(s)


def run(handler):
    sleeps = Sleeps()
    with make_client(handler) as c:
        ms, st = polymarket.discover(c, NOW, sleep=sleeps)
    return ms, st, sleeps


def test_paging_stops_on_short_page():
    calls = []

    def handler(req):
        calls.append(req.url.params["offset"])
        off = int(req.url.params["offset"])
        n = 100 if off == 0 else 3
        evs = [listed(f"g{off + i}", iso(NOW + timedelta(days=1))) for i in range(n)]
        return httpx.Response(200, json={"events": evs})

    ms, st, _ = run(handler)
    assert calls == ["0", "100"]
    assert st.ok and st.message is None
    assert len({m.game_id for m in ms}) == 103


def test_window_excludes_kicked_off_closed_and_far_games():
    evs = [
        listed("started", iso(NOW - timedelta(minutes=5))),
        listed("closed", iso(NOW + timedelta(days=1)), closed=True),
        listed("far", iso(NOW + timedelta(days=7, minutes=1))),
        listed("soon", iso(NOW + timedelta(hours=2))),
        listed("edge", iso(NOW + timedelta(days=7))),
    ]
    ms, _st, _ = run(lambda req: httpx.Response(200, json={"events": evs}))
    assert {m.game_id for m in ms} == {"soon", "edge"}
    assert all(m.kickoff.tzinfo == UTC for m in ms)


def test_slug_call_only_when_more_markets_exist():
    paths = []

    def handler(req):
        paths.append(req.url.path)
        if req.url.path.startswith("/v1/events/slug/"):
            return httpx.Response(200, json={"event": EVENT})
        evs = [listed("small", iso(NOW + timedelta(days=1))), listed("tst-nor-sou-2026-12-12", iso(NOW + timedelta(days=2)), full=True)]
        return httpx.Response(200, json={"events": evs})

    ms, _st, _ = run(handler)
    assert paths.count("/v1/events/slug/tst-nor-sou-2026-12-12") == 1
    assert len([p for p in paths if p.startswith("/v1/")]) == 1
    assert sum(m.game_id == "small" for m in ms) == 1
    assert sum(m.game_id == "tst-nor-sou-2026-12-12" for m in ms) == 26


def test_429_retry_after_is_waited_out():
    state = {"n": 0}

    def handler(req):
        state["n"] += 1
        if state["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "10"})
        return httpx.Response(200, json={"events": [listed("soon", iso(NOW + timedelta(hours=2)))]})

    ms, st, sleeps = run(handler)
    assert 10 in sleeps
    assert st.ok and len(ms) == 1


@pytest.mark.parametrize("fail", ["500", "timeout"])
def test_list_failure_gives_error_and_no_rows(fail):
    def handler(req):
        if fail == "timeout":
            raise httpx.ReadTimeout("slow", request=req)
        return httpx.Response(500)

    ms, st, _ = run(handler)
    assert ms == [] and st.ok is False and st.message
    assert st.source == "polymarket"


def test_failed_slug_call_drops_only_that_game():
    def handler(req):
        if req.url.path.startswith("/v1/events/slug/"):
            return httpx.Response(500)
        evs = [listed("small", iso(NOW + timedelta(days=1))), listed("big", iso(NOW + timedelta(days=2)), full=True)]
        return httpx.Response(200, json={"events": evs})

    ms, st, _ = run(handler)
    assert {m.game_id for m in ms} == {"small"}
    assert st.ok and st.message == "partial: 1 games failed"


def test_home_away_order_transliterates_nordic_and_polish_letters():
    ev = copy.deepcopy(EVENT)
    ev["teams"][0]["name"], ev["teams"][1]["name"] = "FK Bodø/Glimt", "Jagiellonia Białystok"
    ev["title"] = "FK Bodo/Glimt vs. Jagiellonia Bialystok"
    assert all(m.skip_reason != "ambiguous home/away" for m in polymarket.parse_event(ev))
    assert polymarket.fold("FC Nordsjælland Kasımpaşa") == "fc nordsjaelland kasimpasa"


def test_futures_with_more_than_two_teams_are_not_a_game():
    ev = copy.deepcopy(EVENT)
    ev["teams"] = ev["teams"] + [{"id": 3, "name": "Third FC"}]
    ms = polymarket.parse_event(ev)
    assert ms and all(m.skip_reason == "not a game" and m.family is None for m in ms)


def test_league_label_carried():
    assert {m.league_name for m in polymarket.parse_event(EVENT)} == {"TST"}
