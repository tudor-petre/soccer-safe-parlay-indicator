"""S3/S4: CORS headers from the Polymarket US gateway and the Kalshi public API (headers only)."""
from _http import get

ORIGINS = ["https://example.com", "https://example.github.io", "http://localhost:3000", "http://localhost:8080"]
URLS = {
    "polymarket": "https://gateway.polymarket.us/v1/events/slug/ucl-ars-rma-2026-12-09",
    "kalshi": "https://api.elections.kalshi.com/trade-api/v2/markets?limit=1&status=open",
}
for venue, url in URLS.items():
    for O in ORIGINS:
        for method, h in [("GET", {"Origin": O}),
                          ("OPTIONS", {"Origin": O, "Access-Control-Request-Method": "GET",
                                       "Access-Control-Request-Headers": "content-type"})]:
            r = get(url, headers=h, method=method)
            acl = {k: v for k, v in r.headers.items() if k.lower().startswith(("access-control", "vary"))}
            print(f"{venue} {O} {method} -> {r.status_code} {acl}")
