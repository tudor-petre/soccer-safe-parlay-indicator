"""Ledger stats (SPEC 8.5) -> summary.json and a few run-report lines.

All numbers use each leg's `last_pre_kickoff` snapshot. Legs in one match are correlated, so the yield CI is a
cluster bootstrap over matches and z is given twice: naive (independent legs) and match-clustered.
"""

import math
import random
from collections import defaultdict
from datetime import datetime

from sspi.config import BOOTSTRAP_N, CALIB_BIN, LOW_P, MODEL_VERSION
from sspi.matching import PLAYER
from sspi.models import Family

PRE_RULE = {"1.0.0", "1.1.0"}  # versions recorded before the empty-book rule (6.2, model 1.2.0)
PRE_RULE_NOTE = "pre-empty-book rule (reference only)"
YIELD_NOTE = ("yield: one contract per leg bought at its all-in cost c (stake c, payout 1 on a hit), "
              "= wins / sum c - 1; voids and ungraded legs left out")
Z_NOTE = ("z_naive: (W - sum c) / sqrt(sum c(1-c)), naive (independent legs); "
          "z_cluster: same numerator / sqrt(sum over matches of (W_match - sum c_match)^2)")


def dedupe(rows: list[dict]) -> list[dict]:
    """One row per canonical key: the one with the newest pre-kickoff snapshot."""
    best = {}
    for r in rows:
        k = r["key"]
        if k not in best or datetime.fromisoformat(r["last_pre_kickoff"]["t"]) > \
                datetime.fromisoformat(best[k]["last_pre_kickoff"]["t"]):
            best[k] = r
    return list(best.values())


def league_type(r: dict) -> str:
    if Family(r["family"]) in PLAYER:
        return "player"
    a, b = r["leagues"]
    return "same" if a is not None and a == b else "cross"


def _pct(xs: list[float], q: float) -> float:
    return xs[round(q * (len(xs) - 1))]


def group(rows: list[dict], seed: int = 0, b: int = BOOTSTRAP_N) -> dict:
    graded = [r for r in rows if r["result"] in ("hit", "miss")]
    clusters = defaultdict(lambda: [0, 0.0, 0.0])  # match -> [wins, sum c, sum c(1-c)]
    for r in graded:
        c = r["last_pre_kickoff"]["cost"]
        g = clusters[r["match_id"]]
        g[0] += r["result"] == "hit"
        g[1] += c
        g[2] += c * (1 - c)
    w = sum(g[0] for g in clusters.values())
    sc = sum(g[1] for g in clusters.values())
    var_naive = sum(g[2] for g in clusters.values())
    var_cluster = sum((g[0] - g[1]) ** 2 for g in clusters.values())
    out = {"n": len(graded), "n_matches": len(clusters), "wins": w, "sum_c": sc,
           "voids": sum(r["result"] == "void" for r in rows), "ungraded": sum(r["result"] is None for r in rows),
           "z_naive": (w - sc) / math.sqrt(var_naive) if var_naive > 0 else None,
           "z_cluster": (w - sc) / math.sqrt(var_cluster) if var_cluster > 0 else None,
           "yield": w / sc - 1 if sc > 0 else None, "yield_ci95": None}
    if clusters:
        cl, rng = list(clusters.values()), random.Random(seed)
        ys = []
        for _ in range(b):
            pick = rng.choices(cl, k=len(cl))
            ys.append(sum(g[0] for g in pick) / sum(g[1] for g in pick) - 1)
        ys.sort()
        out["yield_ci95"] = [_pct(ys, 0.025), _pct(ys, 0.975)]
    bins = defaultdict(list)
    for r in graded:
        p = r["last_pre_kickoff"]["p_adj"]
        bins[math.floor(p / CALIB_BIN + 1e-9)].append((p, r["result"] == "hit"))
    out["calibration"] = [{"bin": [round(i * CALIB_BIN, 2), round((i + 1) * CALIB_BIN, 2)], "n": len(v),
                           "predicted": sum(p for p, _ in v) / len(v), "actual": sum(h for _, h in v) / len(v)}
                          for i, v in sorted(bins.items())]
    moves = [r["last_pre_kickoff"]["cost"] - r["first_seen"]["cost"] for r in rows]
    out["price_move"] = sum(moves) / len(moves) if moves else None  # mean cost change first seen -> kickoff
    return out


def summarize(rows: list[dict]) -> dict:
    rows = dedupe(rows)
    by_version = defaultdict(list)
    for r in rows:
        by_version[r["last_pre_kickoff"]["model_version"]].append(r)
    versions = {}
    for v, every in sorted(by_version.items()):
        # thin legs (too few games, or no usable price: 6.2/6.3) have no trustworthy price or sample: never counted
        rs = [r for r in every if r["last_pre_kickoff"]["class"] != "thin"]
        cells, classes = defaultdict(list), defaultdict(list)
        for r in rs:
            cls = r["last_pre_kickoff"]["class"]
            cells[(cls, league_type(r), r["family"])].append(r)
            classes[cls].append(r)
        versions[v] = {
            **({"note": PRE_RULE_NOTE} if v in PRE_RULE else {}),
            "thin_excluded": len(every) - len(rs),
            "all_legs": group(rs),  # baseline: buy every non-thin leg at its price
            "p_adj_below_0.2": group([r for r in rs if r["last_pre_kickoff"]["p_adj"] < LOW_P]),
            "player_legs": group([r for r in rs if league_type(r) == "player"]),
            "by_class": {c: group(x) for c, x in sorted(classes.items())},
            "groups": [{"class": c, "league_type": lt, "family": f, **group(x)}
                       for (c, lt, f), x in sorted(cells.items())],
        }
    return {"yield_note": YIELD_NOTE, "z_note": Z_NOTE, "rows": len(rows), "versions": versions}


def _line(name: str, g: dict) -> str:
    if not g["n"]:
        return f"  {name}: no graded legs ({g['ungraded']} ungraded, {g['voids']} void)"
    ci = g["yield_ci95"]
    z = lambda x: "n/a" if x is None else f"{x:+.2f}"  # noqa: E731
    return (f"  {name}: n {g['n']} ({g['n_matches']} matches), wins {g['wins']}, sum c {g['sum_c']:.2f}, "
            f"yield {g['yield']:+.1%} [{ci[0]:+.1%}, {ci[1]:+.1%}], z {z(g['z_cluster'])} clustered / "
            f"{z(g['z_naive'])} naive; {g['voids']} void, {g['ungraded']} ungraded")


def text(summary: dict) -> list[str]:
    v = summary["versions"].get(MODEL_VERSION)
    out = [f"ledger model {MODEL_VERSION}: {summary['rows']} legs in all versions; "
           "yield = one contract per leg (stake c, payout 1)"]
    if v:
        out.append(_line(f"all legs (baseline, {v['thin_excluded']} thin left out)", v["all_legs"]))
        out += [_line(c, g) for c, g in v["by_class"].items()]
        out.append(_line("player legs", v["player_legs"]))
        out.append(_line("p_adj < 0.2", v["p_adj_below_0.2"]))
    return out
