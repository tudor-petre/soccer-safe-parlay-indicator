"""Dev check: FotMob histories for the 5 soonest discovered games in leagues with a known FotMob id.

Runs live within FOTMOB_RUN_BUDGET, caches to data/cache/fotmob/, prints counts and field presence only.
Run it twice: the second run should show cache hits instead of fetches.
"""

import unicodedata
from collections import Counter
from datetime import UTC, datetime

import httpx

from sspi.config import FOTMOB_RUN_BUDGET, STATS_MIN_INTERVAL, TEAM_WINDOW
from sspi.sources import fotmob, kalshi, polymarket
from sspi.sources._http import Throttle

UA = {"User-Agent": "Mozilla/5.0 (sspi dev history)"}
# shortcut: dev-only Polymarket code -> FotMob league id map; real venue <-> stats matching is step 5
FOTMOB_LEAGUE = {"epl": 47, "lal": 87, "bun": 54, "sea": 55, "lg1": 53, "ucl": 42, "uel": 73}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return " ".join(w for w in "".join(c if c.isalnum() else " " for c in s).split() if w not in ("fc", "cf"))


def fotmob_game(fm, league_id, m):
    """The FotMob fixture at this exact kickoff: the only one, or the one whose home name is equal."""
    pp = fm._page(f"/leagues/{league_id}/overview/x")
    if pp is None:
        return None
    at = [f for f in pp["fixtures"]["allMatches"] if fotmob._ts(f["status"]["utcTime"]) == m.kickoff]
    if len(at) > 1:
        at = [f for f in at if norm(m.home) in (norm(f["home"]["name"]), norm(f["home"].get("shortName", "")))]
    return (str(at[0]["home"]["id"]), str(at[0]["away"]["id"])) if len(at) == 1 else None


now = datetime.now(UTC)
venue_games = {}
for name, mod in (("polymarket", polymarket), ("kalshi", kalshi)):
    with httpx.Client(base_url=mod.BASE, headers=UA, timeout=30) as c:
        markets, status = mod.discover(c, now)
    venue_games[name] = {m.game_id: m for m in markets}
    print(f"{name} ok={status.ok}: {len(venue_games[name])} games")
games = venue_games["polymarket"]

# shortcut: dev count only; a game on both venues counts once by kickoff + normalized names (step 5 matches properly)
distinct = {(m.kickoff, norm(m.home), norm(m.away)) for g in venue_games.values() for m in g.values()}
teams = {t for _, h, a in distinct for t in (h, a)}
print(f"distinct games across venues: {len(distinct)}, distinct team names: {len(teams)}")
SEC_PER_PAGE = 2.5  # measured, DATA_SOURCES step 3
for label, share in (("low (league peers share 40% of match pages)", 0.6), ("high (no sharing)", 1.0)):
    pages = round(len(teams) * (1 + TEAM_WINDOW * share))
    runs = -(-pages // FOTMOB_RUN_BUDGET)
    print(f"  first fill {label}: ~{pages} pages, ~{pages * SEC_PER_PAGE / 3600:.0f} h fetching, "
          f"{runs} runs of {FOTMOB_RUN_BUDGET} (~{runs / 4:.0f} h on the 15-min schedule)")

with httpx.Client(headers=UA, timeout=30, follow_redirects=True) as c:
    fm = fotmob.FotMob(Throttle(c, STATS_MIN_INTERVAL, blocking=True), now=now)
    picked = []
    for m in sorted((m for m in games.values() if m.league in FOTMOB_LEAGUE), key=lambda m: m.kickoff):
        if len(picked) == 5 or fm.blocked:
            break
        if ids := fotmob_game(fm, FOTMOB_LEAGUE[m.league], m):
            picked.append((m.kickoff, True, *ids))
        else:
            print(f"  {m.league} {m.kickoff:%m-%d %H:%M}: no single FotMob fixture at this kickoff")
    lookups = fm.fetched
    r = fm.fill(picked)

print(f"\ngames {len(picked)}, league-page lookups {lookups}")
print(f"fetched {r.fetched}, cached hits {r.cached}, budget left {r.budget_left}, errors {r.errors}, "
      f"blocked {r.blocked}, incomplete teams {len(r.incomplete)}")
print("team  window  complete  HT  goals  corners  corners+ET  players  player-stats  ET-matches")
for team, ms in r.histories.items():
    n = lambda f: sum(1 for m in ms if f(m))  # noqa: E731
    print(f"{team:>6} {len(ms):6} {team not in r.incomplete!s:>9} {n(lambda m: m.ht_home is not None):3} "
          f"{n(lambda m: m.goals is not None):6} {n(lambda m: m.corners_home is not None):8} "
          f"{n(lambda m: m.corners_incl_et_home is not None):10} {n(lambda m: m.players):8} "
          f"{n(lambda m: m.players and m.players[0].minutes is not None):13} {n(lambda m: m.extra_time):11}")
print("coverage levels:", dict(Counter(m.coverage for ms in r.histories.values() for m in ms)))
