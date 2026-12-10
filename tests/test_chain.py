"""scripts/ops/chain.py: the self-chain's guards, sleep and dispatch retries, on synthetic run lists (no gh calls)."""

import json
import runpy
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

C = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/ops/chain.py"))
NOW = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)
ME = 100


def run(i, event="workflow_dispatch", status="completed", ago=timedelta(minutes=20)):
    return {"databaseId": i, "event": event, "status": status, "createdAt": (NOW - ago).isoformat().replace("+00:00", "Z")}


def mine():
    return run(ME, status="in_progress", ago=timedelta(minutes=15))


def test_all_guards_pass_dispatches():
    assert C["decide"](True, [mine(), run(1), run(2, "push")], NOW, ME) == (True, "dispatched next run")


def test_off_switch():
    ok, why = C["decide"](False, [mine()], NOW, ME)
    assert not ok and "CHAIN_ENABLED" in why


def test_one_schedule_run_does_not_stop_two_do():
    one = [mine(), run(1, "schedule", ago=timedelta(minutes=30))]
    assert C["decide"](True, one, NOW, ME)[0]
    two = one + [run(2, "schedule", ago=timedelta(minutes=50))]
    ok, why = C["decide"](True, two, NOW, ME)
    assert not ok and "2 schedule runs" in why
    old = one + [run(2, "schedule", ago=timedelta(minutes=90))]  # outside the 60-min window
    assert C["decide"](True, old, NOW, ME)[0]


def test_daily_cap_counts_today_utc_only():
    today = [run(i, ago=timedelta(minutes=i)) for i in range(1, 80)]  # 79 today, within 15:00 UTC
    yesterday = [run(200 + i, ago=timedelta(hours=16, minutes=i)) for i in range(10)]
    assert C["decide"](True, [mine(), *today[:-1], *yesterday], NOW, ME)[0]  # 78 + me = 79
    ok, why = C["decide"](True, [mine(), *today], NOW, ME)  # 79 + me = 80
    assert not ok and "daily cap" in why


def test_queued_run_stops_but_own_status_is_ignored():
    ok, why = C["decide"](True, [mine(), run(7, "push", status="pending", ago=timedelta(minutes=1))], NOW, ME)
    assert not ok and "run 7 already queued" in why
    assert C["decide"](True, [run(ME, status="queued")], NOW, ME)[0]


def test_sleep_for():
    t0 = 1_000_000.0
    assert C["sleep_for"](t0, t0 + 5 * 60) == 15 * 60
    assert C["sleep_for"](t0, t0 + 25 * 60) == 0
    assert C["sleep_for"](None, t0) == 0


class FakeGh:
    """Fails the first `fails` dispatches; answers `run list` with `runs`."""
    def __init__(self, fails, runs=None):
        self.fails, self.runs, self.dispatches = fails, runs or [], 0

    def __call__(self, *args):
        if args[:2] == ("run", "list"):
            return json.dumps(self.runs)
        self.dispatches += 1
        if self.dispatches <= self.fails:
            raise subprocess.CalledProcessError(1, "gh")
        return ""


def test_dispatch_retries_then_succeeds():
    gh, waits = FakeGh(fails=2), []
    assert C["dispatch"](gh, sleep=waits.append) is True
    assert gh.dispatches == 3 and waits == [10, 10]


def test_dispatch_always_failing(capsys):
    gh = FakeGh(fails=99, runs=[])
    env = {"CHAIN_ENABLED": "true", "STARTED": "0", "RUN_ID": str(ME)}
    assert C["main"](env, run=gh, sleep=lambda s: None, clock=lambda: NOW.timestamp()) == 1
    out = capsys.readouterr().out
    assert gh.dispatches == 3
    assert "chain: FAILED to dispatch" in out and "::warning::" in out


def test_main_sleeps_then_dispatches(capsys):
    gh, slept = FakeGh(fails=0, runs=[mine()]), []
    env = {"CHAIN_ENABLED": "true", "STARTED": str(NOW.timestamp() - 300), "RUN_ID": str(ME), "GITHUB_EVENT_NAME": "schedule"}
    assert C["main"](env, run=gh, sleep=slept.append, clock=lambda: NOW.timestamp()) == 0
    assert slept == [900] and gh.dispatches == 1
    out = capsys.readouterr().out
    assert "started by schedule" in out and "chain: dispatched next run" in out


def test_main_off_does_not_sleep_or_call_gh(capsys):
    gh, slept = FakeGh(fails=0), []
    assert C["main"]({"STARTED": "0"}, run=gh, sleep=slept.append, clock=lambda: 10.0) == 0
    assert slept == [] and gh.dispatches == 0
    assert "CHAIN_ENABLED is not true" in capsys.readouterr().out


def test_unreadable_run_list_stops(capsys):
    def bad(*args):
        return "not json"
    assert C["main"]({"CHAIN_ENABLED": "true", "RUN_ID": "1"}, run=bad, sleep=lambda s: None, clock=lambda: 10.0) == 0
    assert "could not read the run list" in capsys.readouterr().out
