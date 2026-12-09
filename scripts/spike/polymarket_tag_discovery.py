"""Can GET /v2/tags/soccer/events replace the 161-call per-league scan? Compares the set of upcoming
games and the event fields against the per-league scan saved by polymarket_soccer.py."""
import json
from datetime import datetime, timezone

from _http import REAL, get, log, save

GW = "https://gateway.polymarket.us"
now = datetime.now(timezone.utc).isoformat()

# per-league scan result (league_{code}.json files written by polymarket_soccer.py)
scan = {}
for f in (REAL / "polymarket").glob("league_*.json"):
    for e in json.loads(f.read_text())["events"]:
        if not e["closed"] and e["startDate"] > now:
            scan[e["slug"]] = e

tag, offset, pages = {}, 0, 0
while pages < 40:
    r = get(f"{GW}/v2/tags/soccer/events?limit=100&offset={offset}")
    pages += 1
    if r.status_code != 200:
        log(r); break
    evs = r.json().get("events", [])
    if pages == 1:
        log(r); save("polymarket", "tag_soccer_p1", r)
    for e in evs:
        tag[e["slug"]] = e
    if len(evs) < 100:
        break
    offset += 100
up = {s: e for s, e in tag.items() if not e["closed"] and e["startDate"] > now}
print(f"tag endpoint: pages={pages} events={len(tag)} upcoming={len(up)} "
      f"stale(start<now, not closed)={sum(1 for e in tag.values() if not e['closed'] and e['startDate'] <= now)}")
print(f"per-league scan upcoming={len(scan)}; in scan not in tag={len(set(scan) - set(up))}; "
      f"in tag not in scan={len(set(up) - set(scan))}")
miss = sorted(set(scan) - set(up))[:10]
print("examples missing from tag:", miss)
if up and scan:
    a, b = next(iter(up.values())), next(iter(scan.values()))
    print("fields only in scan:", sorted(set(b) - set(a)), "only in tag:", sorted(set(a) - set(b)))
    s = next(iter(set(up) & set(scan)), None)
    if s:
        print("markets per event (tag vs scan) for", s, len(up[s].get("markets") or []), len(scan[s].get("markets") or []))
