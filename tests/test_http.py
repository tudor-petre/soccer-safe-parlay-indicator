import httpx
import pytest

from sspi.sources._http import Blocked, Throttle


class FakeTime:
    def __init__(self):
        self.t = 100.0
        self.sleeps = []

    def clock(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def throttle(handler, ft, interval=2.0):
    c = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://x.test")
    return Throttle(c, interval, sleep=ft.sleep, clock=ft.clock)


def test_calls_are_spaced_by_min_interval():
    ft = FakeTime()
    t = throttle(lambda r: httpx.Response(200, json={"ok": 1}), ft)
    assert t.get_json("/a") == {"ok": 1}
    ft.t += 0.5
    t.get_json("/b")
    assert ft.sleeps == [1.5]


def test_retry_after_honoured_then_success():
    ft, n = FakeTime(), {"i": 0}

    def h(r):
        n["i"] += 1
        return httpx.Response(429, headers={"Retry-After": "10"}) if n["i"] == 1 else httpx.Response(200, json=[])

    assert throttle(h, ft).get_json("/a") == []
    assert 10 in ft.sleeps


def test_bounded_retries_then_raise():
    ft, n = FakeTime(), {"i": 0}

    def h(r):
        n["i"] += 1
        return httpx.Response(503)

    with pytest.raises(httpx.HTTPError):
        throttle(h, ft).get_json("/a")
    assert n["i"] == 3


@pytest.mark.parametrize("resp", [httpx.Response(403), httpx.Response(429)])
def test_blocking_throttle_raises_blocked_without_retry(resp):
    ft, n = FakeTime(), {"i": 0}

    def h(r):
        n["i"] += 1
        return resp

    c = httpx.Client(transport=httpx.MockTransport(h), base_url="https://x.test")
    with pytest.raises(Blocked):
        Throttle(c, 1.0, sleep=ft.sleep, clock=ft.clock, blocking=True).get("/a")
    assert n["i"] == 1


def test_blocking_throttle_still_honours_retry_after():
    ft, n = FakeTime(), {"i": 0}

    def h(r):
        n["i"] += 1
        return httpx.Response(429, headers={"Retry-After": "5"}) if n["i"] == 1 else httpx.Response(200, text="ok")

    c = httpx.Client(transport=httpx.MockTransport(h), base_url="https://x.test")
    assert Throttle(c, 1.0, sleep=ft.sleep, clock=ft.clock, blocking=True).get("/a").text == "ok"


def test_client_error_is_not_retried():
    ft, n = FakeTime(), {"i": 0}

    def h(r):
        n["i"] += 1
        return httpx.Response(404)

    with pytest.raises(httpx.HTTPStatusError):
        throttle(h, ft).get_json("/a")
    assert n["i"] == 1
