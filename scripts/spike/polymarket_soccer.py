"""S5 + S8 (Polymarket US): soccer league codes, upcoming games, player props, fees, quotes, NO side.

Prints counts and field names only. Raw responses -> tests/fixtures/real/polymarket/ (gitignored).
"""
import json
from collections import Counter
from datetime import datetime, timezone

from _http import get, log, save

GW = "https://gateway.polymarket.us"
now = datetime.now(timezone.utc).isoformat()

r = get(f"{GW}/v2/sports"); log(r); save("polymarket", "v2_sports", r)
soccer = next(s for s in r.json()["sports"] if s["slug"] == "soccer")
codes = sorted(lg["slug"] for lg in soccer["leagues"])
print(f"soccer sport id={soccer['id']} tagId={soccer['tagId']} leagues={len(codes)}")

games: dict[str, list] = {}
for code in codes:
    r = get(f"{GW}/v2/leagues/{code}/events?limit=50")
    if r.status_code != 200:
        log(r); continue
    evs = [e for e in r.json().get("events", []) if not e["closed"] and e["startDate"] > now]
    if evs:
        games[code] = sorted(evs, key=lambda e: e["startDate"])
        save("polymarket", f"league_{code}", r)
print(f"leagues with upcoming games: {len(games)}/{len(codes)}")

types, fees, summary = Counter(), Counter(), {}
no_checks = Counter()
for code, evs in games.items():
    slug = evs[0]["slug"]  # soonest game: most likely to have match-day player props
    r = get(f"{GW}/v1/events/slug/{slug}")
    if r.status_code != 200:
        log(r); continue
    save("polymarket", f"event_{slug}", r)
    ms = r.json()["event"]["markets"]
    t = Counter(m.get("sportsMarketType") for m in ms)
    types.update(t.keys())
    fees.update(m.get("feeCoefficient") for m in ms)
    for m in ms:
        bid = (m.get("bestBidQuote") or {}).get("value")
        no = next((s for s in m["marketSides"] if not s.get("long")), None)
        nq = ((no or {}).get("quote") or {}).get("value")
        if bid is None:
            no_checks["yes_bid_absent:no_quote_" + ("absent" if nq is None else "present")] += 1
        elif nq is not None:
            no_checks["no_quote==1-yes_bid" if abs(float(nq) - (1 - float(bid))) < 1e-9 else "no_quote!=1-yes_bid"] += 1
    summary[code] = {"upcoming": len(evs), "probe": slug, "start": evs[0]["startDate"], "markets": len(ms),
                     "player_goals": t.get("soccer_player_goals", 0)}

print("\ncode upcoming probe_event markets player_goals")
for c, s in summary.items():
    print(c, s["upcoming"], s["probe"], s["start"], s["markets"], s["player_goals"])
print("\nmarket types seen (leagues):", dict(sorted(types.items(), key=lambda kv: str(kv[0]))))
print("feeCoefficient values (markets):", dict(fees))
print("NO side quote checks (markets):", dict(no_checks))
(save.__globals__["REAL"] / "polymarket" / "_summary.json").write_text(json.dumps(summary, indent=1))
