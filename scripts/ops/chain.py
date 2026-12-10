"""Self-chaining fallback for refresh.yml's schedule (SPEC 8.2, docs/OPERATIONS.md "The self-chain").

Run by the `chain` job after every refresh run, success or not: sleep so runs start about 20 minutes apart, check the
guards, then dispatch the next run with `gh workflow run`. Standard library only (no `uv sync` in that job).
Every stop and the dispatch print one `chain:` line; the decision also goes to the job summary.

Env: CHAIN_ENABLED ('true' = on), STARTED (refresh job start, epoch seconds), RUN_ID, GH_TOKEN, GH_REPO.
"""

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta

PERIOD_S = 20 * 60          # runs start about this far apart
SCHEDULE_WINDOW = timedelta(minutes=60)
SCHEDULE_MIN = 2            # this many schedule runs in the window = the cron works; one sporadic firing doesn't count
DAILY_CAP = 80              # refresh runs created today (UTC), all triggers
WAITING = {"queued", "pending", "waiting", "requested"}
ATTEMPTS = 3
RETRY_S = 10


def sleep_for(started: float | None, now: float) -> int:
    """Seconds to wait so this run's start and the next one's are PERIOD_S apart; 0 if unknown or already past."""
    return 0 if started is None else max(0, int(PERIOD_S - (now - started)))


def decide(enabled: bool, runs: list[dict], now: datetime, run_id: int) -> tuple[bool, str]:
    """(dispatch?, reason). `runs` = `gh run list -w refresh.yml --json databaseId,event,status,createdAt`."""
    if not enabled:
        return False, "stopped - CHAIN_ENABLED is not true"
    at = lambda r: datetime.fromisoformat(r["createdAt"])
    sched = [r for r in runs if r["event"] == "schedule" and now - at(r) <= SCHEDULE_WINDOW]
    if len(sched) >= SCHEDULE_MIN:
        return False, f"stopped - {len(sched)} schedule runs in the last 60 min, the schedule takes over"
    today = [r for r in runs if at(r).astimezone(UTC).date() == now.astimezone(UTC).date()]
    if len(today) >= DAILY_CAP:
        return False, f"stopped - daily cap reached ({len(today)} runs today, cap {DAILY_CAP})"
    queued = [r for r in runs if r["status"] in WAITING and r["databaseId"] != run_id]
    if queued:
        return False, f"stopped - run {queued[0]['databaseId']} already queued"
    return True, "dispatched next run"


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def dispatch(run=gh, attempts: int = ATTEMPTS, wait: float = RETRY_S, sleep=time.sleep) -> bool:
    for i in range(1, attempts + 1):
        try:
            run("workflow", "run", "refresh.yml", "--ref", "main")
            return True
        except (subprocess.CalledProcessError, OSError) as e:
            print(f"chain: dispatch attempt {i} failed ({e.__class__.__name__})")
            if i < attempts:
                sleep(wait)
    return False


def report(line: str) -> None:
    print(f"chain: {line}")
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a") as f:
            f.write(f"chain: {line}\n")


def main(env=os.environ, run=gh, sleep=time.sleep, clock=time.time) -> int:
    print(f"chain: this run started by {env.get('GITHUB_EVENT_NAME', 'unknown')}")
    if env.get("CHAIN_ENABLED") != "true":  # checked before the sleep too, so an off chain holds no runner
        report("stopped - CHAIN_ENABLED is not true")
        return 0
    started = float(env["STARTED"]) if env.get("STARTED") else None
    if (s := sleep_for(started, clock())) > 0:
        print(f"chain: sleeping {s} s")
        sleep(s)
    try:
        runs = json.loads(run("run", "list", "-w", "refresh.yml", "-L", "200",
                              "--json", "databaseId,event,status,createdAt"))
        ok, why = decide(env.get("CHAIN_ENABLED") == "true", runs, datetime.fromtimestamp(clock(), UTC),
                         int(env.get("RUN_ID", "0")))
    except (subprocess.CalledProcessError, OSError, ValueError, KeyError, TypeError) as e:
        report(f"stopped - could not read the run list ({e.__class__.__name__})")
        return 0
    if not ok:
        report(why)
        return 0
    if dispatch(run, sleep=sleep):
        report(why)
        return 0
    report("FAILED to dispatch")
    print("::warning::chain: FAILED to dispatch the next refresh run; start one by hand (docs/OPERATIONS.md)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
