"""Throwaway spike helper: polite httpx GETs, raw saves to the gitignored fixtures dir only."""
import json, sys, time
from pathlib import Path
from urllib.parse import urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sspi.config import GATEWAY_MIN_INTERVAL, STATS_MIN_INTERVAL  # noqa: E402

REAL = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "real"
UA = {"User-Agent": "Mozilla/5.0 (spike; research script)"}
INTERVAL = {"gateway.polymarket.us": GATEWAY_MIN_INTERVAL}
_last: dict[str, float] = {}
client = httpx.Client(headers=UA, timeout=30, follow_redirects=True)


def get(url: str, headers: dict | None = None, method: str = "GET", tries: int = 4) -> httpx.Response:
    host = urlparse(url).hostname or ""
    gap = INTERVAL.get(host, STATS_MIN_INTERVAL)
    for _ in range(tries):
        wait = _last.get(host, 0) + gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        r = client.request(method, url, headers=headers)
        _last[host] = time.monotonic()
        if r.status_code != 429:
            return r
        time.sleep(float(r.headers.get("Retry-After", 10)))
    return r


def save(source: str, name: str, r: httpx.Response) -> Path:
    p = REAL / source / f"{name}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(r.content)
    return p


def log(r: httpx.Response, note: str = "") -> None:
    """Status, size, top-level keys only: never bodies."""
    try:
        j = r.json()
        keys = list(j)[:20] if isinstance(j, dict) else f"list[{len(j)}]"
    except Exception:
        keys = r.headers.get("content-type")
    print(f"{r.request.method} {r.url} -> {r.status_code} {len(r.content)}B {keys} {note}")
