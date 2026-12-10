"""FotMob public pages -> Match records, team histories, cache and per-run budget (SPEC 5, 7.1).

Reads only the server-rendered `__NEXT_DATA__` of www.fotmob.com pages. Never /api/, never the signed
`x-mas` header (SPEC 5). Field paths: docs/DATA_SOURCES.md (S7, step 3).
Match pages are fetched as `/match/{id}`: the fixture `pageUrl` (`/matches/{slug}/{code}#{id}`) can render a
different game between the same two teams.
"""

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import httpx
from pydantic import BaseModel

from sspi.config import (
    FINAL_AFTER_HOURS,
    FOTMOB_CACHE,
    FOTMOB_RUN_BUDGET,
    FRIENDLY_LEAGUE_IDS,
    LEAGUE_LIST_MAX_AGE_HOURS,
    MATCH_DONE_HOURS,
    TEAM_LIST_MAX_AGE_HOURS,
    TEAM_WINDOW,
)
from sspi.models import Goal, Match, PlayerMatch, SourceStatus
from sspi.sources._http import Blocked, Throttle

BASE = "https://www.fotmob.com"
_NEXT = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL)


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s)  # 3.11+ parses "Z"


def next_data(html: str) -> dict:
    """`props.pageProps` of a page. A page without it is a challenge page: Blocked."""
    m = _NEXT.search(html)
    if not m:
        raise Blocked("page without __NEXT_DATA__ (challenge page?)")
    return json.loads(m.group(1))["props"]["pageProps"]


class FixtureRef(BaseModel):
    id: str
    kickoff: datetime
    finished: bool
    league_id: str


class TeamList(BaseModel):
    """A team's current-season competitive fixtures as last fetched."""

    team_id: str
    fetched_at: datetime
    fixtures: list[FixtureRef]


def parse_team_fixtures(pp: dict, team_id: str) -> list[FixtureRef]:
    """Team page fixtures without friendlies, cancelled or awarded matches."""
    out = []
    for f in pp["fallback"][f"team-{team_id}"]["fixtures"]["allFixtures"]["fixtures"]:
        st, league = f["status"], str(f["tournament"]["leagueId"])
        if st.get("cancelled") or st.get("awarded") or league in FRIENDLY_LEAGUE_IDS:
            continue
        out.append(FixtureRef(id=str(f["id"]), kickoff=_ts(st["utcTime"]), finished=bool(st.get("finished")),
                              league_id=league))
    return out


class Fixture(BaseModel):
    """An upcoming fixture from a league page (venue games are matched to these, SPEC 8.2)."""

    id: str
    kickoff: datetime
    league_id: str
    home_id: str
    home: str
    home_short: str | None = None
    away_id: str
    away: str
    away_short: str | None = None
    round: str | None = None
    can_go_to_et: bool | None = None  # from FotMob's round data alone; None = unknown


class LeagueList(BaseModel):
    league_id: str
    fetched_at: datetime
    fixtures: list[Fixture]


def parse_league_fixtures(pp: dict) -> list[Fixture]:
    """League page -> upcoming fixtures with FotMob's view of whether each can go to extra time.

    The `playoff` bracket marks knockout matches (FA Cup rounds are numbered "1", "2", ... like league rounds):
    a bracket match can go to extra time unless it is the first leg of a two-legged tie (`bestOf` 2); a fixture
    whose round is a bracket stage but isn't listed yet can; a numbered round outside the bracket can't
    (league rounds, UCL league phase); anything else is unknown.
    """
    league = str(pp["details"]["id"])
    rounds = (pp.get("playoff") or {}).get("rounds") or []
    stages = {str(r.get("stage")) for r in rounds}
    first_leg = {}
    for r in rounds:
        for mu in r.get("matchups") or []:
            legs = sorted(mu.get("matches") or [], key=lambda m: (m.get("status") or {}).get("utcTime") or "")
            for i, m in enumerate(legs):
                first_leg[str(m["matchId"])] = mu.get("bestOf") == 2 and i == 0
    out = []
    for f in pp["fixtures"]["allMatches"]:
        st = f["status"]
        if st.get("finished") or st.get("cancelled"):
            continue
        fid, rnd = str(f["id"]), None if f.get("round") is None else str(f["round"])
        et = (not first_leg[fid] if fid in first_leg else True if rnd in stages
              else False if rnd and rnd.isdigit() else None)
        out.append(Fixture(id=fid, kickoff=_ts(st["utcTime"]), league_id=league, home_id=str(f["home"]["id"]),
                           home=f["home"]["name"], home_short=f["home"].get("shortName"),
                           away_id=str(f["away"]["id"]), away=f["away"]["name"],
                           away_short=f["away"].get("shortName"), round=rnd, can_go_to_et=et))
    return out


def _pair(period: dict | None, key: str) -> tuple[int, int] | None:
    for group in (period or {}).get("stats") or []:
        for s in group.get("stats") or []:
            v = s.get("stats")
            if s.get("key") == key and isinstance(v, list) and len(v) == 2 and None not in v:
                return int(v[0]), int(v[1])
    return None


def _sum(pairs):
    return None if not pairs or None in pairs else tuple(map(sum, zip(*pairs)))


def _came_on(p: dict, ps: dict) -> bool:
    """A sub appeared: a subIn event, or (some pages have no substitution events) minutes played > 0."""
    if any(e.get("type") == "subIn" for e in (p.get("performance") or {}).get("substitutionEvents") or []):
        return True
    return any(s.get("key") == "minutes_played" and ((s.get("stat") or {}).get("value") or 0) > 0
               for g in ps.get("stats") or [] for s in (g.get("stats") or {}).values())


def _players(c: dict, home: str, away: str, goals: list[Goal] | None) -> list[PlayerMatch] | None:
    lineup, stats = c.get("lineup") or {}, c.get("playerStats") or {}
    scored = None if goals is None else Counter(g.scorer_id for g in goals if not g.own_goal)
    out = []
    for side, team_id in (("homeTeam", home), ("awayTeam", away)):
        t = lineup.get(side) or {}
        subs_in = [p for p in t.get("subs") or [] if _came_on(p, stats.get(str(p["id"])) or {})]
        for p, started in [(p, True) for p in t.get("starters") or []] + [(p, False) for p in subs_in]:
            pid, ps = str(p["id"]), stats.get(str(p["id"])) or {}
            vals = {s.get("key"): (s.get("stat") or {}).get("value")
                    for g in ps.get("stats") or [] for s in (g.get("stats") or {}).values()}

            # FotMob omits zero-valued keys for a player it has stats for (player sums = team totals, step 3)
            def count(key, applies=True, vals=vals):  # bound now; called in this iteration only
                return int(vals.get(key) or 0) if vals and applies else None

            out.append(PlayerMatch(
                player_id=pid, name=p.get("name"), team_id=team_id, started=started,
                minutes=vals.get("minutes_played"), goals=None if scored is None else scored[pid],
                assists=count("assists"), shots=count("total_shots"), sot=count("ShotsOnTarget"),
                saves=count("saves", bool(ps.get("isGoalkeeper")))))
    return out or None


def parse_match(pp: dict, fetched_at: datetime) -> Match:
    """Match page -> Match. Raises ValueError for a match that isn't finished."""
    g, h, c = pp["general"], pp["header"], pp.get("content") or {}
    if not g.get("finished"):
        raise ValueError("match not finished")
    home, away = str(g["homeTeam"]["id"]), str(g["awayTeam"]["id"])
    events = ((c.get("matchFacts") or {}).get("events") or {}).get("events")
    halves = {e.get("halfStrShort"): (e.get("homeScore"), e.get("awayScore"))
              for e in events or [] if e.get("type") == "Half"}
    periods = (c.get("stats") or {}).get("Periods") or {}
    et = bool(((h.get("status") or {}).get("halfs") or {}).get("firstExtraHalfStarted")) \
        or "AET" in halves or "FirstExtraHalf" in periods
    ft = halves.get("FT") or ((None, None) if et else tuple(t.get("score") for t in h["teams"]))
    goals = None if events is None else [
        Goal(minute=e["time"], added=e.get("overloadTime"), team_id=home if e.get("isHome") else away,
             scorer_id=str(e["player"]["id"]) if (e.get("player") or {}).get("id") else None,
             scorer=(e.get("player") or {}).get("name"), own_goal=bool(e.get("ownGoal")))
        for e in events if e.get("type") == "Goal" and not e.get("isPenaltyShootoutEvent")]
    corners_all = _pair(periods.get("All"), "corners")
    corners = _sum([_pair(periods.get(p), "corners") for p in ("FirstHalf", "SecondHalf")]) \
        or (None if et else corners_all)
    ht = halves.get("HT") or (None, None)
    return Match(
        id=str(g["matchId"]), kickoff=_ts(g["matchTimeUTCDate"]), league_id=str(g.get("parentLeagueId") or g["leagueId"]),
        competition=g.get("leagueName"), home_id=home, home=g["homeTeam"]["name"], away_id=away,
        away=g["awayTeam"]["name"], ft_home=ft[0], ft_away=ft[1], ht_home=ht[0], ht_away=ht[1], goals=goals,
        corners_home=corners and corners[0], corners_away=corners and corners[1],
        corners_incl_et_home=corners_all and corners_all[0], corners_incl_et_away=corners_all and corners_all[1],
        coverage=g.get("coverageLevel"), extra_time=et, players=_players(c, home, away, goals), fetched_at=fetched_at)


@dataclass
class FillReport:
    fetched: int
    cached: int
    budget_left: int
    incomplete: list[str]  # team ids whose window isn't complete: their legs go to Skipped ("history loading")
    blocked: str | None
    errors: int
    histories: dict[str, list[Match]]
    status: SourceStatus
    season_start: dict[str, datetime]  # team id -> earliest fixture of its current-season list (season break)


class FotMob:
    """FotMob pages through one Throttle, a local cache of compact records and a per-run page budget."""

    def __init__(self, throttle: Throttle, cache_dir: Path = FOTMOB_CACHE, budget: int = FOTMOB_RUN_BUDGET,
                 now: datetime | None = None):
        assert now is not None and now.tzinfo is not None
        self.t, self.dir, self.budget, self.now = throttle, Path(cache_dir), budget, now
        self.fetched = self.cached = self.errors = 0
        self.blocked: str | None = None
        self._index: dict[str, list[Match]] | None = None
        self.season_start: dict[str, datetime] = {}

    def _page(self, path: str) -> dict | None:
        """pageProps, or None when the budget is spent, FotMob blocked us this run, or the fetch failed."""
        if self.blocked or self.budget <= 0:
            return None
        self.budget -= 1
        self.fetched += 1
        try:
            return next_data(self.t.get(BASE + path).text)
        except Blocked as e:
            self.blocked = str(e)
        except (httpx.HTTPError, ValueError, KeyError):
            self.errors += 1
        return None

    def _read(self, kind: str, id_: str, model):
        p = self.dir / kind / f"{id_}.json"
        try:
            return model.model_validate_json(p.read_text()) if p.exists() else None
        except ValueError:  # unreadable record: refetch
            return None

    def _write(self, kind: str, id_: str, obj: BaseModel) -> None:
        p = self.dir / kind / f"{id_}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(obj.model_dump_json())
        tmp.replace(p)

    def _stale(self, tl: TeamList, upcoming: bool) -> bool:
        if upcoming and self.now - tl.fetched_at > timedelta(hours=TEAM_LIST_MAX_AGE_HOURS):
            return True  # rescheduled or newly added matches
        done = timedelta(hours=MATCH_DONE_HOURS)
        return any(tl.fetched_at < f.kickoff + done <= self.now for f in tl.fixtures if not f.finished)

    def team_list(self, team_id: str, upcoming: bool = False) -> tuple[TeamList | None, bool]:
        """(list, fresh). `upcoming`: the team has a game on a venue, so a list older than 24 h is refetched."""
        tl = self._read("teams", team_id, TeamList)
        if tl and not self._stale(tl, upcoming):
            self.cached += 1
            return tl, True
        pp = self._page(f"/teams/{team_id}/overview/x")  # any slug works
        if pp is None:
            return tl, False
        try:
            tl = TeamList(team_id=team_id, fetched_at=self.now, fixtures=parse_team_fixtures(pp, team_id))
        except (KeyError, TypeError, ValueError):
            self.errors += 1
            return tl, False
        self._write("teams", team_id, tl)
        return tl, True

    def league_fixtures(self, league_id: str) -> list[Fixture] | None:
        """Upcoming fixtures of a league, cached for LEAGUE_LIST_MAX_AGE_HOURS. A failed refetch keeps the older
        list (fixture ids and kickoffs, not prices); None when there is no list at all."""
        ll = self._read("leagues", league_id, LeagueList)
        if ll and self.now - ll.fetched_at <= timedelta(hours=LEAGUE_LIST_MAX_AGE_HOURS):
            self.cached += 1
            return ll.fixtures
        pp = self._page(f"/leagues/{league_id}/overview/x")  # any slug works
        if pp is None:
            return ll and ll.fixtures
        try:
            ll = LeagueList(league_id=league_id, fetched_at=self.now, fixtures=parse_league_fixtures(pp))
        except (KeyError, TypeError, ValueError):
            self.errors += 1
            return ll and ll.fixtures
        self._write("leagues", league_id, ll)
        return ll.fixtures

    def _fetch_match(self, match_id: str) -> Match | None:
        pp = self._page(f"/match/{match_id}")
        if pp is None:
            return None
        try:
            m = parse_match(pp, self.now)
        except (KeyError, TypeError, ValueError):
            self.errors += 1
            return None
        if m.id != match_id:  # wrong game rendered
            self.errors += 1
            return None
        self._write("matches", match_id, m)
        return m

    def match(self, match_id: str) -> Match | None:
        if m := self._read("matches", match_id, Match):
            self.cached += 1
            return m
        return self._fetch_match(match_id)

    def _team_index(self) -> dict[str, list[Match]]:
        """Every cached competitive record by team, loaded once per run (window top-up only)."""
        if self._index is None:
            self._index = defaultdict(list)
            for p in (self.dir / "matches").glob("*.json"):
                if (m := self._read("matches", p.stem, Match)) and m.league_id not in FRIENDLY_LEAGUE_IDS:
                    self._index[m.home_id].append(m)
                    self._index[m.away_id].append(m)
        return self._index

    def history(self, team_id: str, upcoming: bool = False) -> tuple[list[Match], bool]:
        """(last TEAM_WINDOW competitive matches newest first, complete).

        Current-season list first, then topped up from cached records older than that list (earlier seasons)
        with no requests. Complete = the list is fresh and every listed match in the window is on hand;
        a short window is complete when nothing more is reachable.
        """
        tl, fresh = self.team_list(team_id, upcoming)
        if tl is None:
            return [], False
        refs = sorted((f for f in tl.fixtures if f.finished), key=lambda f: f.kickoff, reverse=True)[:TEAM_WINDOW]
        matches = [m for r in refs if (m := self.match(r.id))]
        complete = fresh and len(matches) == len(refs)
        if tl.fixtures:
            self.season_start[team_id] = min(f.kickoff for f in tl.fixtures)
        if len(matches) < TEAM_WINDOW and tl.fixtures:
            start = self.season_start[team_id]
            older = sorted((m for m in self._team_index().get(team_id, []) if m.kickoff < start),
                           key=lambda m: m.kickoff, reverse=True)
            matches += older[:TEAM_WINDOW - len(matches)]
        return matches, complete

    def fill(self, games: list[tuple[datetime, bool, str, str]]) -> FillReport:
        """games: (kickoff, major league, home team id, away team id). Budget goes to major-league games first,
        then soonest kickoff; leftover budget refetches records fetched < 48 h after kickoff, oldest first."""
        order = dict.fromkeys(t for _, _, h, a in sorted(games, key=lambda g: (not g[1], g[0])) for t in (h, a))
        histories, incomplete = {}, []
        for team in order:
            histories[team], complete = self.history(team, upcoming=True)
            if not complete:
                incomplete.append(team)

        final = timedelta(hours=FINAL_AFTER_HOURS)
        provisional = {m.id: m for ms in histories.values() for m in ms
                       if m.fetched_at - m.kickoff < final and m.fetched_at < self.now}
        for old in sorted(provisional.values(), key=lambda m: m.fetched_at):
            if self.blocked or self.budget <= 0:
                break
            if new := self._fetch_match(old.id):
                for ms in histories.values():
                    ms[:] = [new if m.id == new.id else m for m in ms]

        message = f"blocked: {self.blocked}" if self.blocked else (
            f"{self.errors} pages failed" if self.errors else None)
        status = SourceStatus(source="fotmob", ok=self.blocked is None, message=message, fetched_at=self.now)
        return FillReport(self.fetched, self.cached, self.budget, incomplete, self.blocked, self.errors,
                          histories, status, self.season_start)
