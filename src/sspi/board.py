"""The only I/O glue (SPEC 8.2): discover -> match -> FotMob fill -> compute -> site/data JSON.

`assemble` is pure (tests feed it synthetic games and histories); `run` does the fetching; `write` the files.
Published JSON holds conclusions only (SPEC 3): legs, hit rates, hit/miss rows with date, opponent, H/A,
competition and the value vs the line. Never Match records, lineups or player stat tables.
"""

import json
import re
import shutil
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from sspi import analytics as an
from sspi import ledger
from sspi.config import (
    ABBR_DROP_TOKENS,
    ALIASES,
    EARLY_SKIP_HOURS,
    EUROPEAN_LEAGUE_IDS,
    LEAGUES,
    LOW_P,
    MAJOR_LEAGUES,
    MODEL_VERSION,
    MAX_PRICE,
    MIN_GAMES,
    MIN_HIT_RATE,
    OBSCURE_MIN_GAMES,
    OBSCURE_MIN_HIT_RATE,
    OPP_WEIGHT,
    SAFE_P_MIN,
    STATS_MIN_INTERVAL,
    TEAM_ABBR,
)
from sspi.flags import flags, worst
from sspi.markets import (
    SKIP_LOADING,
    TEAM_FAMILIES,
    Missing,
    Record,
    et_rule,
    hit,
    other,
    player_sample,
    team_sample,
    value,
)
from sspi.matching import (
    PLAYER,
    SKIP_AMBIGUOUS_PLAYER,
    SKIP_NO_PLAYER,
    SKIP_NO_TEAM,
    Game,
    build_games,
    dedupe,
    fold,
    load_aliases,
    load_leagues,
    match_player,
)
from sspi.models import Family, Market, Match, SourceStatus, labels
from sspi.sources import fotmob, kalshi, polymarket
from sspi.sources._http import Throttle

F = Family
SKIP_NO_ASK = "no ask"
SKIP_OBSCURE = "obscure league below 90%/10 games"
MAJOR_IDS = set(MAJOR_LEAGUES.values())
LEAGUE_NAMES = {v: k for k, v in MAJOR_LEAGUES.items()}
OLD = datetime(1900, 1, 1, tzinfo=UTC)  # no known season start: no season break drawn
UA = {"User-Agent": "Mozilla/5.0 (sspi refresh)"}
NY = ZoneInfo("America/New_York")
# shortcut: cups are told apart by name (FotMob has no cup marker, step 5); add a word when a cup slips through
CUP = re.compile(r"cup|pokal|copa|coppa|coupe|ta[cç]a|beker|trophy|shield", re.I)
# Form tab / comparison bars (SPEC 9): (family, line, seen from the team or its opponent)
FORM = {"scored 1+": (F.TEAM_TOTAL, 0.5, False), "conceded 1+": (F.TEAM_TOTAL, 0.5, True),
        "over 2.5": (F.TOTAL, 2.5, False), "btts": (F.BTTS, None, False),
        "over 9.5 corners": (F.CORNERS, 9.5, False), "scored first": (F.FIRST_TO_SCORE, None, False)}


def _r(x: float | None, d: int = 4) -> float | None:
    return None if x is None else round(x, d)


def primary_league(ms: list[Match]) -> tuple[str, str | None] | None:
    """(FotMob league id, name) most common in the window, cups and European competitions left out (7.3)."""
    c = Counter((m.league_id, m.competition) for m in ms
                if m.league_id not in EUROPEAN_LEAGUE_IDS and not CUP.search(m.competition or ""))
    return c.most_common(1)[0][0] if c else None


def fill_needed(kickoffs: list[datetime], now: datetime, incomplete: bool) -> bool:
    """SPEC 8.2 early skip: spend FotMob budget only when a mapped game kicks off within EARLY_SKIP_HOURS or some
    team's history is still incomplete (so the first fill keeps going on quiet days)."""
    return incomplete or any(k - now <= timedelta(hours=EARLY_SKIP_HOURS) for k in kickoffs)


def classify(p_adj: float, p_raw: float, n: int, major: bool, over_price: bool, capped: bool = False) -> str | None:
    """Class at the default thresholds (6.1-6.3); the browser can re-filter on the published numbers.
    `capped`: the two teams' records come from different leagues, so the leg is risky at most (7.3).
    None = an obscure-league leg below 90% / 10 games, or capped (obscure legs are never risky): Skipped."""
    p_adj, p_raw = round(p_adj, 9), round(p_raw, 9)
    if not major and (capped or not (p_raw >= OBSCURE_MIN_HIT_RATE and n >= OBSCURE_MIN_GAMES)):
        return None
    if over_price:
        return "over_price"
    if not major:
        return "safe"  # the Risky toggle never adds obscure-league legs
    if n < MIN_GAMES:
        return "thin"
    return "safe" if p_adj >= SAFE_P_MIN and p_raw >= MIN_HIT_RATE and not capped else "risky"


def _contract(m: Market, side: str, fetched: dict[str, datetime]) -> dict:
    """Price block: the venue's own ask for this side (SPEC 3), fee, all-in cost; spread of the one book."""
    ask = m.yes_ask if side == "yes" else m.no_ask
    if ask is not None and not 0 < ask < 1:
        ask = None
    coef = m.fee_theta if m.venue == "polymarket" else m.fee_multiplier
    c = None if ask is None or coef is None else an.cost(m.venue, ask, coef)
    spread = None if m.yes_ask is None or m.yes_bid is None else m.yes_ask - m.yes_bid
    return {"venue": m.venue, "market_id": m.market_id, "side": side,
            "label": m.yes_label if side == "yes" else m.no_label, "ask": ask,
            "bid": m.yes_bid if side == "yes" else None, "spread": _r(spread), "fee": _r(c and c - ask, 6),
            "cost": _r(c, 6), "fetched_at": fetched[m.venue].isoformat()}


def _no_price(c: dict) -> str:
    """Why the leg's cheapest contract has no usable price (6.2), for its flag."""
    return f"ask {c['ask']:.2f}, no bid" if c["spread"] is None else f"ask {c['ask']:.2f}, spread {c['spread']:.2f}"


def _table_row(m: Match, t: str) -> dict:
    """One past match of team `t`, published once per match file: regulation score and corners from t's side."""
    def score(period):
        try:
            return value(F.WINNER, period, m, t)
        except Missing:
            return None

    home = m.home_id == t
    row = {"date": m.kickoff.date().isoformat(), "opponent": m.away if home else m.home, "ha": "H" if home else "A",
           "competition": m.competition, "score": score("full"), "ht": score("1h")}
    if m.corners_home is not None and m.corners_away is not None:
        row["corners"] = f"{m.corners_home}-{m.corners_away}" if home else f"{m.corners_away}-{m.corners_home}"
    if m.extra_time:
        row["aet"] = True
    return row


def _refs(r: Record, subjects: tuple[str, ...], pos: dict[str, tuple[int, dict[str, int]]]) -> dict:
    """A window as [table, row] references into the match file's tables, its hit/miss list and the value each
    match compared with the line (leg detail, SPEC 9)."""
    refs = []
    for m in r.matches:
        t = next(s for s in subjects if s in (m.home_id, m.away_id))
        refs.append([pos[t][0], pos[t][1][m.id]])
    return {"refs": refs, "hits": r.hits, "values": r.values}


def _home_away(r: Record, team: str) -> tuple[float | None, float | None]:
    split = {True: [], False: []}
    for m, h in zip(r.matches, r.hits):
        split[m.home_id == team].append(h)
    return tuple(sum(x) / len(x) if x else None for x in (split[True], split[False]))


def _team_of_player(pid: str, teams: list[str], hist: dict[str, list[Match]]) -> str:
    return next(t for t in teams for x in hist.get(t, []) for p in x.players or []
                if p.player_id == pid and p.team_id == t)


def _sample(game: Game, m: Market, side: str, hist, incomplete, aliases):
    """("team" | "pooled" | "player", sample, team id, opponent id, player id) or a Skip reason."""
    f = game.fixture
    if m.family in PLAYER:
        tid = game.fotmob_team(m)
        teams = [tid] if tid else [f.home_id, f.away_id]
        if any(t in incomplete for t in teams):
            return SKIP_LOADING
        pid = match_player(m.player, teams, hist, aliases)
        if pid in (SKIP_NO_PLAYER, SKIP_AMBIGUOUS_PLAYER):
            return pid
        team = tid or _team_of_player(pid, teams, hist)
        r = player_sample(m.venue, m.family, m.line, pid, hist.get(team, []))
        return r if isinstance(r, str) else ("player", r, team, None, pid)
    if m.family in TEAM_FAMILIES:
        team = game.fotmob_team(m)
        if team is None:
            return SKIP_NO_TEAM
        opp = f.away_id if team == f.home_id else f.home_id
    else:
        team, opp = f.home_id, f.away_id
    s = team_sample(m.venue, m.family, m.period, side, m.line, team, opp, hist.get(team, []), hist.get(opp, []),
                    team_complete=team not in incomplete, opp_complete=opp not in incomplete,
                    can_go_to_et=game.can_go_to_et)
    if isinstance(s, str):
        return s
    return ("team" if m.family in TEAM_FAMILIES else "pooled", s, team, opp, None)


def _h2h(f, hist: dict[str, list[Match]], pos) -> list[list[int]]:
    """[table, row] refs of the two teams' meetings, newest first, each match once.
    shortcut: only meetings inside the two published windows (last 20 each), not the whole FotMob cache;
    widen when the fill hands assemble older cached matches."""
    seen = {}
    for t, o in ((f.home_id, f.away_id), (f.away_id, f.home_id)):
        for x in hist.get(t, []):
            if o in (x.home_id, x.away_id) and x.id not in seen:
                seen[x.id] = (x.kickoff, [pos[t][0], pos[t][1][x.id]])
    return [ref for _, ref in sorted(seen.values(), key=lambda v: v[0], reverse=True)]


def _form(team: str, ms: list[Match]) -> dict:
    out = {}
    for name, (family, line, conceded) in FORM.items():
        hits = []
        for m in ms:
            try:
                hits.append(hit(family, "full", m, other(m, team) if conceded else team, line))
            except Missing:
                pass
        out[name] = {"hits": hits, "h": sum(hits), "n": len(hits)}
    return out


def _abbr_candidates(name: str) -> list[str]:
    """Badge abbreviations to try, best first. The override (if any) is the only candidate."""
    words = [w for w in re.sub(r"[\W_]+", " ", fold(name)).split() if not w.isdigit() and w not in ABBR_DROP_TOKENS]
    words = words or [w for w in re.sub(r"[\W_]+", " ", fold(name)).split()] or ["x"]
    if (o := TEAM_ABBR.get(" ".join(words))) is not None:
        return [o]
    w, joined = words[0], "".join(words)
    out = [w[:3]]
    if len(words) > 1:
        out += [w[0] + words[1][:2], "".join(x[0] for x in words[:3]), w[0] + words[1][0] + words[1][-1]]
    else:
        out += [w[0] + "".join(c for c in w[1:] if c not in "aeiouy" + w[0])[:2], w[:2] + w[-1]]
    out += [joined[0] + a + b for i, a in enumerate(joined[1:], 1) for b in joined[i + 1:]]
    return list(dict.fromkeys(c.upper() for c in out if len(c) == 3))


def abbreviations(teams: dict[str, str]) -> dict[str, str]:
    """{team id: name} -> {team id: 3-letter badge abbreviation}, unique across the site (SPEC 9).

    Stateless and independent of input order. In a clash the one team that reached the code with the fewest moves
    keeps it (an override holder always does); if several tie, they all move to their next candidate. When nobody
    in a clash can move, the lowest id keeps it and the rest get a digit. A team's abbreviation changes only when a colliding team appears on the board."""
    cands = {t: _abbr_candidates(n) for t, n in teams.items()}
    at = dict.fromkeys(teams, 0)
    while True:
        groups = defaultdict(list)
        for t in sorted(at, key=lambda t: (len(t), t)):
            groups[cands[t][at[t]]].append(t)
        clashes = [g for g in groups.values() if len(g) > 1]
        if not clashes:
            return {t: cands[t][i] for t, i in at.items()}
        moved = False
        for g in clashes:
            first = min(at[t] for t in g)
            keep = [t for t in g if at[t] == first]
            for t in g:
                if (len(keep) > 1 or t != keep[0]) and at[t] + 1 < len(cands[t]):  # overrides have one candidate
                    at[t] += 1
                    moved = True
        if not moved:
            for g in clashes:
                for k, t in enumerate(g[1:], 2):
                    cands[t].append(cands[t][at[t]][:2] + str(k % 10))
                    at[t] = len(cands[t]) - 1


def _game(g: Game, abbr: dict[str, str]) -> dict:
    f = g.fixture
    league = LEAGUE_NAMES.get(f.league_id) or next((m.league_name for m in g.markets if m.league_name), None)

    def team(i, name):
        return {"id": i, "name": name, "abbr": abbr[i]}

    return {"id": f.id, "league_id": f.league_id, "league": league, "kickoff": f.kickoff.isoformat(),
            "date": f.kickoff.astimezone(NY).date().isoformat(),
            "home": team(f.home_id, f.home), "away": team(f.away_id, f.away), "can_go_to_et": g.can_go_to_et,
            "venues": sorted({m.venue for m in g.markets}),
            # the Polymarket event slug the browser fetches live prices from (8.3)
            "polymarket": next((m.game_id for m in g.markets if m.venue == "polymarket"), None)}


def _skip(reason: str, ms: list[Market], label: str | None = None) -> dict:
    m = ms[0]
    return {"reason": reason, "venue": "+".join(sorted({x.venue for x in ms})), "league": m.league,
            "game": f"{m.home} v {m.away}", "kickoff": m.kickoff.isoformat(),
            "market_id": m.market_id if len(ms) == 1 else None, "label": label or m.yes_label, "count": 1}


def assemble(games: list[Game], hist: dict[str, list[Match]], incomplete: set[str],
             season_start: dict[str, datetime], statuses: list[SourceStatus], now: datetime,
             aliases: dict[str, dict[str, str]]) -> dict:
    """Games and histories -> {"board", "matches", "leagues", "skipped"} JSON-ready dicts."""
    fetched = {s.source: s.fetched_at for s in statuses}
    board_legs, board_games, matches, skipped = [], [], {}, []
    leagues_of = {t: primary_league(ms) for t, ms in hist.items()}
    cards = defaultdict(lambda: defaultdict(dict))  # league -> card label -> team name -> (h, n)
    abbr = abbreviations({t: n for g in games if g.fixture and not g.skip
                          for t, n in ((g.fixture.home_id, g.fixture.home), (g.fixture.away_id, g.fixture.away))})
    for g in games:
        if g.skip or g.fixture is None:
            item = _skip(g.skip or SKIP_NO_TEAM, g.markets, f"{len(g.markets)} markets")
            item["count"] = len(g.markets)
            skipped.append(item)
            continue
        f = g.fixture
        names = {f.home_id: f.home, f.away_id: f.away}
        major = f.league_id in MAJOR_IDS
        skipped += [_skip(m.skip_reason, [m]) for m in g.markets if m.skip_reason]
        details, rules = [], {}
        pos = {t: (i, {x.id: j for j, x in enumerate(hist.get(t, []))}) for i, t in enumerate((f.home_id, f.away_id))}
        prim = tuple(leagues_of.get(t) for t in (f.home_id, f.away_id))
        mixed = None in prim or prim[0][0] != prim[1][0]
        for leg in dedupe(g):
            m, side = next((c for c in leg.contracts if c[1] == "yes"), leg.contracts[0])
            label = m.yes_label if side == "yes" else m.no_label
            ms = [c[0] for c in leg.contracts]
            contracts = [_contract(x, s, fetched) for x, s in leg.contracts]
            priced = an.cheaper({i: c["cost"] for i, c in enumerate(contracts)})
            if not priced:
                skipped.append(_skip(SKIP_NO_ASK, ms, label))
                continue
            best = an.cheaper({i: c["cost"] for i, c in enumerate(contracts) if an.usable(c["ask"], c["spread"])})
            got = _sample(g, m, side, hist, incomplete, aliases)
            if isinstance(got, str):
                skipped.append(_skip(got, ms, label))
                continue
            kind, s, team, opp, pid = got
            if kind == "team":
                rec = s.team
                p_adj, p_raw, n = an.blend(s.team.h, s.team.n, s.opp.h, s.opp.n)
            else:
                rec = s if kind == "player" else s.pooled
                shrink = an.shrink_one_sided if kind == "player" else an.shrink  # player legs have no complement
                p_adj, p_raw, n = shrink(rec.h, rec.n), rec.h / rec.n, rec.n
            chosen = contracts[best[0]] if best else None  # None: every ask is an empty book (6.2) -> thin
            cls = "thin" if chosen is None else \
                classify(p_adj, p_raw, n, major, chosen["ask"] > MAX_PRICE, kind != "player" and mixed)
            if cls is None:
                skipped.append(_skip(SKIP_OBSCURE, ms, label))
                continue
            involved = [team] if kind != "pooled" else [team, opp]
            starts = [season_start[t] for t in involved if t in season_start]
            last10, brk = an.squares(rec.hits, rec.kickoffs, min(starts) if starts else OLD)
            fs = flags(kickoff=f.kickoff, n=n, spread=chosen and chosen["spread"],
                       no_price=None if chosen else _no_price(contracts[priced[0]]),
                       last_played=[hist[t][0].kickoff for t in involved if hist.get(t)],
                       team_raw=s.team.h / s.team.n if kind == "team" else None,
                       opp_raw=s.opp.h / s.opp.n if kind == "team" else None,
                       home_away=_home_away(rec, team) if kind == "team" else None, player=kind == "player",
                       own_goal_rule=m.venue == "kalshi" and m.family in (F.PLAYER_GOALS, F.PLAYER_SCORE_OR_ASSIST),
                       edge=chosen and an.edge(p_adj, chosen["cost"]),
                       leagues=None if kind == "player" else tuple(p and (p[1] or p[0]) for p in prim))
            row = {"key": "|".join("" if x is None else str(x) for x in leg.key), "game": f.id,
                   "league": f.league_id, "kickoff": f.kickoff.isoformat(), "label": label, "kind": kind,
                   "family": m.family.value, "period": m.period, "line": m.line, "side": side,
                   "team": names.get(team) if kind != "pooled" else None, "player": m.player, "class": cls,
                   "p_adj": p_adj, "p_raw": p_raw, "n": n,  # unrounded: complements sum to 1
                   "team_h": s.team.h if kind != "player" else rec.h,
                   "team_n": s.team.n if kind != "player" else rec.n,
                   "opp_h": s.opp.h if kind != "player" else None, "opp_n": s.opp.n if kind != "player" else None,
                   "streak": an.streak(rec.hits), "last10": last10, "season_break": brk,
                   "edge_adj": chosen and _r(an.edge(p_adj, chosen["cost"])),
                   "edge_raw": chosen and _r(an.edge(p_raw, chosen["cost"])),
                   "best": best[0] if best else None, "contracts": contracts, "flags": fs, "flag": worst(fs),
                   # what the ledger grades with (8.5): FotMob ids and the hit definition, no stats
                   "team_id": team if kind != "pooled" else None, "player_id": pid,
                   "incl_et": kind != "player" and et_rule(m.venue, m.family, side, g.can_go_to_et) == "et",
                   "leagues": [p and p[0] for p in prim]}
            board_legs.append(row)
            window = {"team": _refs(rec, (team,) if kind != "pooled" else (team, opp), pos)}
            if kind == "team":
                window["opp"] = _refs(s.opp, (opp,), pos)
            missing = dict(Counter(rec.missing) + Counter(s.opp.missing if kind == "team" else {}))
            extra = {}
            if kind == "team":  # the blend's two shrunk parts (7.3), so the detail shows how p_adj is made
                extra["components"] = {"team_s": an.shrink(s.team.h, s.team.n), "opp_s": an.shrink(s.opp.h, s.opp.n),
                                       "w": OPP_WEIGHT}
            details.append({**row, **extra, "contracts": [{**c, "rules": rules.setdefault(x.rules, len(rules))}
                                                 for c, (x, _) in zip(contracts, leg.contracts)],
                            "window": window, "missing": missing})
            if kind != "player":
                card = labels(m.family, m.period, "Team", "Opponent", m.line)[side == "no"]
                for t, r in ((team, s.team), (opp, s.opp)) if kind == "pooled" else ((team, s.team),):
                    cards[f.league_id][card].setdefault(names[t], (r.h, r.n))
        game = _game(g, abbr)
        board_games.append(game)
        matches[f.id] = {"game": game,
                         "matches": [[_table_row(x, t) for x in hist.get(t, [])] for t in (f.home_id, f.away_id)],
                         "rules": list(rules), "legs": details, "h2h": _h2h(f, hist, pos),
                         "form": {t: _form(t, hist.get(t, [])) for t in (f.home_id, f.away_id)}}

    leagues = {}
    for lid, by_card in cards.items():
        out = []
        for card, teams in sorted(by_card.items()):
            top = sorted(((t, h, n) for t, (h, n) in teams.items() if n >= MIN_GAMES),
                         key=lambda x: (-x[1] / x[2], -x[2], x[0]))[:10]
            if top:
                out.append({"label": card, "teams": [{"team": t, "h": h, "n": n} for t, h, n in top]})
        leagues[lid] = {"league_id": lid, "league": LEAGUE_NAMES.get(lid), "cards": out}

    counts = Counter()
    for s in skipped:
        counts[s["reason"]] += s["count"]
    sources = [s.model_dump(mode="json") for s in statuses]
    return {"board": {"generated_at": now.isoformat(), "sources": sources, "games": board_games, "legs": board_legs},
            "matches": matches, "leagues": leagues,
            "skipped": {"generated_at": now.isoformat(), "counts": dict(counts.most_common()), "items": skipped}}


def write(out: dict, d: Path = Path("site/data")) -> None:
    """board/index.json (games, sources, dates) + board/{New York date}.json (legs), skipped.json,
    match/{id}.json, league/{id}.json. Old board, match and league files are removed first."""
    (d / "board.json").unlink(missing_ok=True)  # pre-split layout
    for sub in ("board", "match", "league"):
        shutil.rmtree(d / sub, ignore_errors=True)
        (d / sub).mkdir(parents=True)

    def dump(p: Path, obj):
        p.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))

    b = out["board"]
    date_of = {g["id"]: g["date"] for g in b["games"]}
    days = defaultdict(list)
    for leg in b["legs"]:
        days[date_of[leg["game"]]].append(leg)
    games = Counter(g["date"] for g in b["games"])
    dates = [{"date": day, "games": games[day], "legs": len(days[day])} for day in sorted(games)]
    dump(d / "board" / "index.json", {"generated_at": b["generated_at"], "model_version": MODEL_VERSION,
                                      "sources": b["sources"], "major_leagues": list(MAJOR_LEAGUES.values()),
                                      # the browser's filters: defaults it may only tighten (SPEC 6.3, 9)
                                      "thresholds": {"SAFE_P_MIN": SAFE_P_MIN, "MIN_HIT_RATE": MIN_HIT_RATE,
                                                     "MIN_GAMES": MIN_GAMES, "MAX_PRICE": MAX_PRICE, "LOW_P": LOW_P},
                                      "dates": dates, "games": b["games"]})
    for day in sorted(games):
        dump(d / "board" / f"{day}.json", {"date": day, "generated_at": b["generated_at"], "legs": days[day]})
    dump(d / "skipped.json", out["skipped"])
    for i, obj in out["matches"].items():
        dump(d / "match" / f"{i}.json", obj)
    for i, obj in out["leagues"].items():
        dump(d / "league" / f"{i}.json", obj)


def run(budget: int, only_leagues: set[str] | None = None, ledger_dir: Path | None = None) -> tuple[dict, dict]:
    """Fetch everything and assemble. `only_leagues`: dev limit to these venue league codes (case-insensitive).
    `ledger_dir`: record and grade the forward-test ledger there (8.5). Returns (output, report)."""
    t0, now = time.monotonic(), datetime.now(UTC)
    markets, statuses = [], []
    for mod in (polymarket, kalshi):
        with httpx.Client(base_url=mod.BASE, headers=UA, timeout=30) as c:
            ms, st = mod.discover(c, datetime.now(UTC))
        markets += ms
        statuses.append(st)
    if only_leagues:
        markets = [m for m in markets if m.league.lower() in only_leagues]

    leagues, aliases = load_leagues(LEAGUES), load_aliases(ALIASES)
    needed = sorted({leagues[k] for m in markets if leagues.get(k := f"{m.venue}:{m.league}")})
    with httpx.Client(headers=UA, timeout=30, follow_redirects=True) as c:
        fm = fotmob.FotMob(Throttle(c, STATS_MIN_INTERVAL, blocking=True), now=now, budget=budget)
        fixtures = {i: fm.league_fixtures(i) for i in needed}  # league pages first (SPEC 5)
        games = build_games(markets, fixtures, leagues, aliases)
        todo = [(g.fixture.kickoff, g.fixture.league_id in MAJOR_IDS, g.fixture.home_id, g.fixture.away_id)
                for g in games if g.fixture]
        # cache-only pass (budget 0, no requests) tells whether any history is incomplete
        dry = fotmob.FotMob(fm.t, now=now, budget=0).fill(todo)
        fill_skipped = not fill_needed([k for k, *_ in todo], now, bool(dry.incomplete))
        fill = dry if fill_skipped else fm.fill(todo)
        out = assemble(games, fill.histories, set(fill.incomplete), fill.season_start, statuses + [fill.status], now,
                       aliases)
        led = None
        if ledger_dir is not None:
            try:  # the ledger never stops the site (8.5); grading reads cached match records, fetches within budget
                led = ledger.update(ledger_dir, out["board"]["legs"], fm.match, now)
            except Exception as e:  # noqa: BLE001
                led = {"error": f"{type(e).__name__}: {e}"}
    major_teams = {t for g in games if g.fixture and g.fixture.league_id in MAJOR_IDS
                   for t in (g.fixture.home_id, g.fixture.away_id)}
    report = {
        "games": {"polymarket": len({m.game_id for m in markets if m.venue == "polymarket"}),
                  "kalshi": len({m.game_id for m in markets if m.venue == "kalshi"}),
                  "matched": sum(g.fixture is not None for g in games),
                  "skipped": dict(Counter(g.skip for g in games if g.skip).most_common())},
        "legs": dict(Counter(leg["class"] for leg in out["board"]["legs"]).most_common()),
        "skipped": out["skipped"]["counts"],
        "fotmob": {"fetched": fm.fetched, "cached": fill.cached, "budget_left": fm.budget, "fill_skipped": fill_skipped,
                   "errors": fill.errors, "blocked": fill.blocked,
                   "incomplete_major": len(set(fill.incomplete) & major_teams),
                   "incomplete_other": len(set(fill.incomplete) - major_teams), "teams": len(fill.histories)},
        "sources": [s.model_dump(mode="json") for s in statuses + [fill.status]],
        "ledger": led,
        "seconds": round(time.monotonic() - t0),
    }
    return out, report
