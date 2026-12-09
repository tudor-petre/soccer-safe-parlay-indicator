"""FotMob client: parsers, cache, window, budget, block handling. Synthetic pages only, HTTP mocked."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from sspi.models import Match
from sspi.sources import fotmob
from sspi.sources._http import Throttle

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
N, S = ("1", "Northfield"), ("2", "Southport")


def _stat(key, home, away):
    return {"key": key, "stats": [home, away]}


def _period(corners):
    return {"stats": [{"title": "Top stats", "stats": [_stat("corners", *corners)]}]}


def _player(pid, name, sub_in=None):
    perf = {"substitutionEvents": [{"time": sub_in, "type": "subIn"}]} if sub_in else {}
    return {"id": int(pid), "name": name, "performance": perf}


def _pstats(gk=False, **vals):
    return {"isGoalkeeper": gk, "stats": [{"title": "Top stats",
                                            "stats": {k: {"key": k, "stat": {"value": v}} for k, v in vals.items()}}]}


def _goal(time, home, pid, own=False, added=None):
    return {"type": "Goal", "time": time, "overloadTime": added, "isHome": home, "ownGoal": own or None,
            "player": {"id": int(pid), "name": f"P{pid}"}, "isPenaltyShootoutEvent": False}


def _half(short, h, a):
    return {"type": "Half", "halfStrShort": short, "homeScore": h, "awayScore": a}


def match_pp(mid="101", home=N, away=S, kickoff="2026-11-01T15:00:00.000Z", coverage="xG", league=47,
             et=False, finished=True):
    """Full coverage: N 2-1 S (HT 2-0), one N goal is an S own goal; extra time adds a 100' N goal."""
    events = [_goal(30, True, "12"), _goal(45, True, "22", own=True, added=2), _half("HT", 2, 0),
              _goal(80, False, "22"), _half("FT", 2, 1)]
    periods = {"All": _period((7, 3)), "FirstHalf": _period((4, 1)), "SecondHalf": _period((3, 2))}
    score = [2, 1]
    if et:
        events += [_goal(100, True, "13"), _half("AET", 3, 1)]
        periods |= {"FirstExtraHalf": _period((1, 0)), "SecondExtraHalf": _period((0, 1))}
        periods["All"] = _period((8, 4))
        score = [3, 1]
    pp = {
        "general": {"matchId": int(mid), "leagueId": 999, "parentLeagueId": league, "leagueName": "Test League",
                    "coverageLevel": coverage, "matchTimeUTCDate": kickoff, "finished": finished,
                    "homeTeam": {"id": int(home[0]), "name": home[1]}, "awayTeam": {"id": int(away[0]), "name": away[1]}},
        "header": {"teams": [{"score": score[0]}, {"score": score[1]}],
                   "status": {"halfs": {"firstExtraHalfStarted": "01.11.2026 17:00:00" if et else ""}}},
        "content": {
            "matchFacts": {"events": {"events": events}},
            "stats": {"Periods": periods},
            "lineup": {
                "homeTeam": {"id": int(home[0]), "starters": [_player("11", "Keeper N"), _player("12", "Striker N")],
                             "subs": [_player("13", "Sub N", sub_in=70), _player("14", "Unused N")]},
                "awayTeam": {"id": int(away[0]), "starters": [_player("21", "Keeper S"), _player("22", "Back S")],
                             "subs": [_player("23", "Sub S")]}},  # no subIn event, but minutes in playerStats
            "playerStats": {
                "11": _pstats(gk=True, minutes_played=90),
                "12": _pstats(minutes_played=90, goals=1, total_shots=3, ShotsOnTarget=2),
                "13": _pstats(minutes_played=20, assists=1),
                "21": _pstats(gk=True, minutes_played=90, saves=4),
                "22": _pstats(minutes_played=90, total_shots=1, ShotsOnTarget=1),
                "23": _pstats(minutes_played=15)},
        },
    }
    if coverage == "lower":
        pp["content"]["stats"], pp["content"]["playerStats"] = {}, None
    return pp


def fixture(mid, kickoff, finished=True, league=47, cancelled=False, awarded=False):
    return {"id": int(mid), "tournament": {"leagueId": league, "name": "x"},
            "status": {"utcTime": kickoff.isoformat().replace("+00:00", "Z"), "finished": finished,
                       "cancelled": cancelled, "awarded": awarded}}


def team_pp(team_id, fixtures):
    return {"fallback": {f"team-{team_id}": {"fixtures": {"allFixtures": {"fixtures": fixtures}}}}}


def html(pp):
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps({"props": {"pageProps": pp}})}</script></html>'


def by_id(m):
    return {p.player_id: p for p in m.players}


# --- parsers ---------------------------------------------------------------------------------------------


def test_parse_full_coverage_match():
    m = fotmob.parse_match(match_pp(), NOW)
    assert (m.id, m.league_id, m.competition, m.home_id, m.away, m.coverage) == ("101", "47", "Test League", "1",
                                                                                   "Southport", "xG")
    assert m.kickoff == datetime(2026, 11, 1, 15, tzinfo=UTC)
    assert (m.ft_home, m.ft_away, m.ht_home, m.ht_away) == (2, 1, 2, 0)
    assert [(g.minute, g.added, g.team_id, g.scorer_id, g.own_goal) for g in m.goals] == [
        (30, None, "1", "12", False), (45, 2, "1", "22", True), (80, None, "2", "22", False)]
    assert (m.corners_home, m.corners_away, m.corners_incl_et_home, m.corners_incl_et_away) == (7, 3, 7, 3)
    assert m.extra_time is False
    p = by_id(m)
    assert set(p) == {"11", "12", "13", "21", "22", "23"}  # unused sub left out
    assert (p["23"].started, p["23"].minutes) == (False, 15)
    assert (p["12"].started, p["12"].minutes, p["12"].goals, p["12"].shots, p["12"].sot) == (True, 90, 1, 3, 2)
    assert p["22"].goals == 1  # own goal not counted
    assert (p["13"].started, p["13"].team_id, p["13"].assists, p["13"].shots) == (False, "1", 1, 0)  # omitted key = 0
    assert (p["21"].saves, p["11"].saves, p["12"].saves) == (4, 0, None)  # saves only for goalkeepers


def test_parse_lower_coverage_leaves_missing_fields_none():
    m = fotmob.parse_match(match_pp(coverage="lower"), NOW)
    assert m.coverage == "lower"
    assert (m.corners_home, m.corners_incl_et_home) == (None, None)
    p = by_id(m)["12"]
    assert (p.started, p.goals) == (True, 1)  # from lineup and goal events
    assert (p.minutes, p.assists, p.shots, p.sot, p.saves) == (None,) * 5


def test_parse_extra_time_separates_regulation():
    m = fotmob.parse_match(match_pp(et=True), NOW)
    assert m.extra_time is True
    assert (m.ft_home, m.ft_away) == (2, 1)  # 90 + stoppage, not the AET 3-1
    assert (m.corners_home, m.corners_away, m.corners_incl_et_home, m.corners_incl_et_away) == (7, 3, 8, 4)
    assert m.goals[-1].minute == 100


def test_parse_unfinished_match_raises():
    with pytest.raises(ValueError):
        fotmob.parse_match(match_pp(finished=False), NOW)


def test_team_fixtures_drop_friendlies_cancelled_awarded():
    k = NOW - timedelta(days=3)
    refs = fotmob.parse_team_fixtures(team_pp("1", [
        fixture(1, k), fixture(2, k, league=489), fixture(3, k, league=114), fixture(4, k, cancelled=True),
        fixture(5, k, awarded=True), fixture(6, k + timedelta(days=7), finished=False)]), "1")
    assert [(r.id, r.finished) for r in refs] == [("1", True), ("6", False)]


def test_page_without_next_data_is_a_block():
    with pytest.raises(fotmob.Blocked):
        fotmob.next_data("<html>Just a moment...</html>")


# --- client ----------------------------------------------------------------------------------------------


class Site:
    """Mock fotmob.com: path -> pageProps dict, httpx.Response or a callable; records every request."""

    def __init__(self, pages):
        self.pages, self.requests = pages, []

    def __call__(self, request):
        self.requests.append(request)
        page = self.pages.get(request.url.path)
        if page is None:
            return httpx.Response(404)
        if isinstance(page, httpx.Response):
            return page
        return httpx.Response(200, text=page if isinstance(page, str) else html(page))

    @property
    def paths(self):
        return [r.url.path for r in self.requests]


def client(site, tmp_path, budget=100, now=NOW):
    c = httpx.Client(transport=httpx.MockTransport(site))
    return fotmob.FotMob(Throttle(c, 0, sleep=lambda s: None, blocking=True), tmp_path, budget=budget, now=now)


def season(team, n, start=NOW - timedelta(days=2), other=S):
    """n finished league matches for `team`, newest first, a day apart; ids team*1000+i."""
    fx, pages = [], {}
    for i in range(n):
        k = start - timedelta(days=i)
        mid = str(int(team[0]) * 1000 + i)
        fx.append(fixture(mid, k))
        pages[f"/match/{mid}"] = match_pp(mid, team, other, kickoff=k.isoformat())
    pages[f"/teams/{team[0]}/overview/x"] = team_pp(team[0], fx)
    return pages


def test_window_is_newest_twenty(tmp_path):
    site = Site(season(N, 25))
    fm = client(site, tmp_path)
    ms, complete = fm.history("1")
    assert complete and len(ms) == 20
    assert fm.season_start["1"] == NOW - timedelta(days=26)  # oldest of the 25 listed fixtures (start - 24 days)
    assert [m.id for m in ms[:2]] == ["1000", "1001"] and ms[-1].id == "1019"
    assert len(site.requests) == 21  # list + 20 matches


def test_cached_records_are_reused_without_requests(tmp_path):
    pages = season(N, 3)
    client(Site(pages), tmp_path).history("1")
    site = Site(pages)
    fm = client(site, tmp_path, now=NOW + timedelta(hours=1))
    ms, complete = fm.history("1")
    assert complete and len(ms) == 3 and site.requests == [] and fm.cached == 4


def test_budget_runs_out_team_incomplete(tmp_path):
    site = Site(season(N, 5))
    r = client(site, tmp_path, budget=3).fill([(NOW + timedelta(days=1), True, "1", "2")])
    assert (r.fetched, r.budget_left) == (3, 0)
    assert r.incomplete == ["1", "2"]
    assert len(r.histories["1"]) == 2
    assert r.status.ok and r.blocked is None


def test_priority_major_first_then_soonest(tmp_path):
    site = Site({})
    soon, later = NOW + timedelta(hours=2), NOW + timedelta(days=2)
    client(site, tmp_path).fill([(soon, False, "5", "6"), (later, True, "3", "4"), (later, False, "7", "5"),
                                 (soon - timedelta(hours=1), True, "1", "2")])
    assert site.paths == [f"/teams/{t}/overview/x" for t in "1234567"]
    assert all(p.startswith("/teams/") for p in site.paths)


def test_recent_record_refetched_only_with_leftover_budget(tmp_path):
    pages = season(N, 2)
    client(Site(pages), tmp_path, now=NOW).history("1")  # fetched at NOW: 2 and 3 days after kickoff
    pages["/match/1000"]["general"]["matchTimeUTCDate"] = (NOW - timedelta(hours=10)).isoformat()
    path = tmp_path / "matches" / "1000.json"
    rec = Match.model_validate_json(path.read_text()).model_copy(update={"kickoff": NOW - timedelta(hours=10)})
    path.write_text(rec.model_dump_json())  # now fetched only 10 h after kickoff: not final
    later = NOW + timedelta(hours=1)
    game = [(later + timedelta(days=1), True, "1", "9")]

    site = Site(pages)  # team 1's list is fresh; team 9's page (404) spends the only page
    r = client(site, tmp_path, budget=1, now=later).fill(game)
    assert "/match/1000" not in site.paths and r.histories["1"][0].fetched_at == NOW

    site = Site(pages)
    r = client(site, tmp_path, budget=5, now=later).fill(game)
    assert site.paths.count("/match/1000") == 1 and "/match/1001" not in site.paths  # 1001 is final
    assert r.histories["1"][0].fetched_at == later


def test_team_list_refetch_rules(tmp_path):
    k = NOW + timedelta(days=1)
    pages = {"/teams/1/overview/x": team_pp("1", [fixture(1, k, finished=False)])}
    client(Site(pages), tmp_path).team_list("1")

    def fetches(now, upcoming):
        site = Site(pages)
        client(site, tmp_path, now=now).team_list("1", upcoming=upcoming)
        return len(site.requests)

    assert fetches(NOW + timedelta(hours=23), upcoming=True) == 0
    assert fetches(NOW + timedelta(hours=25), upcoming=False) == 0
    assert fetches(NOW + timedelta(hours=25), upcoming=True) == 1  # older than 24 h, team plays soon
    # listed match kicked off after the list was fetched and should be over now
    assert fetches(NOW + timedelta(hours=25) + timedelta(days=1, hours=3), upcoming=False) == 1


def test_window_topped_up_from_older_cached_matches(tmp_path):
    old = NOW - timedelta(days=200)
    for i, (league, days) in enumerate([(47, 0), (489, 1), (47, 2), (47, 3)]):  # last season, one friendly
        pp = match_pp(str(500 + i), N, S, kickoff=(old - timedelta(days=days)).isoformat(), league=league)
        (tmp_path / "matches").mkdir(exist_ok=True)
        (tmp_path / "matches" / f"{500 + i}.json").write_text(fotmob.parse_match(pp, NOW).model_dump_json())
    pages = season(N, 2)
    site = Site(pages)
    ms, complete = client(site, tmp_path).history("1")
    assert complete
    assert [m.id for m in ms] == ["1000", "1001", "500", "502", "503"]
    assert len(site.requests) == 3  # list + 2 current matches only


@pytest.mark.parametrize("bad, reason", [
    (httpx.Response(403), "HTTP 403"),
    (httpx.Response(429), "HTTP 429 without Retry-After"),
    ("<html>challenge</html>", "page without __NEXT_DATA__"),
])
def test_block_stops_all_fetching_and_keeps_what_was_fetched(tmp_path, bad, reason):
    pages = season(N, 3)
    pages["/match/1001"] = bad
    site = Site(pages)
    r = client(site, tmp_path).fill([(NOW + timedelta(days=1), True, "1", "2")])
    assert site.paths == ["/teams/1/overview/x", "/match/1000", "/match/1001"]  # no retry, nothing after
    assert r.blocked.startswith(reason) and not r.status.ok and r.status.message == f"blocked: {r.blocked}"
    assert r.incomplete == ["1", "2"]
    assert (tmp_path / "matches" / "1000.json").exists()


def test_wrong_match_on_page_is_an_error_not_cached(tmp_path):
    pages = season(N, 1)
    pages["/match/1000"]["general"]["matchId"] = 4242
    fm = client(Site(pages), tmp_path)
    ms, complete = fm.history("1")
    assert (fm.errors, ms, complete, fm.blocked) == (1, [], False, None)
    assert not (tmp_path / "matches" / "1000.json").exists()


def test_only_public_pages_never_api_or_signed_header(tmp_path):
    site = Site(season(N, 3))
    client(site, tmp_path).fill([(NOW + timedelta(days=1), True, "1", "2")])
    assert site.requests
    for r in site.requests:
        assert r.url.host == "www.fotmob.com" and not r.url.path.startswith("/api/")
        assert "x-mas" not in r.headers


# ---------- league pages (upcoming fixtures, extra-time view) ----------

def lfx(fid, rnd, kickoff="2026-12-12T15:00:00.000Z", finished=False, home=N, away=S):
    return {"id": fid, "round": rnd, "roundName": rnd,
            "home": {"id": home[0], "name": home[1], "shortName": home[1][:5]},
            "away": {"id": away[0], "name": away[1]}, "status": {"utcTime": kickoff, "finished": finished}}


def bracket(*matchups):
    """matchups: (stage, bestOf, [(matchId, utcTime), ...])."""
    return {"rounds": [{"stage": stage, "matchups": [{}, {"bestOf": best, "matches": [
        {"matchId": int(i), "status": {"utcTime": t}} for i, t in ms]}]} for stage, best, ms in matchups]}


def league_pp(fixtures, playoff=None):
    return {"details": {"id": 900, "type": "league"}, "fixtures": {"allMatches": fixtures}, "playoff": playoff}


def test_league_fixtures_extra_time_from_round_data():
    pp = league_pp([
        lfx("1", "7"),  # numbered league round outside the bracket: can't
        lfx("2", "3"),  # FA-Cup-style numbered knockout round, listed in the bracket: can
        lfx("3", "1/8"),  # first leg of a two-legged tie: can't
        lfx("4", "1/8", "2026-12-19T15:00:00.000Z"),  # second leg: can
        lfx("5", "playoff"),  # bracket stage, match not listed yet: can
        lfx("6", "Group A"),  # unknown
        lfx("7", "7", finished=True),  # finished: not upcoming
    ], bracket(("3", 0, [("2", "2026-12-12T15:00:00Z")]),
               ("1/8", 2, [("4", "2026-12-19T15:00:00Z"), ("3", "2026-12-12T15:00:00Z")]),
               ("playoff", 2, [])))
    fx = {f.id: f for f in fotmob.parse_league_fixtures(pp)}
    assert {i: f.can_go_to_et for i, f in fx.items()} == {"1": False, "2": True, "3": False, "4": True, "5": True,
                                                         "6": None}
    f = fx["1"]
    assert (f.league_id, f.home_id, f.home, f.home_short, f.away_id, f.away_short, f.round) == \
        ("900", "1", "Northfield", "North", "2", None, "7")
    assert f.kickoff == datetime(2026, 12, 12, 15, 0, tzinfo=UTC)
    assert fotmob.parse_league_fixtures(league_pp([lfx("1", "7")]))[0].can_go_to_et is False  # no playoff at all


def test_league_fixtures_cached_for_max_age(tmp_path):
    site = Site({"/leagues/900/overview/x": league_pp([lfx("1", "7")])})
    assert [f.id for f in client(site, tmp_path).league_fixtures("900")] == ["1"]
    assert [f.id for f in client(site, tmp_path, now=NOW + timedelta(hours=12)).league_fixtures("900")] == ["1"]
    assert len(site.requests) == 1
    later = client(site, tmp_path, now=NOW + timedelta(hours=13))
    later.league_fixtures("900")
    assert len(site.requests) == 2 and later.fetched == 1


def test_league_fixtures_failed_refetch_keeps_older_list_none_without(tmp_path):
    site = Site({"/leagues/900/overview/x": league_pp([lfx("1", "7")])})
    client(site, tmp_path).league_fixtures("900")
    site.pages.clear()
    assert [f.id for f in client(site, tmp_path, now=NOW + timedelta(days=1)).league_fixtures("900")] == ["1"]
    assert client(site, tmp_path).league_fixtures("901") is None
    assert client(site, tmp_path, budget=0).league_fixtures("902") is None
