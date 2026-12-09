"""Dev check: discovery + matching live. Console only; FotMob league pages go to the gitignored cache.

    uv run python scripts/dev/match.py            # match report
    uv run python scripts/dev/match.py --leagues  # also: unmapped venue leagues with FotMob id candidates

Prints per venue: games matched to FotMob, paired across venues, unmatched by reason; kickoff differences;
every team identified by position only (to spot-check and fill config/aliases.yaml); the 30 most common
unmatched team names.
"""

import json
import re
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime

import httpx

from sspi.config import ALIASES, FOTMOB_CACHE, FOTMOB_RUN_BUDGET, LEAGUES, STATS_MIN_INTERVAL
from sspi.matching import SKIP_AMBIGUOUS, SKIP_NO_TEAM, build_games, load_aliases, load_leagues, norm
from sspi.sources import fotmob, kalshi, polymarket
from sspi.sources._http import Throttle

UA = {"User-Agent": "Mozilla/5.0 (sspi dev match)"}
SITEMAP = FOTMOB_CACHE / "sitemap_leagues.json"  # {id: slug}, fetched once

now = datetime.now(UTC)
markets = []
for name, mod in (("polymarket", polymarket), ("kalshi", kalshi)):
    with httpx.Client(base_url=mod.BASE, headers=UA, timeout=30) as c:
        ms, status = mod.discover(c, now)
    print(f"{name}: ok={status.ok} {status.message or ''} games {len({m.game_id for m in ms})}")
    markets += ms

leagues, aliases = load_leagues(LEAGUES), load_aliases(ALIASES)
ta = aliases["teams"]
needed = {leagues[k] for m in markets if leagues.get(k := f"{m.venue}:{m.league}")}
with httpx.Client(headers=UA, timeout=30, follow_redirects=True) as c:
    t = Throttle(c, STATS_MIN_INTERVAL, blocking=True)
    fm = fotmob.FotMob(t, now=now, budget=FOTMOB_RUN_BUDGET)
    fixtures = {i: fm.league_fixtures(i) for i in sorted(needed)}
    print(f"fotmob: {len(needed)} leagues, fetched {fm.fetched}, cached {fm.cached}, errors {fm.errors}, "
          f"blocked {fm.blocked}")

    if "--leagues" in sys.argv:
        if not SITEMAP.exists():
            ids = {}
            for n in range(1, 30):
                try:
                    r = t.get(f"https://www.fotmob.com/sitemap/en/leagues/{n}.xml")
                except httpx.HTTPStatusError:
                    break
                ids.update(re.findall(r"/leagues/(\d+)/overview/([\w-]+)</loc>", r.text))
            SITEMAP.parent.mkdir(parents=True, exist_ok=True)
            SITEMAP.write_text(json.dumps(ids))
        by_slug = defaultdict(list)
        for i, slug in json.loads(SITEMAP.read_text()).items():
            by_slug[norm(slug.replace("-", " "))].append(i)

games = build_games(markets, fixtures, leagues, aliases)

for venue in ("polymarket", "kalshi"):
    vg = [g for g in games if any(m.venue == venue for m in g.markets)]
    print(f"\n== {venue}: {len(vg)} games")
    print(f"  matched to FotMob: {sum(g.fixture is not None for g in vg)}")
    print(f"  paired across venues: {sum(len({m.venue for m in g.markets}) == 2 for g in vg)}")
    for reason, n in Counter(g.skip for g in vg if g.skip).most_common():
        print(f"  unmatched: {reason}: {n}")
    print(f"  can go to extra time (matched): {Counter(g.can_go_to_et for g in vg if g.fixture)}")

deltas = Counter(round((m.kickoff - g.fixture.kickoff).total_seconds() / 60) for g in games if g.fixture
                 for m in {m.venue: m for m in g.markets}.values())
print(f"\nkickoff venue - FotMob (minutes): {dict(sorted(deltas.items()))}")

print("\nteams identified by position only (league | venue name -> other name):")
for g in games:
    heads = list({m.venue: m for m in g.markets}.values())
    for m in heads:
        if g.fixture:
            f = g.fixture
            for pos, name, fname, short in (("home", m.home, f.home, f.home_short),
                                            ("away", m.away, f.away, f.away_short)):
                if norm(name, ta) not in {norm(fname, ta), norm(short, ta)}:
                    print(f"  {m.venue}:{m.league} | {name!r} -> FotMob {fname!r} ({pos})")
    if len(heads) == 2:
        a, b = heads
        for pos in ("home", "away"):
            if norm(getattr(a, pos), ta) != norm(getattr(b, pos), ta):
                print(f"  {a.venue}:{a.league}/{b.league} | {getattr(a, pos)!r} -> kalshi {getattr(b, pos)!r} "
                      f"({pos})")

unmatched = Counter((m.venue, m.league, n) for g in games if g.skip in (SKIP_NO_TEAM, SKIP_AMBIGUOUS)
                    for m in {m.venue: m for m in g.markets}.values() for n in (m.home, m.away))
print("\n30 most common unmatched team names (venue:league | name):")
for (venue, league, name), n in unmatched.most_common(30):
    print(f"  {n:3}  {venue}:{league} | {name}")

if "--leagues" in sys.argv:
    print("\nunmapped venue leagues (games) -> FotMob candidates by exact normalized slug:")
    unm = Counter((m.venue, m.league, m.league_name) for m in {(m.venue, m.game_id): m for m in markets}.values()
                  if f"{m.venue}:{m.league}" not in leagues)
    for (venue, league, label), n in unm.most_common():
        cands = sorted({i for s in (label, league) if s for i in by_slug.get(norm(s), [])}, key=int)
        print(f"  {venue}:{league}  ({label!r}, {n} games) -> {cands or '-'}")

print("\nambiguous games (venue:league | home v away @ kickoff):")
for g in games:
    if g.skip == SKIP_AMBIGUOUS:
        for m in {m.venue: m for m in g.markets}.values():
            print(f"  {m.venue}:{m.league} | {m.home} v {m.away} @ {m.kickoff:%m-%d %H:%M}")
