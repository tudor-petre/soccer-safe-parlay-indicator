"""Pydantic models."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, field_validator

Venue = Literal["polymarket", "kalshi"]
Period = Literal["full", "1h", "2h"]


class Family(StrEnum):
    """Threshold market families (SPEC 4.1, 4.2, table 7.2)."""

    WINNER = "winner"
    DRAW = "draw"
    SPREAD = "spread"
    TOTAL = "total"
    TEAM_TOTAL = "team_total"
    BTTS = "btts"
    FIRST_TO_SCORE = "first_to_score"
    NO_GOAL = "no_goal"
    CORNERS = "corners"
    TEAM_CORNERS = "team_corners"
    PLAYER_GOALS = "player_goals"
    PLAYER_ASSISTS = "player_assists"
    PLAYER_SCORE_OR_ASSIST = "player_score_or_assist"


class Market(BaseModel):
    """One venue contract.

    Line convention for both venues: over-type lines are X.5 (hit = stat >= X+1, so Kalshi "10+ corners"
    is 9.5 and a player "1+" is 0.5); a spread line is the signed handicap of `team`.
    `no_ask` is the venue's own NO ask field, None when the venue has no real NO ask (no NO leg).
    """

    venue: Venue
    market_id: str
    game_id: str
    kickoff: datetime
    league: str
    home: str
    away: str
    home_id: str | None = None
    away_id: str | None = None
    family: Family | None = None
    period: Period | None = None
    team: str | None = None
    team_id: str | None = None
    line: float | None = None
    player: str | None = None
    yes_label: str | None = None
    no_label: str | None = None
    yes_ask: float | None = None
    yes_bid: float | None = None
    no_ask: float | None = None
    fee_theta: float | None = None
    fee_multiplier: float | None = None
    rules: str = ""
    skip_reason: str | None = None

    @field_validator("kickoff")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("kickoff must be timezone-aware")
        return v.astimezone(UTC)


class SourceStatus(BaseModel):
    source: Venue
    ok: bool
    message: str | None = None
    fetched_at: datetime
    dropped: dict[str, int] = {}  # Kalshi: soccer events with no matching milestone, by league


_SUFFIX = {"full": "", "1h": " (1st half)", "2h": " (2nd half)"}


def labels(family: Family, period: Period, team=None, other=None, line=None, player=None) -> tuple[str, str]:
    """Plain-words labels for the YES and NO side."""
    n = None if line is None else int(line + 0.5)
    yes, no = {
        Family.WINNER: lambda: (f"{team} to win", f"{team} not to win"),
        Family.DRAW: lambda: ("Draw", "No draw"),
        Family.SPREAD: lambda: (f"{team} {line:+g}", f"{other} {-line:+g}"),
        Family.TOTAL: lambda: (f"Over {line:g} goals", f"Under {line:g} goals"),
        Family.TEAM_TOTAL: lambda: (f"{team} over {line:g} goals", f"{team} under {line:g} goals"),
        Family.BTTS: lambda: ("Both teams to score", "Not both teams to score"),
        Family.FIRST_TO_SCORE: lambda: (f"{team} scores first", f"{team} doesn't score first"),
        Family.NO_GOAL: lambda: ("No goal", "A goal is scored"),
        Family.CORNERS: lambda: (f"Over {line:g} corners", f"Under {line:g} corners"),
        Family.TEAM_CORNERS: lambda: (f"{team} over {line:g} corners", f"{team} under {line:g} corners"),
        Family.PLAYER_GOALS: lambda: (f"{player} {n}+ goals", f"{player} under {n} goals"),
        Family.PLAYER_ASSISTS: lambda: (f"{player} {n}+ assists", f"{player} under {n} assists"),
        Family.PLAYER_SCORE_OR_ASSIST: lambda: (f"{player} to score or assist", f"{player} no goal or assist"),
    }[family]()
    return yes + _SUFFIX[period], no + _SUFFIX[period]
