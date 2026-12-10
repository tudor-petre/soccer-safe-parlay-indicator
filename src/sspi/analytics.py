"""SPEC 7.3: hit rate, streak, squares, shrinkage, opponent-adjusted p, fees, cost, cheaper, edge.

Ported from the NBA app (`safe-parlay-indicator/src/spi/analytics.py`). Differences:
- `shrink` is NBA `p_adjusted` with config defaults; `p_raw` here is the hit rate (NBA: 1.0 over the active streak).
- `blend` (opponent adjustment) is new: soccer team legs mix the team's and the opponent mirror's records.
- `streak` takes hit booleans (NBA: stat values and a threshold).
- The Kalshi fee feeds cost and edge (NBA: display only), since Kalshi is a full venue here.
- `cheaper` is n-way over equivalent contracts: it returns the keys tied within `tol` of the lowest cost
  (NBA: "polymarket" / "kalshi" / "same") and ignores missing prices (NBA: None if either was missing).
- No comfort score, margins or near misses (not in the soccer spec).
`polymarket_fee`, `kalshi_fee`, `cost`, `usable`, `cheaper`, `edge` and `combo` are mirrored by web/src/pricing.ts and checked
against tests/vectors/pricing.json (7.4).
"""

import math
from datetime import datetime

from sspi.config import (
    CHEAPER_TOL,
    KALSHI_FEE_RATE,
    LAST_N_SQUARES,
    NO_PRICE_ASK,
    NO_PRICE_SPREAD,
    OPP_WEIGHT,
    PRIOR_MEAN,
    PRIOR_WEIGHT,
)


def hit_rate(h: int, n: int) -> float | None:
    return h / n if n else None


def streak(hits: list[bool]) -> int:
    """Consecutive most recent hits (newest first)."""
    s = 0
    for x in hits:
        if not x:
            break
        s += 1
    return s


def squares(hits: list[bool], kickoffs: list[datetime], season_start: datetime,
            n: int = LAST_N_SQUARES) -> tuple[list[bool], int | None]:
    """Last n hit/miss squares (newest first) and the index of the first one before `season_start`
    (the season break is drawn before it), None when all n are from this season."""
    return hits[:n], next((i for i, k in enumerate(kickoffs[:n]) if k < season_start), None)


def shrink_one_sided(h: int, n: int, k: float = PRIOR_WEIGHT, m: float = PRIOR_MEAN) -> float | None:
    """s(h, n) = (h + k*m') / (n + k), m' = min(m, h/n): the prior can only pull p down. For legs with no
    published complement (player legs). None with no games."""
    if n == 0:
        return None
    return (h + k * min(m, h / n)) / (n + k)


def shrink(h: int, n: int, k: float = PRIOR_WEIGHT, m: float = PRIOR_MEAN) -> float | None:
    """The one-sided s on the side with h/n >= 0.5; the other side is 1 - s(n - h, n), so complementary legs
    sum to 1. None with no games."""
    if n and 2 * h < n:
        return 1 - shrink_one_sided(n - h, n, k, m)
    return shrink_one_sided(h, n, k, m)


def blend(ht: int, nt: int, ho: int, no: int, w: float = OPP_WEIGHT) -> tuple[float, float, int] | None:
    """(p_adj, p_raw, n) for a team leg from the team's record (ht/nt) and the opponent mirror's (ho/no).
    None when either record is empty (the leg is Skipped, never ranked on one side)."""
    if not nt or not no:
        return None
    return (w * shrink(ht, nt) + (1 - w) * shrink(ho, no), w * ht / nt + (1 - w) * ho / no, min(nt, no))


def polymarket_fee(ask: float, theta: float) -> float:
    """Polymarket US taker fee per contract, theta * p * (1 - p), unrounded (rounding is per order)."""
    return theta * ask * (1 - ask)


def kalshi_fee(ask: float, multiplier: float = 1.0) -> float:
    """Kalshi taker fee per contract, 0.07 * M * p * (1 - p), unrounded (rounding is per order)."""
    return KALSHI_FEE_RATE * multiplier * ask * (1 - ask)


def cost(venue: str, ask: float, coef: float) -> float:
    """All-in cost per contract: ask + fee. `coef` = Polymarket theta or Kalshi fee multiplier M."""
    return ask + (polymarket_fee(ask, coef) if venue == "polymarket" else kalshi_fee(ask, coef))


def usable(ask: float | None, spread: float | None) -> bool:
    """Empty-book rule (6.2): no usable price when the spread is above NO_PRICE_SPREAD, or the ask is at least
    NO_PRICE_ASK with no bid on this side. One book per market, so a missing spread is exactly "no bid on this side"
    (YES leg: no YES bid; NO leg: no YES ask), and a bid <= 0.05 under an ask >= 0.95 is a spread >= 0.90."""
    if ask is None:
        return False
    if spread is None:
        return round(ask, 9) < NO_PRICE_ASK
    return round(spread, 9) <= NO_PRICE_SPREAD


def cheaper(costs: dict[str, float | None], tol: float = CHEAPER_TOL) -> list[str]:
    """Keys of the contracts whose all-in cost is within `tol` of the lowest, in input order.
    Missing (None/NaN) costs are ignored; [] when there is none."""
    ok = {k: c for k, c in costs.items() if c is not None and not math.isnan(c)}  # None first, so isnan sees a number
    if not ok:
        return []
    lo = min(ok.values())
    return [k for k, c in ok.items() if c - lo < tol]


def edge(p: float | None, c: float | None) -> float | None:
    return None if p is None or c is None else p - c


def combo(legs: list[dict]) -> dict:
    """Combo checker numbers (SPEC 10) for legs from different matches. Each leg is its chosen contract's
    p_adj, ask, spread and all-in cost. p_all assumes independent matches. cost = the equivalent parlay's price
    (stake rolled from each leg to the next). mid uses each side's midpoint, ask - spread/2: for a NO leg the NO ask
    is 1 - YES bid, so this is 1 - (YES ask + YES bid)/2. fees = cost - ask, spread_take = ask - mid."""
    p_all = math.prod(x["p_adj"] for x in legs)
    c = math.prod(x["cost"] for x in legs)
    a = math.prod(x["ask"] for x in legs)
    mid = None if any(x["spread"] is None for x in legs) else math.prod(x["ask"] - x["spread"] / 2 for x in legs)
    return {"p_all": p_all, "cost": c, "ask": a, "mid": mid, "edge": p_all - c, "fees": c - a,
            "spread_take": None if mid is None else a - mid}
