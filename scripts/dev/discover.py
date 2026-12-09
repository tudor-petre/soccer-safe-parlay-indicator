"""Dev check: run both venue clients live and print counts only (no names, no bodies)."""

from collections import Counter
from datetime import UTC, datetime

import httpx

from sspi.sources import kalshi, polymarket

UA = {"User-Agent": "Mozilla/5.0 (sspi dev discover)"}


def report(name, markets, status):
    print(f"\n== {name}: ok={status.ok} message={status.message!r} fetched_at={status.fetched_at:%Y-%m-%d %H:%M}Z")
    print(f"games {len({m.game_id for m in markets})}, markets {len(markets)}, "
          f"leagues {len({m.league for m in markets})}")
    fams = Counter((m.family.value, m.period) for m in markets if m.family)
    for (fam, period), n in sorted(fams.items()):
        print(f"  {fam:24} {period:4} {n}")
    print(f"  no NO ask (no NO leg): {sum(m.family is not None and m.no_ask is None for m in markets)}")
    for reason, n in Counter(m.skip_reason for m in markets if m.skip_reason).most_common():
        print(f"  skipped: {reason}: {n}")
    if status.dropped:
        print("  soccer events with no milestone (fetched from now-1d), by league:")
        for league, n in sorted(status.dropped.items(), key=lambda x: -x[1]):
            print(f"    {league}: {n}")


now = datetime.now(UTC)
for name, mod in (("polymarket", polymarket), ("kalshi", kalshi)):
    with httpx.Client(base_url=mod.BASE, headers=UA, timeout=30) as c:
        report(name, *mod.discover(c, now))
