"""Forward-test ledger (SPEC 8.5): record every published leg before kickoff, grade it after the match.

One row per canonical key. `first_seen` is the first snapshot, `last_pre_kickoff` the newest one taken before
kickoff; nothing is written for a snapshot at or after kickoff, so both freeze at kickoff. Grading reruns each
refresh until kickoff + GRADE_WINDOW_HOURS, then the row is `final` and never touched again.
Stored as legs/{New York kickoff date}.jsonl shards plus summary.json (stats.py), on the orphan `ledger` branch.
"""

import json
import os
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sspi.config import GRADE_WINDOW_HOURS, MATCH_DONE_HOURS, MODEL_VERSION
from sspi.ledger import stats
from sspi.markets import Missing, hit, player_value
from sspi.matching import PLAYER
from sspi.models import Family, Match

NY = ZoneInfo("America/New_York")
GRADE_FIELDS = ("family", "period", "team_id", "player_id", "line", "side", "incl_et", "label", "leagues")


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def snapshot(leg: dict) -> dict:
    """The leg as published. ask, bid and spread are the chosen contract's, so price rules can be re-applied later;
    with no chosen contract (empty books, 6.2) every price field is None and t is the first contract's fetch."""
    c = None if leg["best"] is None else leg["contracts"][leg["best"]]
    get = lambda k: c and c[k]
    return {"t": (c or leg["contracts"][0])["fetched_at"], "venue": get("venue"), "p_adj": leg["p_adj"],
            "p_raw": leg["p_raw"], "ask": get("ask"), "bid": get("bid"), "spread": get("spread"), "cost": get("cost"),
            "edge": c and leg["p_adj"] - c["cost"], "class": leg["class"], "flags": leg["flags"],
            "model_version": MODEL_VERSION}


def record(rows: list[dict], legs: list[dict]) -> tuple[int, int]:
    """Append unseen legs, move `last_pre_kickoff` of seen ones. Returns (new, updated)."""
    by_key = {r["key"]: r for r in rows}
    new = updated = 0
    for leg in legs:
        snap = snapshot(leg)
        t, r = _dt(snap["t"]), by_key.get(leg["key"])
        if t >= _dt(leg["kickoff"]) or (r and t >= _dt(r["kickoff"])):
            continue  # at or after kickoff: never recorded, never updated
        if r is None:
            r = {"key": leg["key"], "match_id": leg["game"], "kickoff": leg["kickoff"], "league": leg["league"],
                 **{f: leg[f] for f in GRADE_FIELDS}, "first_seen": snap, "last_pre_kickoff": snap,
                 "result": None, "ungraded_reason": None, "graded_at": None, "final": False}
            rows.append(r)
            by_key[r["key"]] = r
            new += 1
        elif t > _dt(r["last_pre_kickoff"]["t"]):
            r["last_pre_kickoff"] = snap
            updated += 1
    return new, updated


def result(r: dict, m: Match | None) -> tuple[str | None, str | None]:
    """(hit | miss | void, None) or (None, why ungraded), with the same hit functions as the board (markets.py)."""
    if m is None:
        return None, "no final record"
    f = Family(r["family"])
    try:
        if f in PLAYER:  # didn't start (Polymarket) / didn't appear (Kalshi): refund at fair price = void
            v = player_value(r["last_pre_kickoff"]["venue"], f, m, r["player_id"])
            return ("void" if v is None else "hit" if v > r["line"] else "miss"), None
        return ("hit" if hit(f, r["period"], m, r["team_id"], r["line"], r["side"], r["incl_et"]) else "miss"), None
    except Missing as e:
        return None, f"missing {e.args[0]}"


def grade(rows: list[dict], lookup: Callable[[str], Match | None], now: datetime) -> int:
    """Regrade every non-final row whose match should be over. Idempotent; a missing record or field never
    overwrites an earlier hit/miss/void. Returns the number of rows changed."""
    changed = 0
    for r in rows:
        ko = _dt(r["kickoff"])
        if r["final"] or now < ko + timedelta(hours=MATCH_DONE_HOURS):
            continue
        before = (r["result"], r["ungraded_reason"], r["final"])
        res, why = result(r, lookup(r["match_id"]))
        if res is not None or r["result"] is None:
            if res != r["result"]:
                r["graded_at"] = now.isoformat()
            r["result"], r["ungraded_reason"] = res, why
        r["final"] = now >= ko + timedelta(hours=GRADE_WINDOW_HOURS)
        changed += before != (r["result"], r["ungraded_reason"], r["final"])
    return changed


def load(d: Path) -> list[dict]:
    return [json.loads(line) for p in sorted((d / "legs").glob("*.jsonl")) for line in p.read_text().splitlines()
            if line]


def _write_if_changed(p: Path, text: str) -> bool:
    if p.exists() and p.read_text() == text:
        return False
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, p)
    return True


def save(d: Path, rows: list[dict]) -> int:
    """One shard per New York kickoff date, rows sorted by key; only changed shards are rewritten."""
    shards = defaultdict(list)
    for r in sorted(rows, key=lambda r: r["key"]):
        shards[_dt(r["kickoff"]).astimezone(NY).date().isoformat()].append(
            json.dumps(r, sort_keys=True, ensure_ascii=False))
    return sum(_write_if_changed(d / "legs" / f"{day}.jsonl", "\n".join(lines) + "\n")
               for day, lines in shards.items())


def update(d: Path, legs: list[dict], lookup: Callable[[str], Match | None], now: datetime) -> dict:
    """load -> record -> grade -> save -> summary.json. Returns the run-report part."""
    d = Path(d)
    rows = load(d)
    new, updated = record(rows, legs)
    graded = grade(rows, lookup, now)
    shards = save(d, rows)
    summary = stats.summarize(rows)
    _write_if_changed(d / "summary.json", json.dumps(summary, indent=1, sort_keys=True) + "\n")
    return {"rows": len(rows), "new": new, "updated": updated, "graded": graded, "shards_written": shards,
            "text": stats.text(summary)}
