# Soccer Safe Parlay Indicator

`docs/SPEC.md` is the source of truth; `docs/DATA_SOURCES.md` holds verified facts.

## Hard rules (SPEC section 3)

- **No combo builder.** Ranked single legs only, plus a pre-bet checker for legs the user ticks.
- **Read-only.** Public market-data endpoints only. Never place, cancel or sign orders.
- **Never fake data.** A failed source shows an error pill and its rows are left out or marked.
  No fallback to sample, cached-from-yesterday or made-up numbers on the live site.
  Tests use synthetic fixtures only.
- **Price = the venue's own best ask for the side being bought** (YES ask for a YES leg; for a NO leg the
  venue's NO ask field: Polymarket US `marketSides[long=false].quote`, Kalshi `no_ask_dollars`). Never mid or
  last trade. Both venues run one book per market, so the NO ask they publish equals 1 − YES bid; read it from
  the venue, don't compute it. No YES bid (Polymarket NO quote absent, Kalshi `no_ask` = 1.00) = no real
  NO ask = no NO leg. Show the spread.
- **One leg per outcome.** Equivalent contracts (e.g. Polymarket "Under 2.5" and Kalshi NO on "Over 2.5")
  are merged into one leg priced at the cheapest all-in cost among them when they settle on the same
  outcome for that match, decided from the rules text plus the match format (e.g. a contract counting
  extra time equals a regulation-only one in a match that can't go to extra time). Player markets are
  never merged across venues (section 6.4).
- **Exact matching across venues and to stats** (game, team, player, market, line). Names may be
  normalized (accents, "FC", "CF", punctuation, case) but never fuzzy-matched. Ambiguous = no match.
- **All formulas live in the Python package**, with one exception: `web/src/pricing.ts` mirrors
  fee, cost, edge, "cheaper", the empty-book rule (`usable`) and the combo products for the live price layer and combo checker, tested against shared vectors (section 7.4).
  Filters in the browser only hide/show published legs; they never compute probabilities.
  The browser may show h/n of published counts and colour chips by a published threshold.
- **Publish conclusions, not source databases.** Published JSON holds legs, hit rates, hit/miss
  squares and flags, not raw FotMob responses, lineups tables or stat dumps. Raw responses
  are never committed to the public repo.
- **No crests, logos, player photos or third-party branding.** Teams are team-coloured badges with
  abbreviations; players are initials.
- **Every page shows the disclaimer:** research tool, not betting advice; not affiliated with
  Polymarket, Kalshi, FotMob or any league; venue age and location rules apply.

## Stack and layout (SPEC section 12)

- New public repo `soccer-safe-parlay-indicator` (Claude's call on the name), package `sspi`.
- Python 3.12 with `uv`, `httpx`, `pydantic`, `pytest`; Node 22, React, Vite, TypeScript, Tailwind,
  a frontend test runner (Vitest). Same split as NBA: Python computes, the web app displays.
- Layout:
  ```
  src/sspi/
    sources/polymarket.py   discovery + event markets -> Market
    sources/kalshi.py       discovery + markets -> Market
    sources/fotmob.py       team fixtures, match details -> Match, PlayerMatch (cached)
    matching.py             venue <-> venue, venue <-> stats teams/players (exact, normalized),
                            canonical outcome keys and dedupe (6.4)
    markets.py              market type -> hit function and opponent mirror (table 7.2)
    analytics.py            hit rate, streak, shrinkage, opponent-adjusted p, fees, cost, edge,
                            cheaper (port NBA functions)
    flags.py                section 7.5
    board.py                the only I/O glue: discover -> match -> fetch -> compute -> JSON
    refresh.py              CLI entry: run pipeline, write site/data, optional --publish
    config.py               every threshold and list named in docs/SPEC.md
    models.py               pydantic models
    ledger/                 forward-test ledger: record, grade (__init__), stats.py (SPEC 8.5)
  web/src/                  App, main page, match page, league page, leg detail, skipped, checker,
                            pricing.ts (live layer only)
  config/aliases.yaml       name overrides
  tests/                    pytest + synthetic fixtures; tests/vectors/pricing.json
  docs/SPEC.md              design spec, kept current
  docs/DATA_SOURCES.md      verified facts and spike results
  docs/CHANGELOG-model.md   model versions
  ```
- **Bump `MODEL_VERSION`** (config.py) on any change to a threshold, `OPP_WEIGHT`, shrinkage, a flag rule or a hit
  definition, with an entry in `docs/CHANGELOG-model.md`. The ledger groups results by it.
- `.gitignore`: `.env`, `data/`, `site/data/` on main, `tests/fixtures/real/` (real samples stay local).
- Every formula in `analytics.py`, every hit function and opponent mirror in `markets.py`, and the
  dedupe in `matching.py` gets a unit test with numbers worked out by hand (as NBA).

