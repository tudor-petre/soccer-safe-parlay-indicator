"""SPEC 7.5 flags: display only, they never change p or the ranking. One icon per leg, coloured by `worst`."""

from datetime import datetime, timedelta

from sspi.config import BIG_EDGE, CONGESTION_DAYS, HOME_AWAY_SPLIT, OPP_DISAGREE, SMALL_SAMPLE, WIDE_SPREAD

LEVELS = ["red", "orange", "yellow", "grey"]


def _pct(x: float) -> str:
    return f"{x:.0%}"


def flags(*, kickoff: datetime, n: int, spread: float | None, last_played: list[datetime],
          team_raw: float | None = None, opp_raw: float | None = None,
          home_away: tuple[float | None, float | None] | None = None, player: bool = False,
          own_goal_rule: bool = False, edge: float | None = None,
          leagues: tuple[str | None, str | None] | None = None, no_price: str | None = None) -> list[dict]:
    """Flags of one leg, most serious first. `last_played`: each involved team's newest past match;
    `home_away`: the team record's hit rate at home and away (None = no matches there); `leagues`: both teams'
    primary leagues (team and pooled legs; None = unknown); `no_price`: why no contract has a usable price (6.2)."""
    out = []
    if leagues and (None in leagues or leagues[0] != leagues[1]):
        a, b = (x or "unknown" for x in leagues)
        out.append(("orange", "different_leagues", f"records from different leagues: {a} vs {b}"))
    if edge is not None and round(edge, 9) > BIG_EDGE:
        out.append(("orange", "big_edge", f"unusually large edge {edge:+.2f}, likely a model gap"))
    if team_raw is not None and opp_raw is not None and round(abs(team_raw - opp_raw), 9) >= OPP_DISAGREE:
        out.append(("orange", "opp_disagree", (f"team {_pct(team_raw)} vs opponent mirror {_pct(opp_raw)}: "
                                               "the blend hides a conflict")))
    if any(kickoff - t <= timedelta(days=CONGESTION_DAYS) for t in last_played):
        days = min((kickoff - t) for t in last_played).total_seconds() / 86400
        out.append(("yellow", "congestion", f"played {days:.1f} days before kickoff"))
    if no_price:  # the leg is thin and has no chosen contract, so no spread or edge to flag
        out.append(("grey", "no_usable_price", f"no usable price: {no_price}"))
    elif spread is None or round(spread, 9) > WIDE_SPREAD:
        out.append(("yellow", "wide_spread", "no bid" if spread is None else f"spread {spread:.2f}"))
    if n < SMALL_SAMPLE:
        out.append(("yellow", "small_sample", f"only {n} matches"))
    if home_away and None not in home_away and round(abs(home_away[0] - home_away[1]), 9) > HOME_AWAY_SPLIT:
        out.append(("grey", "home_away", f"home {_pct(home_away[0])} vs away {_pct(home_away[1])}"))
    if player:  # shortcut: upcoming lineups aren't fetched yet (owner, 2026-12-09); fetch them to set red/orange
        out.append(("grey", "lineup_not_checked", "lineup not checked (flag couldn't be computed)"))
    if own_goal_rule:
        out.append(("grey", "own_goal_rule", "Kalshi rules don't say whether own goals count; hit rate excludes them"))
    out.sort(key=lambda f: LEVELS.index(f[0]))
    return [{"level": lv, "code": c, "text": t} for lv, c, t in out]


def worst(fs: list[dict]) -> str | None:
    return fs[0]["level"] if fs else None
