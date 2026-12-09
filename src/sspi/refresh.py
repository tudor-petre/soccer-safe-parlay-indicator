"""CLI: run the pipeline, write site/data, print the run report (SPEC 8.2, 8.4).

    uv run python -m sspi.refresh [--budget N] [--leagues epl,ucl] [--publish]
"""

import argparse
from pathlib import Path

from sspi import board
from sspi.config import FOTMOB_RUN_BUDGET


def print_report(r: dict) -> None:
    g, f = r["games"], r["fotmob"]
    print(f"games: polymarket {g['polymarket']}, kalshi {g['kalshi']}, matched to FotMob {g['matched']}")
    for reason, n in g["skipped"].items():
        print(f"  game skipped: {reason}: {n}")
    print("legs by class: " + (", ".join(f"{k} {v}" for k, v in r["legs"].items()) or "none"))
    print("skipped by reason (markets/legs):")
    for reason, n in r["skipped"].items():
        print(f"  {n:6}  {reason}")
    print(f"fotmob: fetched {f['fetched']}, cached {f['cached']}, budget left {f['budget_left']}, errors {f['errors']}, "
          f"blocked {f['blocked']}; teams {f['teams']}, incomplete {f['incomplete_major']} major + "
          f"{f['incomplete_other']} other")
    for s in r["sources"]:
        print(f"source {s['source']}: {'ok' if s['ok'] else 'FAILED'}{' - ' + s['message'] if s['message'] else ''}"
              f"{' dropped ' + str(sum(s['dropped'].values())) if s['dropped'] else ''}")
    print(f"run time: {r['seconds']} s")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="sspi.refresh")
    ap.add_argument("--budget", type=int, default=FOTMOB_RUN_BUDGET, help="FotMob pages this run")
    ap.add_argument("--leagues", help="dev: only these venue league codes, e.g. epl,ucl")
    ap.add_argument("--publish", action="store_true", help="build and push gh-pages (step 7)")
    ap.add_argument("--out", type=Path, default=Path("site/data"))
    a = ap.parse_args(argv)
    only = {x.strip().lower() for x in a.leagues.split(",")} if a.leagues else None
    out, report = board.run(a.budget, only)
    board.write(out, a.out)
    print_report(report)
    if a.publish:
        print("publish: not built yet (step 7)")


if __name__ == "__main__":
    main()
