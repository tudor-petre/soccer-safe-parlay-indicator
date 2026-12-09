"""Venue <-> venue <-> FotMob matching, canonical outcome keys and dedupe (SPEC 3, 6.4, 8.2).

Exact and deterministic: names are normalized (accents, case, punctuation, legal-form tokens) plus
config/aliases.yaml overrides, never compared by similarity. Ambiguous = no match.
"""

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from sspi.config import KICKOFF_TOL, NAME_DROP_TOKENS
from sspi.markets import ET_FAMILIES, SKIP_LOADING
from sspi.models import Family, Market
from sspi.sources.fotmob import Fixture

F = Family
PLAYER = {F.PLAYER_GOALS, F.PLAYER_ASSISTS, F.PLAYER_SCORE_OR_ASSIST}

SKIP_NO_TEAM = "no stats match: team"
SKIP_NO_PLAYER = "no stats match: player"
SKIP_AMBIGUOUS = "ambiguous match"
SKIP_AMBIGUOUS_PLAYER = "ambiguous player name"
SKIP_NOT_A_GAME = "not a game"
SKIP_UNMAPPED = "league not mapped"
SKIP_NO_LEAGUE = "stats source lacks this league"
TO_ADVANCE = "not a threshold market: to advance"  # the skip_reason both venue clients give "to advance"
UNUSABLE = {SKIP_NOT_A_GAME, "ambiguous home/away"}  # a venue game whose every market has one of these

# letters NFKD does not decompose (seen live: Bodø, Białystok, Nordsjælland, Kasımpaşa)
_LETTERS = str.maketrans({"ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "æ": "ae", "Æ": "AE", "ı": "i", "đ": "d",
                          "Đ": "D", "ß": "ss", "œ": "oe", "Œ": "OE", "þ": "th", "ð": "d"})


def fold(s: str) -> str:
    """Accents and case only."""
    s = unicodedata.normalize("NFKD", s.translate(_LETTERS))
    return "".join(c for c in s if not unicodedata.combining(c)).casefold().strip()


def norm(name: str | None, aliases: dict[str, str] | None = None) -> str:
    """Folded, punctuation as spaces, legal-form tokens dropped, then the alias override. "" never matches."""
    words = re.sub(r"[\W_]+", " ", fold(name or "")).split()
    s = " ".join(w for w in words if w not in NAME_DROP_TOKENS)
    return (aliases or {}).get(s, s)


def load_aliases(path: Path) -> dict[str, dict[str, str]]:
    """{"teams": {...}, "players": {...}}, both sides normalized, so either spelling can be written."""
    raw = (yaml.safe_load(path.read_text()) if path.exists() else None) or {}
    return {k: {norm(a): norm(b) for a, b in (raw.get(k) or {}).items()} for k in ("teams", "players")}


def load_leagues(path: Path) -> dict[str, str | None]:
    """"venue:league" -> FotMob league id, None where FotMob doesn't have the league."""
    raw = (yaml.safe_load(path.read_text()) if path.exists() else None) or {}
    return {k: None if v is None else str(v) for k, v in raw.items()}


@dataclass(frozen=True)
class Teams:
    """What game matching compares: kickoff, normalized names by position, FotMob league id (None if unknown)."""

    kickoff: datetime
    home: frozenset[str]
    away: frozenset[str]
    league: str | None

    def same(self, other: "Teams") -> tuple[bool, bool]:
        return bool(self.home & other.home - {""}), bool(self.away & other.away - {""})


def pair_ok(a: Teams, b: Teams) -> bool:
    """Polymarket <-> Kalshi: same FotMob league and one team equal by position; both teams when either league
    isn't mapped (two "Nacional" home games at one kickoff in different leagues must not pair)."""
    if abs(a.kickoff - b.kickoff) > KICKOFF_TOL:
        return False
    h, w = a.same(b)
    if a.league is not None and b.league is not None:
        return a.league == b.league and (h or w)
    return h and w


def fixture_ok(a: Teams, f: Teams) -> bool:
    """Venue game <-> FotMob fixture of its mapped league: kickoff within tolerance and one team equal by
    position; the other team is then identified by position."""
    return a.league == f.league and abs(a.kickoff - f.kickoff) <= KICKOFF_TOL and any(a.same(f))


def match_games(groups: list[list[Teams]], cands: list[Teams], ok, compatible=None
                ) -> tuple[list[int | str | None], set[int]]:
    """Each group (one game seen by one or two venues) -> the index of the one candidate any member qualifies
    for, SKIP_AMBIGUOUS, or None. A candidate claimed by several groups is ambiguous for all of them unless
    `compatible(group indices)` says they are one game. Also returns the candidates involved in an ambiguity."""
    hits = [{j for j, c in enumerate(cands) for g in grp if ok(g, c)} for grp in groups]
    owners = defaultdict(list)
    for i, js in enumerate(hits):
        for j in js:
            owners[j].append(i)
    out, ambiguous = [], set()
    for js in hits:
        j = next(iter(js), None)
        if len(js) == 1 and (len(owners[j]) == 1 or (compatible and compatible(owners[j]))):
            out.append(j)
        elif js:
            out.append(SKIP_AMBIGUOUS)
            ambiguous |= js
        else:
            out.append(None)
    return out, ambiguous


def can_go_to_et(markets: list[Market], fixture: Fixture | None) -> bool:
    """SPEC 7.2: True on any sign of a knockout match (a to-advance market on either venue, Kalshi's knockout
    flag, FotMob's bracket); False only on a sign it can't (FotMob numbered league round, Kalshi not knockout);
    unknown = True."""
    fm = fixture.can_go_to_et if fixture else None
    if fm is True or any(m.skip_reason == TO_ADVANCE or m.knockout is True for m in markets):
        return True
    return not (fm is False or any(m.knockout is False for m in markets))


@dataclass
class Game:
    markets: list[Market]  # both venues' markets for this game
    fixture: Fixture | None = None
    can_go_to_et: bool = True
    skip: str | None = None  # why the whole game goes to Skipped

    def fotmob_team(self, m: Market) -> str | None:
        """FotMob team id of a market's team, by position."""
        if not self.fixture or m.team_id is None:
            return None
        return {m.home_id: self.fixture.home_id, m.away_id: self.fixture.away_id}.get(m.team_id)


def _teams(m: Market, league: str | None, aliases: dict[str, str]) -> Teams:
    return Teams(m.kickoff, frozenset({norm(m.home, aliases)}), frozenset({norm(m.away, aliases)}), league)


def _fixture_teams(f: Fixture, aliases: dict[str, str]) -> Teams:
    return Teams(f.kickoff, frozenset({norm(f.home, aliases), norm(f.home_short, aliases)}),
                 frozenset({norm(f.away, aliases), norm(f.away_short, aliases)}), f.league_id)


def build_games(markets: list[Market], fixtures: dict[str, list[Fixture] | None], leagues: dict[str, str | None],
                aliases: dict[str, dict[str, str]]) -> list[Game]:
    """Venue markets -> games: Polymarket and Kalshi paired, each game matched to one FotMob fixture.

    fixtures: FotMob league id -> its upcoming fixtures (None = the league page isn't available this run).
    """
    ta = aliases.get("teams", {})
    by_game = defaultdict(list)
    for m in markets:
        by_game[(m.venue, m.game_id)].append(m)
    out, venue_games = [], {"polymarket": [], "kalshi": []}
    for (venue, _), ms in by_game.items():
        reasons = {m.skip_reason for m in ms}
        if reasons <= UNUSABLE:
            out.append(Game(ms, skip=SKIP_NOT_A_GAME if SKIP_NOT_A_GAME in reasons else "ambiguous home/away"))
        else:
            venue_games[venue].append(ms)

    def league(ms):
        return leagues.get(f"{ms[0].venue}:{ms[0].league}")

    pm, ks = venue_games["polymarket"], venue_games["kalshi"]
    pairs, amb_k = match_games([[_teams(ms[0], league(ms), ta)] for ms in pm],
                               [_teams(ms[0], league(ms), ta) for ms in ks], pair_ok)
    groups, paired = [], set()
    for ms, j in zip(pm, pairs):
        if j == SKIP_AMBIGUOUS:
            out.append(Game(ms, skip=SKIP_AMBIGUOUS))
        else:
            groups.append(ms + (ks[j] if j is not None else []))
            paired.add(j)
    for j, ms in enumerate(ks):
        if j in amb_k:
            out.append(Game(ms, skip=SKIP_AMBIGUOUS))
        elif j not in paired:
            groups.append(ms)

    # FotMob: every venue's view of a game must point to the same single fixture
    todo = []
    for ms in groups:
        heads = list({m.venue: m for m in ms}.values())
        keys = [f"{m.venue}:{m.league}" for m in heads]
        ids = {leagues[k] for k in keys if leagues.get(k)}
        if not ids:
            out.append(Game(ms, skip=SKIP_UNMAPPED if any(k not in leagues for k in keys) else SKIP_NO_LEAGUE))
        elif any(fixtures.get(i) is None for i in ids):
            out.append(Game(ms, skip=SKIP_LOADING))
        else:
            todo.append((ms, [_teams(m, leagues.get(f"{m.venue}:{m.league}"), ta) for m in heads]))
    # a Polymarket-only and a Kalshi-only game whose names didn't pair but that each match the same fixture are
    # one game; two claimants from the same venue are ambiguous
    venues = [{m.venue for m in ms} for ms, _ in todo]

    def one_game(owners):
        return sum(len(venues[i]) for i in owners) == len(set().union(*(venues[i] for i in owners)))

    cands = [f for fs in fixtures.values() for f in fs or []]
    found, _ = match_games([t for _, t in todo], [_fixture_teams(f, ta) for f in cands], fixture_ok, one_game)
    merged = defaultdict(list)
    for (ms, _), j in zip(todo, found):
        if j is None or j == SKIP_AMBIGUOUS:
            out.append(Game(ms, skip=SKIP_NO_TEAM if j is None else SKIP_AMBIGUOUS))
        else:
            merged[j] += ms
    out += [Game(ms, cands[j], can_go_to_et(ms, cands[j])) for j, ms in merged.items()]
    return out


def match_player(name: str, team_ids: list[str], histories: dict, aliases: dict[str, dict[str, str]]) -> str:
    """FotMob player id whose normalized name equals the venue's among players who appeared for these teams,
    or SKIP_NO_PLAYER / SKIP_AMBIGUOUS_PLAYER. histories: FotMob team id -> list[Match]."""
    pa = aliases.get("players", {})
    target = norm(name, pa)
    ids = {p.player_id for t in team_ids for m in histories.get(t, []) for p in m.players or []
           if p.team_id == t and target and norm(p.name, pa) == target}
    return next(iter(ids)) if len(ids) == 1 else SKIP_AMBIGUOUS_PLAYER if ids else SKIP_NO_PLAYER


def outcome_key(m: Market, side: str, game_key: str, et: bool) -> tuple:
    """(game, period, family, team position, line, direction) [+ venue, player]: equal keys settle on the same
    outcome for this match (6.4). Spreads are put in home terms: (away, L, yes) = (home, -L, no).
    Never merged: player markets (different windows and rules per venue); Kalshi's extra-time-inclusive families
    (ET_FAMILIES) when the match can go to extra time."""
    team = None if m.team_id is None else "home" if m.team_id == m.home_id else "away"
    line, direction = m.line, side
    if m.family is F.SPREAD and team == "away":
        team, line, direction = "home", -line, "no" if side == "yes" else "yes"
    key = (game_key, m.period, m.family.value, team, line, direction)
    if m.family in PLAYER:
        return key + (m.venue, norm(m.player))
    if et and m.family in ET_FAMILIES:
        return key + (m.venue,)
    return key


@dataclass
class Leg:
    key: tuple
    contracts: list[tuple[Market, str]] = field(default_factory=list)  # every equivalent (contract, side)


def dedupe(game: Game) -> list[Leg]:
    """One leg per outcome, keeping every equivalent contract. NO sides only where the venue has a real NO ask,
    never for player markets (6.4). The price choice among contracts is step 6 (analytics.cheaper)."""
    legs: dict[tuple, Leg] = {}
    gk = game.fixture.id if game.fixture else game.markets[0].game_id
    for m in game.markets:
        if m.family is None or m.skip_reason:
            continue
        for side in ("yes", "no"):
            if side == "no" and (m.no_ask is None or m.family in PLAYER):
                continue
            k = outcome_key(m, side, gk, game.can_go_to_et)
            legs.setdefault(k, Leg(k)).contracts.append((m, side))
    return list(legs.values())
