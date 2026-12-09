"""Kalshi discovery + markets -> Market (SPEC 4.2, DATA_SOURCES S6/S8).

Kalshi events carry no kickoff time, so games come from /milestones (start_date, home/away team ids),
joined to events by league + event code (`KXEPLGOAL-26DEC06TOTARS` -> EPL, 26DEC06TOTARS).
"""

import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta

import httpx

from sspi.config import DISCOVERY_DAYS, KALSHI_MIN_INTERVAL
from sspi.models import Family, Market, SourceStatus, labels
from sspi.sources._http import Throttle

BASE = "https://api.elections.kalshi.com/trade-api/v2"
MILESTONE_TYPE = "soccer_tournament_multi_leg"

F = Family
FAMILIES = {
    "GAME": (F.WINNER, "full"), "1H": (F.WINNER, "1h"), "2H": (F.WINNER, "2h"),
    "SPREAD": (F.SPREAD, "full"), "1HSPREAD": (F.SPREAD, "1h"), "2HSPREAD": (F.SPREAD, "2h"),
    "TOTAL": (F.TOTAL, "full"), "1HTOTAL": (F.TOTAL, "1h"), "2HTOTAL": (F.TOTAL, "2h"),
    "BTTS": (F.BTTS, "full"), "1HBTTS": (F.BTTS, "1h"), "2HBTTS": (F.BTTS, "2h"),
    "TEAMTOTAL": (F.TEAM_TOTAL, "full"), "FTTS": (F.FIRST_TO_SCORE, "full"),
    "CORNERS": (F.CORNERS, "full"), "TCORNERS": (F.TEAM_CORNERS, "full"),
    "GOAL": (F.PLAYER_GOALS, "full"), "AST": (F.PLAYER_ASSISTS, "full"),
    "SOA": (F.PLAYER_SCORE_OR_ASSIST, "full"),
}
NOT_THRESHOLD = {"SCORE": "exact score", "1HSCORE": "exact score", "ADVANCE": "to advance",
                 "FIRSTGOAL": "first goalscorer"}
SUFFIXES = sorted([*FAMILIES, *NOT_THRESHOLD], key=len, reverse=True)  # longest first: 2HTOTAL before TOTAL
NAME_ORDER = ["GAME", "TOTAL", "SPREAD", "BTTS", "TEAMTOTAL", "1H", "2H", "1HTOTAL", "2HTOTAL", "1HSPREAD",
              "2HSPREAD", "1HBTTS", "2HBTTS", "FTTS", "CORNERS", "TCORNERS", "ADVANCE", "SCORE", "1HSCORE",
              "GOAL", "AST", "SOA", "FIRSTGOAL"]
LINED = {F.SPREAD, F.TOTAL, F.TEAM_TOTAL, F.CORNERS, F.TEAM_CORNERS, F.PLAYER_GOALS, F.PLAYER_ASSISTS,
         F.PLAYER_SCORE_OR_ASSIST}
TEAM_REQUIRED = {F.WINNER, F.SPREAD, F.TEAM_TOTAL, F.FIRST_TO_SCORE, F.TEAM_CORNERS}
PLAYER = {F.PLAYER_GOALS, F.PLAYER_ASSISTS, F.PLAYER_SCORE_OR_ASSIST}


def split_series(series: str, leagues: set[str] | None = None) -> tuple[str, str] | None:
    """`KXUEL2HTOTAL` -> ("UEL", "2HTOTAL"); None when no known suffix fits.

    Splits can collide (`KXTSTCORNERS` = TST+CORNERS or TS+TCORNERS), so with `leagues` given only a split
    whose league is in it counts, and more than one such split is ambiguous (None).
    """
    s = series.removeprefix("KX")
    splits = [(s[: -len(x)], x) for x in SUFFIXES if s.endswith(x) and len(s) > len(x)]
    if leagues is None:
        return splits[0] if splits else None
    splits = [sp for sp in splits if sp[0] in leagues]
    return splits[0] if len(splits) == 1 else None


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _dollars(v) -> float | None:
    return None if v is None else float(v)


def _title_pair(title: str) -> tuple[str, str] | None:
    parts = title.split(":")[0].split(" vs ")
    return (parts[0].strip(), parts[1].strip()) if len(parts) == 2 else None


def _milestone_key(m: dict) -> tuple[str, str] | None:
    """(league, event code) from the milestone's primary event ticker."""
    for ticker in m.get("primary_event_tickers") or []:
        series, _, code = ticker.partition("-")
        if (sp := split_series(series)) and sp[1] == "GAME" and code:  # GAME splits have no collisions
            return sp[0], code
    return None


def _classify(suffix, series, mk, ids: dict[str, str]) -> dict:
    if suffix in NOT_THRESHOLD:
        return {"skip_reason": f"not a threshold market: {NOT_THRESHOLD[suffix]}"}
    if suffix not in FAMILIES:
        return {"skip_reason": f"unknown market type: {series}"}
    family, period = FAMILIES[suffix]
    team_id = (mk.get("custom_strike") or {}).get("soccer_team")
    tail = mk["ticker"].rsplit("-", 1)[-1]
    if family is F.WINNER and tail == "TIE":
        family, team_id = F.DRAW, None
    if family is F.FIRST_TO_SCORE and tail == "NONE":
        family, team_id = F.NO_GOAL, None
    team = ids.get(team_id)
    if family in TEAM_REQUIRED and team is None:
        return {"skip_reason": "ambiguous team", "team_id": team_id}
    strike, floor = mk.get("strike_type"), mk.get("floor_strike")
    line = None
    if family is F.PLAYER_SCORE_OR_ASSIST:
        line = 0.5  # "score or assist" = goals + assists >= 1
    elif family in LINED and floor is not None and strike in ("greater", "greater_or_equal"):
        line = float(floor) - (0.5 if strike == "greater_or_equal" else 0)  # "N+" -> over N-0.5
        if family is F.SPREAD:
            line = -line  # "X wins by more than 1.5" = X -1.5
    if family in LINED and line is None:
        return {"skip_reason": "missing line"}
    player = None
    if family in PLAYER:
        player, sep, _ = mk.get("title", "").partition(": ")
        if not sep or not player:
            return {"skip_reason": "missing player name"}
    other = next((n for i, n in ids.items() if i != team_id), None)
    yes, no = labels(family, period, team, other, line, player)
    return dict(family=family, period=period, team=team, team_id=team_id, line=line, player=player,
                yes_label=yes, no_label=no)


def parse_game(events: list[dict], milestone: dict, fees: dict[str, float]) -> list[Market]:
    """All events of one game -> its active markets, with one home/away name pair for the game."""
    details = milestone["details"]
    home_id, away_id = details["home_team_id"], details["away_team_id"]
    league, code = _milestone_key(milestone)
    by_suffix = {sp[1]: e for e in events if (sp := split_series(e["series_ticker"], {league}))}
    name_event = next((by_suffix[s] for s in NAME_ORDER if s in by_suffix), events[0])
    names = _title_pair(name_event["title"])
    ok = names is not None
    if ok and "GAME" in by_suffix:  # the winner markets name each team id: the title order must agree
        for mk in by_suffix["GAME"]["markets"]:
            tid = (mk.get("custom_strike") or {}).get("soccer_team")
            side = (mk.get("yes_sub_title") or "").removeprefix("Reg Time: ")  # cup ties prefix the side
            if tid in (home_id, away_id) and side != names[tid == away_id]:
                ok = False
    home, away = names or ("", "")
    ids = {home_id: home, away_id: away}
    base = dict(venue="kalshi", game_id=f"{league}-{code}", kickoff=_ts(milestone["start_date"]), league=league,
                league_name=details.get("league"), knockout=details.get("is_ko"), home=home, away=away,
                home_id=home_id, away_id=away_id)
    out = []
    for ev in events:
        series = ev["series_ticker"]
        suffix = (split_series(series, {league}) or ("", None))[1]
        for mk in ev.get("markets", []):
            if mk.get("status") != "active":
                continue
            ya, yb, na = (_dollars(mk.get(k)) for k in ("yes_ask_dollars", "yes_bid_dollars", "no_ask_dollars"))
            yes_bid = yb or None  # 0 = no YES bid
            parsed = _classify(suffix, series, mk, ids) if ok else {"skip_reason": "ambiguous home/away"}
            out.append(Market(
                **base, **parsed, market_id=mk["ticker"],
                yes_ask=ya if ya is not None and ya < 1 else None,  # 1.00 = no seller
                yes_bid=yes_bid,
                no_ask=na if na is not None and na < 1 and yes_bid else None,  # venue's NO ask; 1.00 = no NO leg
                fee_multiplier=fees.get(series),
                rules="\n\n".join(r for r in (mk.get("rules_primary"), mk.get("rules_secondary")) if r),
            ))
    return out


def _paged(t: Throttle, path: str, key: str, params: dict):
    """Yield one page of `key` items at a time, following `cursor` until it is empty."""
    cursor = None
    while True:
        page = t.get_json(path, {**params, **({"cursor": cursor} if cursor else {})})
        yield page[key]
        cursor = page.get("cursor")
        if not cursor:
            return


def discover(client: httpx.Client, now: datetime, sleep=time.sleep) -> tuple[list[Market], SourceStatus]:
    """Every open soccer game kicking off in (now, now + DISCOVERY_DAYS]. Never raises."""
    t = Throttle(client, KALSHI_MIN_INTERVAL, sleep=sleep)
    end = now + timedelta(days=DISCOVERY_DAYS)

    def fail(e):
        return [], SourceStatus(source="kalshi", ok=False, message=f"discovery list failed: {e!r}", fetched_at=now)

    try:
        series = t.get_json("/series", {"category": "Sports"})["series"]
        fees = {s["ticker"]: float(s.get("fee_multiplier", 1)) for s in series if "Soccer" in (s.get("tags") or [])}
        # milestones from a day back, so games already under way are recognised (excluded, not "dropped")
        milestones: dict[str, dict | None] = {}
        params = {"limit": 500, "type": MILESTONE_TYPE,
                  "minimum_start_date": (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")}
        for page in _paged(t, "/milestones", "milestones", params):
            for m in page:
                if key := _milestone_key(m):
                    # the same event code twice = ambiguous: no match
                    milestones[key[1]] = None if key[1] in milestones else m
            if not page or _ts(page[-1]["start_date"]) > end + timedelta(days=1):
                break
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        return fail(e)

    events, message, n = [], None, 0
    try:
        for n, page in enumerate(_paged(t, "/events", "events",
                                        {"status": "open", "limit": 200, "with_nested_markets": "true"}), 1):
            events += [e for e in page if e.get("series_ticker") in fees]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        if n == 0:
            return fail(e)
        message = f"partial: events page {n + 1} failed"

    games, dropped = defaultdict(list), Counter()
    leagues = {_milestone_key(m)[0] for m in milestones.values() if m}
    for ev in events:
        sp = split_series(ev["series_ticker"], leagues)
        code = ev["event_ticker"].partition("-")[2]
        m = milestones.get(code)
        if m is None or (sp and sp[0] != _milestone_key(m)[0]):
            dropped[sp[0] if sp else ev["series_ticker"]] += 1
            continue
        if now < _ts(m["start_date"]) <= end:
            games[code].append(ev)

    markets, failed = [], 0
    for code, evs in games.items():
        try:
            markets += parse_game(evs, milestones[code], fees)
        except (ValueError, KeyError, TypeError, IndexError):
            failed += 1
    if failed:
        message = "; ".join(filter(None, [message, f"partial: {failed} games failed"]))
    return markets, SourceStatus(source="kalshi", ok=True, message=message, fetched_at=now, dropped=dict(dropped))
