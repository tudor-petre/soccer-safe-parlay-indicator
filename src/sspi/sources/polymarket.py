"""Polymarket US discovery + event markets -> Market (SPEC 4.1, DATA_SOURCES S5/S8)."""

import time
import unicodedata
from datetime import datetime, timedelta

import httpx

from sspi.config import DISCOVERY_DAYS, GATEWAY_MIN_INTERVAL
from sspi.models import Family, Market, SourceStatus, labels
from sspi.sources._http import Throttle

BASE = "https://gateway.polymarket.us"
PAGE = 100

F = Family
TYPES = {
    "soccer_team_full_time_winner": (F.WINNER, "full"),
    "soccer_team_first_half_winner": (F.WINNER, "1h"),
    "soccer_team_second_half_winner": (F.WINNER, "2h"),
    "soccer_team_full_game_spread": (F.SPREAD, "full"),
    "soccer_team_first_half_spread": (F.SPREAD, "1h"),
    "soccer_team_second_half_spread": (F.SPREAD, "2h"),
    "soccer_team_full_game_total": (F.TOTAL, "full"),
    "soccer_team_first_half_total": (F.TOTAL, "1h"),
    "soccer_team_second_half_total": (F.TOTAL, "2h"),
    "soccer_team_total_goals": (F.TEAM_TOTAL, "full"),
    "soccer_team_total_goals_first_half": (F.TEAM_TOTAL, "1h"),
    "soccer_game_btts": (F.BTTS, "full"),
    "soccer_game_first_half_btts": (F.BTTS, "1h"),
    "soccer_game_second_half_btts": (F.BTTS, "2h"),
    "soccer_game_total_corners": (F.CORNERS, "full"),
    "soccer_game_first_team_to_score": (F.FIRST_TO_SCORE, "full"),
    "soccer_game_first_half_first_team_to_score": (F.FIRST_TO_SCORE, "1h"),
    "soccer_game_second_half_first_team_to_score": (F.FIRST_TO_SCORE, "2h"),
    "soccer_player_goals": (F.PLAYER_GOALS, "full"),
}
NOT_THRESHOLD = {
    "soccer_game_exact_score": "exact score",
    "soccer_game_first_half_exact_score": "exact score",
    "soccer_game_to_advance": "to advance",
}
LINED = {F.SPREAD, F.TOTAL, F.TEAM_TOTAL, F.CORNERS, F.PLAYER_GOALS}
TEAM_REQUIRED = {F.WINNER, F.SPREAD, F.TEAM_TOTAL, F.FIRST_TO_SCORE}


# letters NFKD does not decompose (seen live: Bodø, Białystok, Nordsjælland, Kasımpaşa)
_LETTERS = str.maketrans({"ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "æ": "ae", "Æ": "AE", "ı": "i", "đ": "d",
                          "Đ": "D", "ß": "ss", "œ": "oe", "Œ": "OE", "þ": "th", "ð": "d"})


def _fold(s: str) -> str:
    """Accents and case only (no fuzzy matching)."""
    s = unicodedata.normalize("NFKD", s.translate(_LETTERS))
    return "".join(c for c in s if not unicodedata.combining(c)).casefold().strip()


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _price(q: dict | None) -> float | None:
    return float(q["value"]) if q and q.get("value") is not None else None


def _classify(m: dict, long: dict, names: dict[str, str]) -> dict:
    t = m.get("sportsMarketType")
    if t in NOT_THRESHOLD:
        return {"skip_reason": f"not a threshold market: {NOT_THRESHOLD[t]}"}
    if t not in TYPES:
        return {"skip_reason": f"unknown market type: {t}"}
    family, period = TYPES[t]
    player = None
    line = m.get("line") if family in LINED else None
    if family is F.PLAYER_GOALS:
        meta = m.get("metadata") or {}
        player, team_id = meta.get("playerName"), meta.get("teamId")
        if not player:
            return {"skip_reason": "missing player name"}
        if line is not None:
            line -= 0.5  # "N+" -> over N-0.5
    else:
        team_id = (long.get("team") or {}).get("id")
    team_id = None if team_id is None else str(team_id)
    if team_id is None and family is F.WINNER:
        family = F.DRAW
    if team_id is None and family is F.FIRST_TO_SCORE:
        family = F.NO_GOAL
    if family in TEAM_REQUIRED and team_id not in names:
        return {"skip_reason": "ambiguous team", "team_id": team_id}
    if family in LINED and line is None:
        return {"skip_reason": "missing line"}
    if family is F.SPREAD and float(long.get("description", "nan")) != line:
        return {"skip_reason": f"spread line {line} disagrees with side {long.get('description')}"}
    team = names.get(team_id)
    other = next((n for i, n in names.items() if i != team_id), None)
    yes, no = labels(family, period, team, other, line, player)
    return dict(family=family, period=period, team=team, team_id=team_id, line=line, player=player,
                yes_label=yes, no_label=no)


def parse_event(ev: dict) -> list[Market]:
    """One event (as /v1/events/slug or the tag list returns it) -> its open markets."""
    teams = ev.get("teams") or []
    names = {str(t["id"]): t["name"] for t in teams}
    title = ev.get("title", "").split(" vs. ")
    ok = len(teams) == 2 and len(names) == 2 and [_fold(x) for x in title] == [_fold(t["name"]) for t in teams]
    home, away = (teams + [{}, {}])[:2]
    base = dict(
        venue="polymarket", game_id=ev["slug"], kickoff=_ts(ev["startDate"]),
        league=(ev.get("primaryTag") or {}).get("slug", ""),
        home=home.get("name", ""), away=away.get("name", ""),
        home_id=str(home["id"]) if "id" in home else None, away_id=str(away["id"]) if "id" in away else None,
    )
    out = []
    for m in ev.get("markets", []):
        if m.get("closed") or not m.get("active", True):
            continue
        sides = {s.get("long"): s for s in m.get("marketSides", [])}
        parsed = _classify(m, sides.get(True, {}), names) if ok else {"skip_reason": "ambiguous home/away"}
        out.append(Market(
            **base, **parsed, market_id=m["slug"],
            yes_ask=_price(m.get("bestAskQuote")), yes_bid=_price(m.get("bestBidQuote")),
            no_ask=_price(sides.get(False, {}).get("quote")),  # venue's NO ask; absent = no NO leg
            fee_theta=m.get("feeCoefficient"), rules=m.get("description", ""),
        ))
    return out


def discover(client: httpx.Client, now: datetime, sleep=time.sleep) -> tuple[list[Market], SourceStatus]:
    """Every open soccer game kicking off in (now, now + DISCOVERY_DAYS]. Never raises."""
    t = Throttle(client, GATEWAY_MIN_INTERVAL, sleep=sleep)
    end = now + timedelta(days=DISCOVERY_DAYS)
    try:
        events, offset = {}, 0
        while True:
            page = t.get_json("/v2/tags/soccer/events", {"limit": PAGE, "offset": offset})["events"]
            events.update((e["slug"], e) for e in page)
            if len(page) < PAGE:
                break
            offset += PAGE
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        return [], SourceStatus(source="polymarket", ok=False, message=f"discovery list failed: {e!r}", fetched_at=now)

    markets, failed = [], 0
    for ev in events.values():
        try:
            if ev.get("closed") or not now < _ts(ev["startDate"]) <= end:
                continue
            # the list carries only some markets; fetch the full set only when the venue has more
            if (ev.get("marketCounts") or {}).get("numMarkets", 0) > len(ev.get("markets", [])):
                ev = t.get_json(f"/v1/events/slug/{ev['slug']}")["event"]
            markets += parse_event(ev)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            failed += 1
    msg = f"partial: {failed} games failed" if failed else None
    return markets, SourceStatus(source="polymarket", ok=True, message=msg, fetched_at=now)
