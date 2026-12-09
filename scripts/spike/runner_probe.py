"""S1/S2 from a GitHub Actions runner. Logs status, size and top-level keys only: never bodies
(this repo is public). Saves nothing."""
import json, re

from _http import get

FM = "https://www.fotmob.com"
SS = "https://api.sofascore.com/api/v1"


def keys(r) -> str:
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', r.text, re.S)
    if m:
        pp = json.loads(m.group(1))["props"]["pageProps"]
        return f"__NEXT_DATA__ pageProps keys={sorted(pp)[:12]}"
    try:
        j = r.json()
        return f"json keys={sorted(j)[:12] if isinstance(j, dict) else type(j).__name__}"
    except Exception:
        return f"content-type={r.headers.get('content-type')}"


def probe(label: str, url: str):
    r = get(url)
    hdr = {k: v for k, v in r.headers.items() if k.lower() in ("server", "cf-mitigated", "cf-cache-status")}
    print(f"{label}: {r.status_code} {len(r.content)}B {keys(r)} {hdr}")
    return r


print("== S1 FotMob (public pages, server-rendered data)")
probe("league page 47", f"{FM}/leagues/47/overview/premier-league")
probe("team page 8586 (fixtures)", f"{FM}/teams/8586/overview/tottenham-hotspur")
probe("match page 5795554 (details)", f"{FM}/matches/tottenham-hotspur-vs-arsenal/2sx06r")
probe("api teams unsigned (expect 401)", f"{FM}/api/data/teams?id=8586")
probe("api matchDetails unsigned (expect 401)", f"{FM}/api/data/matchDetails?matchId=5795554")

print("== S2 SofaScore")
r = probe("team 17 last events", f"{SS}/team/17/events/last/0")
if r.status_code == 200:
    done = [e for e in r.json().get("events", []) if e.get("status", {}).get("type") == "finished"]
    if done:
        eid = done[-1]["id"]
        for p in ("", "/lineups", "/statistics", "/incidents"):
            probe(f"event{p or ' detail'}", f"{SS}/event/{eid}{p}")
