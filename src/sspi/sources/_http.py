"""Polite GETs shared by the source clients: spacing, Retry-After, bounded retries."""

import time

import httpx

ATTEMPTS = 3


class Blocked(Exception):
    """The source refused us: stop calling it for the rest of the run, never retry past it."""


class Throttle:
    def __init__(self, client: httpx.Client, min_interval: float, sleep=time.sleep, clock=time.monotonic,
                 blocking: bool = False):
        """`blocking`: a 403, or a 429 without Retry-After, raises Blocked at once instead of being retried."""
        self.client, self.min_interval, self.sleep, self.clock = client, min_interval, sleep, clock
        self.blocking = blocking
        self._last: float | None = None

    def get(self, url: str, params: dict | None = None) -> httpx.Response:
        """GET. Retries 429 (after Retry-After), 5xx and transport errors; raises after ATTEMPTS."""
        for attempt in range(1, ATTEMPTS + 1):
            if self._last is not None and (wait := self._last + self.min_interval - self.clock()) > 0:
                self.sleep(wait)
            try:
                r = self.client.get(url, params=params)
            except httpx.TransportError:
                self._last = self.clock()
                if attempt == ATTEMPTS:
                    raise
                continue
            self._last = self.clock()
            if self.blocking and r.status_code == 403:
                raise Blocked("HTTP 403")
            if self.blocking and r.status_code == 429 and "Retry-After" not in r.headers:
                raise Blocked("HTTP 429 without Retry-After")
            if r.status_code == 429 and attempt < ATTEMPTS:
                self.sleep(float(r.headers.get("Retry-After", 10)))
                continue
            if r.status_code >= 500 and attempt < ATTEMPTS:
                continue
            r.raise_for_status()
            return r

    def get_json(self, url: str, params: dict | None = None):
        return self.get(url, params).json()
