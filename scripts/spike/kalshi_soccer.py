"""S6 + S8 (Kalshi): list open soccer markets cheaply, player-prop rules, fee multipliers, NO ask.

Prints counts and field names only. Raw responses -> tests/fixtures/real/kalshi/ (gitignored).
"""
import json
from collections import Counter

from _http import REAL, get, log, save

K = "https://api.elections.kalshi.com/trade-api/v2"
PROPS = ["KXUCLGOAL", "KXUCLFIRSTGOAL", "KXUCLAST", "KXUCLSOA", "KXUCLSHOT", "KXUCLSOT", "KXUCLSAVE",
         "KXEPLGOAL", "KXEPLFIRSTGOAL", "KXEPLAST", "KXEPLSOA",
         "KXLALIGAGOAL", "KXBUNDESLIGAGOAL", "KXSERIEAGOAL", "KXLIGUE1GOAL"]

r = get(f"{K}/series?category=Sports"); log(r); save("kalshi", "series_sports", r)
series = [s for s in r.json()["series"] if "Soccer" in (s.get("tags") or [])]
soccer = {s["ticker"] for s in series}
print(f"soccer series (tag 'Soccer'): {len(series)}")
print("fee (fee_type, fee_multiplier):", dict(Counter((s["fee_type"], s["fee_multiplier"]) for s in series)))

# One pass over all open events (any category), keep soccer series. ~90 pages of 200.
evs, cur, pages = [], "", 0
while True:
    r = get(f"{K}/events?status=open&limit=200&with_nested_markets=true" + (f"&cursor={cur}" if cur else ""))
    pages += 1
    if r.status_code != 200:
        log(r); break
    j = r.json()
    evs += [e for e in j["events"] if e["series_ticker"] in soccer]
    cur = j.get("cursor")
    if not cur:
        break
(REAL / "kalshi" / "open_soccer_events.json").write_text(json.dumps({"events": evs}))
ms = [m for e in evs for m in e.get("markets") or []]
print(f"open events route: {pages} pages, soccer events={len(evs)}, markets={len(ms)}, "
      f"series with open events={len({e['series_ticker'] for e in evs})}")

c = Counter()
for m in ms:
    yb, na = float(m["yes_bid_dollars"] or 0), float(m["no_ask_dollars"] or 0)
    c["yes_bid=0 (no_ask=%s)" % m["no_ask_dollars"] if yb == 0 else
      ("no_ask==1-yes_bid" if abs(na - (1 - yb)) < 1e-9 else "no_ask!=1-yes_bid")] += 1
print("NO ask checks:", dict(c))

open_by_series = Counter(e["series_ticker"] for e in evs)
for p in PROPS:
    r = get(f"{K}/markets?series_ticker={p}&limit=5")
    got = r.json().get("markets", []) if r.status_code == 200 else []
    print(f"{p}: open events={open_by_series.get(p, 0)} latest markets={len(got)} "
          f"statuses={[m['status'] for m in got[:2]]}")
    if got:
        save("kalshi", f"markets_{p}", r)
        sec = got[0]["rules_secondary"]
        for kw in ("never enters", "substitute", "extra time", "own goal"):
            print(f"   rules mention {kw!r}: {kw in (got[0]['rules_primary'] + sec).lower()}")
