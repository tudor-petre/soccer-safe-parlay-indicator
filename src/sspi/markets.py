"""Market type -> hit function and opponent mirror (SPEC table 7.2), settlement period, leg samples.

Pure functions over FotMob `Match` records. Ids are FotMob team/player ids (venue -> FotMob matching is
matching.py). Every hit is the YES side seen from one team; NO inverts it, the opponent mirror is the same hit
seen from the opponent's opponent in the opponent's own matches.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sspi.config import PLAYER_WINDOW
from sspi.models import Family, Match, Period, Venue

F = Family
Side = Literal["yes", "no"]

TEAM_FAMILIES = {F.TEAM_TOTAL, F.WINNER, F.SPREAD, F.FIRST_TO_SCORE, F.TEAM_CORNERS}  # team record + mirror
POOLED = {F.TOTAL, F.BTTS, F.DRAW, F.NO_GOAL, F.CORNERS}  # both teams' matches, no mirror
HALF_LINE = {F.TOTAL, F.TEAM_TOTAL, F.CORNERS, F.TEAM_CORNERS, F.SPREAD}
ET_FAMILIES = {F.CORNERS, F.TEAM_CORNERS, F.FIRST_TO_SCORE, F.NO_GOAL}  # Kalshi settles these incl extra time
ET_HELPS = {(F.CORNERS, "yes"), (F.TEAM_CORNERS, "yes"), (F.FIRST_TO_SCORE, "yes"), (F.NO_GOAL, "no")}

SKIP_LINE = "unsupported line (push possible)"
SKIP_ET = "settles including extra time; history can't price it"
SKIP_LOADING = "history loading"
SKIP_MIRROR = "opponent mirror unavailable"
SKIP_NO_PAST = "no past matches"


def _lacks(what: str) -> str:
    return f"stats source lacks {what} for this league"


class Missing(Exception):
    """The match lacks the field a hit needs (args[0] = field name): drop it from the window, count it."""


def _need(v, field: str):
    if v is None:
        raise Missing(field)
    return v


def other(m: Match, team_id: str) -> str:
    assert team_id in (m.home_id, m.away_id), (team_id, m.id)
    return m.away_id if team_id == m.home_id else m.home_id


def _goals(m: Match, period: Period, incl_et: bool) -> list:
    """Goal events in the period, in order. Regulation: minute <= 90 (stoppage is `added`); > 90 is extra time."""
    lo, hi = {"full": (0, 90), "1h": (0, 45), "2h": (46, 90)}[period]
    gs = [g for g in _need(m.goals, "goal events") if lo <= g.minute and (incl_et or g.minute <= hi)]
    return sorted(gs, key=lambda g: (g.minute, g.added or 0))


def _score(m: Match, period: Period) -> tuple[int, int]:
    """(home, away) goals in the period, regulation only."""
    if period == "1h":
        return _need(m.ht_home, "half-time score"), _need(m.ht_away, "half-time score")
    if m.extra_time:  # stored FT may be after extra time: rebuild regulation from goal events (credited team)
        try:
            gs = _goals(m, "full", False)
        except Missing:
            raise Missing("regulation score") from None
        reg = sum(g.team_id == m.home_id for g in gs), sum(g.team_id == m.away_id for g in gs)
    else:
        reg = _need(m.ft_home, "score"), _need(m.ft_away, "score")
    if period == "full":
        return reg
    ht = _score(m, "1h")
    return reg[0] - ht[0], reg[1] - ht[1]


def _yes(family: Family, period: Period, m: Match, team_id: str | None, line: float | None, incl_et: bool) -> bool:
    home = team_id == m.home_id
    if family in (F.FIRST_TO_SCORE, F.NO_GOAL):
        gs = _goals(m, period, incl_et)
        return not gs if family is F.NO_GOAL else bool(gs) and gs[0].team_id == team_id
    if family in (F.CORNERS, F.TEAM_CORNERS):
        h, a = (m.corners_incl_et_home, m.corners_incl_et_away) if incl_et else (m.corners_home, m.corners_away)
        h, a = _need(h, "corners"), _need(a, "corners")
        return (h + a if family is F.CORNERS else h if home else a) > line
    s, o = _score(m, period)
    if not home:
        s, o = o, s
    return {
        F.TEAM_TOTAL: lambda: s > line,
        F.TOTAL: lambda: s + o > line,
        F.BTTS: lambda: s > 0 and o > 0,
        F.WINNER: lambda: s > o,
        F.DRAW: lambda: s == o,
        F.SPREAD: lambda: s - o + line > 0,
    }[family]()


def value(family: Family, period: Period, m: Match, team_id: str | None, incl_et: bool = False) -> str:
    """What the line is compared with in past match `m`, seen from `team_id` (pooled: home first), for the window
    list. Raises Missing like `hit`."""
    home = team_id is None or team_id == m.home_id
    if family is F.FIRST_TO_SCORE:
        gs = _goals(m, period, incl_et)
        return "no goal" if not gs else "scored first" if gs[0].team_id == team_id else "conceded first"
    if family is F.NO_GOAL:
        return f"{len(_goals(m, period, incl_et))} goals"
    if family in (F.CORNERS, F.TEAM_CORNERS):
        h, a = (m.corners_incl_et_home, m.corners_incl_et_away) if incl_et else (m.corners_home, m.corners_away)
        h, a = _need(h, "corners"), _need(a, "corners")
        return str(h + a if family is F.CORNERS else h if home else a)
    s, o = _score(m, period)
    if not home:
        s, o = o, s
    return str(s) if family is F.TEAM_TOTAL else str(s + o) if family is F.TOTAL else f"{s}-{o}"


def hit(family: Family, period: Period, m: Match, team_id: str | None, line: float | None, side: Side = "yes",
        incl_et: bool = False) -> bool:
    """Did this leg side hit in past match `m`, seen from `team_id`? Raises Missing."""
    return _yes(family, period, m, team_id, line, incl_et) != (side == "no")


def mirror(family: Family, period: Period, m: Match, opp_id: str, line: float | None, side: Side = "yes",
           incl_et: bool = False) -> bool:
    """The opponent mirror in one of the opponent's matches: the hit seen from the opponent's opponent there
    (conceded >= X+1, behind, margin - L < 0, conceded first, corners conceded)."""
    return hit(family, period, m, other(m, opp_id), line, side, incl_et)


def et_rule(venue: Venue, family: Family, side: Side, can_go_to_et: bool) -> Literal["reg", "et", "skip"]:
    """Which hit definition a leg uses (7.2): Kalshi's extra-time-inclusive families in a match that can go to
    extra time use the incl-ET definition on the sides extra time can only help and are Skipped on the others."""
    if venue != "kalshi" or family not in ET_FAMILIES or not can_go_to_et:
        return "reg"
    return "et" if (family, side) in ET_HELPS else "skip"


def half_line(line: float | None) -> bool:
    return line is not None and (line - 0.5) % 1 == 0


@dataclass
class Record:
    """One window's hits, newest first; matches lacking the field are left out and counted in `missing`."""

    hits: list[bool]
    kickoffs: list[datetime]
    missing: dict[str, int]
    matches: list[Match]  # the matches kept, parallel to hits
    values: list[str]  # what the line was compared with (markets.value)

    @property
    def h(self) -> int:
        return sum(self.hits)

    @property
    def n(self) -> int:
        return len(self.hits)


@dataclass
class TeamSample:
    team: Record  # the team's own record
    opp: Record  # team legs: the opponent mirror; pooled legs: the opponent's own record of the same event
    pooled: Record | None  # pooled legs: both windows, a match between the two counted once


def _record(matches: list[Match], fn, val) -> Record:
    r = Record([], [], {}, [], [])
    for m in matches:
        try:
            h, v = fn(m), val(m)
        except Missing as e:
            r.missing[e.args[0]] = r.missing.get(e.args[0], 0) + 1
            continue
        r.hits.append(h)
        r.kickoffs.append(m.kickoff)
        r.matches.append(m)
        r.values.append(v)
    return r


def _empty_reason(r: Record) -> str:
    return _lacks("corners") if "corners" in r.missing else SKIP_NO_PAST


def team_sample(venue: Venue, family: Family, period: Period, side: Side, line: float | None, team_id: str | None,
                opp_id: str, team_hist: list[Match], opp_hist: list[Match], *, team_complete: bool,
                opp_complete: bool, can_go_to_et: bool) -> TeamSample | str:
    """Samples for a team or pooled leg, or its Skip reason. Pooled legs: team_id = home, opp_id = away.
    Histories are newest first (FotMob.history)."""
    if family in HALF_LINE and not half_line(line):
        return SKIP_LINE
    rule = et_rule(venue, family, side, can_go_to_et)
    if rule == "skip":
        return SKIP_ET
    if not (team_complete and opp_complete):
        return SKIP_LOADING
    et = rule == "et"
    team = _record(team_hist, lambda m: hit(family, period, m, team_id, line, side, et),
                   lambda m: value(family, period, m, team_id, et))
    if family in TEAM_FAMILIES:
        # rows read from the opponent's side ("2-0", "conceded first"), except counts: the number conceded
        seen = (lambda m: other(m, opp_id)) if family in (F.TEAM_TOTAL, F.TEAM_CORNERS) else (lambda m: opp_id)
        opp = _record(opp_hist, lambda m: mirror(family, period, m, opp_id, line, side, et),
                      lambda m: value(family, period, m, seen(m), et))
        if team.n == 0:
            return _empty_reason(team)
        if opp.n == 0:
            return SKIP_MIRROR
        return TeamSample(team, opp, None)
    opp = _record(opp_hist, lambda m: hit(family, period, m, opp_id, line, side, et),
                  lambda m: value(family, period, m, opp_id, et))
    both = sorted({m.id: m for m in team_hist + opp_hist}.values(), key=lambda m: m.kickoff, reverse=True)
    pooled = _record(both, lambda m: hit(family, period, m, None, line, side, et),  # rows from the team that played
                     lambda m: value(family, period, m, team_id if team_id in (m.home_id, m.away_id) else opp_id, et))
    if pooled.n == 0:
        return _empty_reason(pooled)
    return TeamSample(team, opp, pooled)


def player_value(venue: Venue, family: Family, m: Match, player_id: str) -> int | None:
    """The player's stat in match `m` as the venue settles it, or None when the contract doesn't count this match
    (Polymarket: no start; Kalshi: no appearance), i.e. void. Raises Missing (lineups, player stats)."""
    p = next((p for p in _need(m.players, "lineups") if p.player_id == player_id), None)
    if p is None or (venue == "polymarket" and not p.started):
        return None
    v = {F.PLAYER_GOALS: p.goals, F.PLAYER_ASSISTS: p.assists,
         F.PLAYER_SCORE_OR_ASSIST: None if p.goals is None or p.assists is None else p.goals + p.assists}[family]
    return _need(v, "player stats")


def player_sample(venue: Venue, family: Family, line: float, player_id: str, team_hist: list[Match]) -> Record | str:
    """A player leg's window from his club's history, or its Skip reason (7.1). YES side only (6.4).

    Polymarket: starts only (no start = refund); Kalshi: any appearance. Goals exclude own goals and include
    extra time (PlayerMatch.goals), as both venues settle.
    shortcut: the window is the player's starts/appearances within the team's TEAM_WINDOW matches, so a rotated
    player can have fewer than PLAYER_WINDOW; widen when board.py feeds older cached records.
    """
    hits, kickoffs, missing, kept, values = [], [], Counter(), [], []
    for m in team_hist:
        if len(hits) == PLAYER_WINDOW:
            break
        try:
            v = player_value(venue, family, m, player_id)
        except Missing as e:
            missing[e.args[0]] += 1
            continue
        if v is None:
            continue
        hits.append(v > line)
        kickoffs.append(m.kickoff)
        kept.append(m)
        values.append(str(v))
    if not hits:
        return _lacks("player stats") if missing.get("player stats") else SKIP_NO_PAST
    return Record(hits, kickoffs, dict(missing), kept, values)
