"""S7 (FotMob): fixtures + match details for one finished match per league, field presence.

Uses the public pages' server-rendered __NEXT_DATA__ (no header/token). The JSON API
(/api/data/*) answers 401 without a signed `x-mas` header; see docs/DATA_SOURCES.md.
Prints field paths and counts only. Raw page data -> tests/fixtures/real/fotmob/ (gitignored).
"""
import json, re

from _http import REAL, get, log

FM = "https://www.fotmob.com"
LEAGUES = {47: "Premier League (ENG)", 87: "LaLiga (ESP)", 144: "Primera Division (BOL)", 250: "Premier League (FRO)"}


def page(path: str) -> dict | None:
    r = get(FM + path); log(r)
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', r.text, re.S)
    return json.loads(m.group(1))["props"]["pageProps"] if r.status_code == 200 and m else None


def dump(name: str, obj) -> None:
    p = REAL / "fotmob" / f"{name}.json"; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj))


def check(pp: dict) -> dict:
    c, h = pp["content"], pp["header"]
    ev = ((c.get("matchFacts") or {}).get("events") or {}).get("events") or []
    goals = [e for e in ev if e["type"] == "Goal"]
    halves = {e.get("halfStrShort"): (e.get("homeScore"), e.get("awayScore")) for e in ev if e["type"] == "Half"}
    stats = ((c.get("stats") or {}).get("Periods") or {}).get("All", {}).get("stats", [])
    corners = [s["stats"] for g in stats for s in g["stats"] if s.get("key") == "corners"]
    lu = c.get("lineup") or {}
    home = lu.get("homeTeam") or {}
    subs_in = [p for t in ("homeTeam", "awayTeam") for p in (lu.get(t) or {}).get("subs", [])
               if any(e.get("type") == "subIn" for e in (p.get("performance") or {}).get("substitutionEvents", []))]
    pkeys = {s.get("key") for v in (c.get("playerStats") or {}).values() for g in v.get("stats", [])
             for s in g["stats"].values()}
    return {
        "coverageLevel": pp["general"].get("coverageLevel"),
        "FT score header.teams[].score": [t.get("score") for t in h["teams"]],
        "HT score matchFacts.events.events[type=Half,halfStrShort=HT]": "HT" in halves,
        "goal events (n) with time+player.id": f"{len(goals)} / {sum(1 for g in goals if g.get('time') is not None and (g.get('player') or {}).get('id'))}",
        "own goals field goal.ownGoal (n true)": sum(1 for g in goals if g.get("ownGoal")),
        "corners stats.Periods.All[key=corners]": bool(corners),
        "corners by half (FirstHalf period present)": "FirstHalf" in ((c.get("stats") or {}).get("Periods") or {}),
        "starters lineup.homeTeam.starters (n)": len(home.get("starters") or []),
        "sub minutes subs[].performance.substitutionEvents (n subIn)": len(subs_in),
        "sub events matchFacts Substitution (n)": sum(1 for e in ev if e["type"] == "Substitution"),
        "playerStats players (n)": len(c.get("playerStats") or {}),
        "player stat keys present": sorted(k for k in pkeys if k in
                                           ("goals", "assists", "total_shots", "ShotsOnTarget", "shots_on_target",
                                            "saves", "minutes_played")),
    }


report = {}
for lid, name in LEAGUES.items():
    lp = page(f"/leagues/{lid}/overview/x")
    if not lp:
        report[name] = "league page failed"; continue
    ms = lp["fixtures"]["allMatches"]
    done = [m for m in ms if m["status"].get("finished") and not m["status"].get("cancelled")]
    print(f"{name}: fixtures.allMatches={len(ms)} finished={len(done)}")
    if not done:
        report[name] = "no finished match"; continue
    m = done[-1]
    tp = page(f"/teams/{m['home']['id']}/overview/x")  # team fixtures, all competitions
    team = (tp or {}).get("fallback", {}).get(f"team-{m['home']['id']}", {})  # team data sits under fallback
    tf = team.get("fixtures", {}).get("allFixtures", {}).get("fixtures", [])
    mp = page(m["pageUrl"].split("#")[0])
    if not mp:
        report[name] = "match page failed"; continue
    dump(f"match_{m['id']}", mp)
    r = check(mp)
    r["match"] = f"{m['home']['name']} v {m['away']['name']} {m['status']['utcTime'][:10]} id={m['id']}"
    r["team fixtures (n, finished, competitions)"] = (len(tf), sum(1 for f in tf if f['status'].get('finished')),
                                                     len({f['tournament']['leagueId'] for f in tf}))
    report[name] = r

for name, r in report.items():
    print(f"\n== {name}")
    for k, v in (r.items() if isinstance(r, dict) else [("error", r)]):
        print(f"  {k}: {v}")
