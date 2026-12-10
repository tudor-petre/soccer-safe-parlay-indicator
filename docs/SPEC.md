# Design — Soccer Safe Parlay Indicator v1

Sibling of the NBA and NFL Safe Parlay Indicators (`safe-parlay-indicator`,
`nfl-safe-parlay-indicator`). Unless this document changes it, a rule, formula or
convention works exactly as in the NBA app (`docs/SPEC.md`, `CLAUDE.md`, `src/spi/analytics.py`).

Facts are tagged **[verified <date>]** with how they were checked, or **[unverified]** when still to be
confirmed (the spike, section 11, confirmed all the original ones; evidence in `docs/DATA_SOURCES.md`). Decisions are marked **(owner)** when the owner made them and
**(Claude's call)** when they were filled in during design and are open to correction.

Revision 2026-12-08 (review, all accepted by the owner): opponent-adjusted probability (7.3), price rule
covers NO sides (3), cross-contract dedupe (6.4), Actions-cache keys (5, 8.2), single-commit
`gh-pages` deploys (8.4), section reference fix (2).

Revision 2026-12-09 (spike S1–S8, `docs/DATA_SOURCES.md`, accepted by the owner): NO price = venue NO ask
(3, 6.4); Polymarket discovery via the soccer tag (4.1); Kalshi fees, discovery and player rules (4.2);
FotMob public pages, no SofaScore (5); same-outcome rule for dedupe (6.4); player legs never merged
across venues (6.4, 7.1); live prices Polymarket only (8.3); Kalshi corners and first-to-score legs
Skipped in knockout ties (7.2).

Revision 2026-12-09 (step 3, `docs/DATA_SOURCES.md` "Step 3 findings"): FotMob history is the current season
plus cached older records (earlier-season list needs signing) (5, 7.1); match pages by `/match/{id}`; per-run
page budget, priority, freshness and block handling (5); FotMob separates extra-time corners and goals, but
history can't price the extra chance extra time gives a future tie: in matches that can go to extra time, Kalshi
corners / first-to-score sides that extra time can only help are computed incl. extra time, the sides it can
hurt are Skipped (6.4, 7.2, 9).

Revision 2026-12-09 (step 5, `docs/DATA_SOURCES.md` "Step 5 findings"): FotMob has no public date page, so venue
games find their fixture through a hand-reviewed venue league → FotMob league map and league pages (owner) (5, 8.2);
game, team and player matching rules (6.5); how "can go to extra time" is decided (7.2); canonical key details (6.4);
Skipped reasons (9).

---

## 1. Intent

The owner builds parlays himself from single legs. This site finds soccer legs whose recent history says
they hit far more often than their price implies, and ranks them by edge, so he can pick the legs.

What's different from the NBA/NFL apps:
- **Soccer markets are mostly team and match markets** (team to score, totals, BTTS, results,
  spreads, halves, corners). Player props are fewer and listed only on match day.
- **Hit rates, not perfect streaks.** Soccer runs break more often than NBA rebound lines, so a leg
  qualifies on its hit rate over a window. The streak is shown, but no streak is required (owner).
- **Two venues as equals.** Polymarket US and Kalshi are both full venues: legs are ranked at the
  cheaper all-in price. Kalshi is the only venue for some player props (assists, score or assist).
- **Public.** A public GitHub repo and a public website that redeploys on every push (owner).
- **Completely free** (owner): no paid API, no paid hosting.

## 2. Goals, non-goals, anti-goals

**Goals**
1. A public site that shows, for every soccer game with open markets on Polymarket US or Kalshi, the
   **safe** legs (high hit rate, high estimated probability) ranked by edge (owner).
2. A **Risky** toggle that adds lower-probability legs (anytime scorers, higher totals, bigger
   spreads) (owner).
3. **Every league where viable props exist**, discovered automatically each refresh, no fixed list
   (owner). Viability rules in section 6.
4. Live prices on page load where the venues allow it, snapshot prices otherwise (architecture B
   with fallback A, owner).
5. FotMob-style look (owner, section 9).

**Non-goals (v1)**
- A combo builder, combo suggestions or auto-selection. The checker evaluates only ticked legs (as NBA).
- Placing, signing or cancelling orders. Any authenticated venue endpoint. Any stored key.
- A live in-game tracker, a combo/pick log, settlement or a Results tab.
- Statz (its terms; not needed once FotMob supplies history).
- Sportsbook odds, news, momentum charts, shot maps, brackets, coach or table-history charts.

**Anti-goals (a failure even if it works)**
- A risky leg that looks like a safe one. Risky legs are always visibly tagged.
- Made-up or stale numbers shown as current. Every price carries "live" or "as of HH:MM".
- An obscure-league leg shown on a tiny sample (3 of 3 = 100%).
- The site republishing FotMob's database (raw match data, lineups, stat tables) instead of
  conclusions (section 3).

## 3. Hard rules (go into the new repo's CLAUDE.md)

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
  fee, cost, edge, "cheaper" and the empty-book rule for the live price layer, tested against shared vectors (section 7.4).
  Filters in the browser only hide/show published legs; they never compute probabilities. The browser may show
  h/n of published counts (a raw hit rate, a Stats-tab share) and colour chips by a published threshold (owner, step 12).
- **Publish conclusions, not source databases.** Published JSON holds legs, hit rates, hit/miss
  squares and flags, not raw FotMob responses, lineups tables or stat dumps. Raw responses
  are never committed to the public repo.
- **No crests, logos, player photos or third-party branding.** Teams are team-coloured badges with
  abbreviations; players are initials.
- **Every page shows the disclaimer:** research tool, not betting advice; not affiliated with
  Polymarket, Kalshi, FotMob or any league; venue age and location rules apply.

## 4. Venues and markets

### 4.1 Polymarket US (public API, no key)
- Docs describe the public API as what you need "if you're building something that displays market
  information" [verified 2026-12-08, docs.polymarket.us/api-reference/introduction].
- League game list: `GET https://gateway.polymarket.us/v2/leagues/{league}/events?limit=50`. It
  returns upcoming games with **winner markets only** [verified 2026-12-08 on `epl`, `ucl`].
  Full markets per game: `GET /v1/events/slug/{slug}` (slug like `epl-mnc-cfc-2026-12-12`,
  `ucl-ast-psg-2026-12-08`; the slug date is usually the ET game date but not always, see Discovery)
  [verified 2026-12-08].
- **Discovery:** `GET /v2/tags/soccer/events?limit=100&offset=…`, paged until a page has < 100 events
  (6 calls on 2026-12-09, every upcoming soccer game). Same event and market fields as the league list,
  plus `primaryTag.slug` = league code. Keep events with `closed == false` and `startDate` in the
  discovery window; take the game date from `startDate`, never from the slug (slug dates can be off by
  days) [verified 2026-12-09, S5]. The soccer league codes are `/v2/sports` → `slug == "soccer"` (id 2,
  tagId 12) → `leagues[]` (161 codes); `/v1/sports` has no sport type [verified 2026-12-09].
- Coverage: only EPL, La Liga, Bundesliga, Serie A, Ligue 1 (`lg1`), UCL, UEL and UECL games carry full
  market sets (58–94 markets); most other leagues list only the 3 winner markets [verified 2026-12-09].
- Soccer market types seen [verified 2026-12-08, Man City–Chelsea 91 markets 4 days out; Aston
  Villa–PSG 124 markets on match day]:
  `soccer_team_full_time_winner`, `soccer_team_first_half_winner`, `soccer_team_second_half_winner`,
  `soccer_team_full_game_spread`, `soccer_team_first_half_spread`, `soccer_team_second_half_spread`,
  `soccer_team_full_game_total`, `soccer_team_first_half_total`, `soccer_team_second_half_total`,
  `soccer_team_total_goals`, `soccer_team_total_goals_first_half`, `soccer_game_btts`,
  `soccer_game_first_half_btts`, `soccer_game_second_half_btts`, `soccer_game_total_corners`,
  `soccer_game_first_team_to_score` (+ first/second-half versions), `soccer_game_exact_score`,
  `soccer_game_first_half_exact_score`, `soccer_player_goals`, `soccer_game_to_advance` (cup ties;
  includes extra time and penalties, not a threshold market → Skipped) [verified 2026-12-09].
- **Player goal props appear on match day only:** lines 1+, 2+, 3+ (21/7/5 markets on Villa–PSG),
  created 08:00 UTC for a 20:00 UTC kickoff. None on a game 4 days out [verified 2026-12-08].
- **Rules text (quote per market, parse `description`, show in the leg detail):**
  - Player goals: "If the listed player does not start the match, the market will settle to the last
    fair market price." "Extra time is included if played. Penalty shootouts are not included."
    "Own goals do not count." "Stat corrections enforced after settlement will not count."
    Postponed beyond 48 h → last fair market price [verified 2026-12-08].
  - Team goals and corners count "90 minutes plus stoppage time"; corners are "corners taken - not
    corners awarded" [verified 2026-12-08].
- Price: market `bestAskQuote.value` = YES best ask; `bestBidQuote.value` = YES best bid (either may be
  absent). `marketSides[]` has two sides: `long: true` (Yes / Over / the minus-line team) and
  `long: false` (No / Under / the plus-line team). NO ask = `marketSides[long=false].quote.value`
  (= 1 − YES bid; absent when there is no YES bid). The sides' `price` fields are never used
  [verified 2026-12-09 on 812 soccer markets, S8].
- Fee: θ·p·(1−p), θ = `feeCoefficient` = **0.11 on every soccer market** [verified 2026-12-09, S8].
- Rate limit: about one call per 2 s sustained, 429 with `Retry-After: 10` (measured 2026-12-05).

### 4.2 Kalshi (public API, no key)
- `https://api.elections.kalshi.com/trade-api/v2/series?category=Sports` lists **1,619 series tagged
  `Soccer`** [verified 2026-12-09], covering leagues down to the Bolivian Premier Division and the Faroe
  Islands Cup, and match markets (winner, spreads, totals, team totals, BTTS, halves, corners, first
  team to score, to advance).
- Player-prop series found [verified 2026-12-08 as series definitions; markets list on match day only.
  `KXUCLSHOT`, `KXUCLSOT`, `KXUCLSAVE` have never listed a market (2026-12-09)]:

  | League | Series |
  |---|---|
  | Champions League | `KXUCLGOAL` goalscorer, `KXUCLFIRSTGOAL`, `KXUCLAST` assists, `KXUCLSOA` score or assist, `KXUCLSHOT` shots, `KXUCLSOT` shots on target, `KXUCLSAVE` goalkeeper saves |
  | Premier League | `KXEPLGOAL`, `KXEPLFIRSTGOAL`, `KXEPLAST`, `KXEPLSOA` |
  | La Liga, Bundesliga, Serie A, Ligue 1 | `KXLALIGAGOAL`, `KXBUNDESLIGAGOAL`, `KXSERIEAGOAL`, `KXLIGUE1GOAL` |

- Fee: 0.07·M·p·(1−p), M = the series `fee_multiplier` = **1 on every soccer series** (`fee_type`
  `quadratic`, 17 series `quadratic_with_maker_fees`; takers pay the same) [verified 2026-12-09, S8].
- NO ask = `no_ask_dollars` (= 1 − `yes_bid_dollars`; 1.00 when there is no YES bid) [verified 2026-12-09].
- Player-market rules (GOAL, AST, SOA series) [verified 2026-12-09 on settled markets, S6]: the whole game
  counts, **extra time included**; a player who is active but never enters settles at fair price;
  **substitute appearances count** ("once a player enters the game"); own goals are **not mentioned**.
  FIRSTGOAL: own goals skipped; first goal before a sub enters → fair price. Parse each market's rules
  and show them; never assume they match Polymarket's.
- **Discovery of open soccer markets:** `GET /trade-api/v2/events?status=open&limit=200&with_nested_markets=true`
  paged by `cursor`, keeping events whose `series_ticker` is a `Soccer`-tagged series: about 87 calls,
  about 90 s, at 1 call/s (`KALSHI_MIN_INTERVAL`) [verified 2026-12-09, S6].
- No double-chance and no separate "Under" markets: totals are "Over X.5" only, spreads are "X wins by
  more than L" for each team [verified 2026-12-09].
- First goalscorer, exact score, to advance and player-of-the-year style markets are not threshold
  markets: they go to Skipped with the reason.
- The owner accepts that publishing Kalshi data conflicts with Kalshi's member Developer Agreement and
  risks his Kalshi account (owner).

## 5. Stats source

- **Only source: FotMob's public pages.** `src/sspi/sources/fotmob.py` reads the server-rendered
  `__NEXT_DATA__` JSON (`props.pageProps`) of the public pages; field paths are in
  `docs/DATA_SOURCES.md` (S7) [verified 2026-12-09, locally and from a GitHub Actions runner, S1/S7]:
  - League: `/leagues/{id}/overview/{slug}` → `fixtures.allMatches[]` (upcoming fixtures with ids, kickoff, team ids
    and names, round) and `playoff` (knockout bracket). Used to find the fixture of each venue game (6.5); cached,
    refetched after 12 h (`LEAGUE_LIST_MAX_AGE_HOURS`), spent from the run budget before team pages. FotMob has no
    public page listing all matches of a date (its date list needs the signed API).
  - Team fixtures: `/teams/{id}/overview/{slug}` → `fallback["team-{id}"].fixtures.allFixtures` (current
    season only, all competitions, FT score only). The earlier-seasons link `previousFixturesUrl` answers 400
    without a signature, so it is not used (owner, 2026-12-09).
  - Match details: `/match/{id}` (not the fixture `pageUrl`, which can render another game between the same
    teams) → `general`, `header`, `content` (HT and FT score, goal events with minute, scorer and `ownGoal`,
    lineups with starters and subs, team stats incl. corners per half and per extra-time half, player stats
    incl. shots, shots on target, assists, saves).
  - Pages are 0.6–1.9 MB each; the long-lived cache stores only the fields we use, never whole pages.
- FotMob's JSON API (`/api/data/*`) needs a signed `x-mas` header; **the owner decided not to build it**
  (2026-12-09). Never forge client signatures.
- **Coverage varies by league** (`general.coverageLevel`): `xG` and `ratings` leagues (EPL, LaLiga,
  Bolivian Primera) have everything above; `lower` leagues (Faroe Islands) have scores, HT, goals,
  lineups and subs but **no corners and no player stats**.
- **No SofaScore.** Its API answers 403 locally and from GitHub's runners (S2 failed, 2026-12-09).
  Matches FotMob doesn't cover go to Skipped.
- The owner accepts that FotMob's terms forbid automated retrieval and redistribution (FotMob terms,
  updated 2026-10-22, quoted in the brainstorm) (owner). Mitigations are design rules: publish
  conclusions only (section 3), fetch gently, cache finished matches.
- **Fetching** (`sources/fotmob.py`):
  - Each team's recent competitive matches (friendlies excluded): its current-season list, then cached
    records older than that list (7.1).
  - **Per-run page budget** `FOTMOB_RUN_BUDGET` (about 10 min of fetching; a page takes ~2.5 s), spent on
    major-league games first, then soonest kickoff. The first fill (~990 games) takes many runs; a team whose
    window isn't complete yet is marked incomplete and its legs go to Skipped ("history loading"), never a hit
    rate from a partial window. Complete = the team's list is fresh and every listed match in the window is on
    hand (a short window is complete when nothing more is reachable).
  - A team list is refetched when a listed match should have ended since it was fetched, or when it is older
    than 24 h and the team has an upcoming game (rescheduled or added matches).
  - A match record fetched more than 48 h after kickoff is final; a newer one is used as is and refetched
    with budget left over after incomplete teams, oldest fetch first.
  - **Blocks:** a 403, a 429 without `Retry-After`, or a page without `__NEXT_DATA__` (challenge page) stops all
    FotMob fetching for the rest of the run at once, keeps what was fetched, and reports `blocked: <reason>`
    (FotMob pill ✗). Never retried within the run.
  - One match-detail call per finished match, kept in a **long-lived cache** (a finished match
    doesn't change after ~48 h). The cache lives in GitHub's Actions cache (private to the repo, not
    published). Actions-cache behaviour the code must respect: an entry not read for 7 days is
    evicted; each repo has a 10 GB cap; a key can't be overwritten. So each run **saves under a new
    key** (`fotmob-${{ github.run_id }}`) and **restores with `restore-keys: fotmob-`** (newest
    match). The 20-minute schedule keeps it warm; after a long pause the cache may be gone, and the
    pipeline must then refetch gently (rate limit below) rather than fail.
  - Upcoming-match lineups: predicted and confirmed are kept apart; hit rates never use predicted
    lineups.
  - At most 1 request per second to FotMob (`STATS_MIN_INTERVAL`, Claude's call).

## 6. Which legs show up

### 6.1 Leagues (owner)
- **Major leagues** (config list `MAJOR_LEAGUES`, editable): Premier League, La Liga, Serie A,
  Bundesliga, Ligue 1, Champions League, Europa League, Conference League, MLS. **Every leg that
  passes the board's filters shows.**
- **All other leagues:** a leg shows only if its **raw hit rate is ≥ 90% over at least 10 games**
  (`OBSCURE_MIN_HIT_RATE = 0.90`, `OBSCURE_MIN_GAMES = 10`). The 10-game minimum was proposed by
  Claude and confirmed by the owner. The Risky toggle never adds obscure-league legs. "Raw hit rate" and
  "games" here are $p_{\text{raw}}$ and $n$ as defined in 7.3 (opponent-adjusted where 7.3 says so).

### 6.2 Everywhere
- **A real ask must exist** on at least one venue. A wide spread is flagged
  (`WIDE_SPREAD = 0.05`, Claude's call), not hidden.
- **Empty books have no usable price** (owner, 2026-12-10, model 1.2.0): a contract whose spread is above 0.50
  (`NO_PRICE_SPREAD`), or whose ask is ≥ 0.95 (`NO_PRICE_ASK`) with no bid on its side, has no usable price
  (`analytics.usable`). "Bid ≤ 0.05" needs no test of its own: under an ask ≥ 0.95 it is a spread ≥ 0.90. Each
  venue runs one book per market, so "no bid on this side" is a missing spread (YES leg: no YES bid; NO leg: no YES
  ask), read from the venue's fields. Such a contract is never the chosen one. A leg with an ask somewhere but no
  usable contract is class `thin` with no chosen contract (`best`, `edge_adj`, `edge_raw` null) and a grey
  `no_usable_price` flag (e.g. "ask 0.98, no bid"); a leg with no ask at all still goes to Skipped. Seen 2026-12-09:
  20+ Kalshi player legs ("3+ goals", YES ask 0.98 with no bid) were priced at 0.98 against $p_{\text{adj}} = 0$.
- **Stats must exist.** A leg whose team/player can't be matched to the stats source, whose league the
  stats source doesn't cover, or whose stat the league's coverage lacks (corners and player stats are
  absent at FotMob `coverageLevel: lower`), goes to **Skipped** with the reason (as NBA's Skipped tab).
- **Max price** 0.95 on the cheapest contract's ask (`MAX_PRICE`, as NBA, editable).

### 6.3 Safe vs risky (Claude's call on the numbers)
- **Safe** (default board): $p_{\text{adj}} \ge 0.75$ (`SAFE_P_MIN`) and raw hit rate ≥ 0.80
  (`MIN_HIT_RATE`) over ≥ 8 games (`MIN_GAMES`). Major leagues only use these; obscure leagues use 6.1.
- **Risky** (toggle, default off): major-league legs, team or player, that fail `SAFE_P_MIN` or
  `MIN_HIT_RATE` but have ≥ 8 games. Player legs use the same safe rule as team legs; most anytime
  scorer legs will land in Risky on their numbers. Each risky row carries a "Risky" tag and a
  different row tint.
- **Thin** (never shown on the board, counted in the Skipped tab's note): a major-league leg with fewer than 8 games,
  or any leg with no usable price (6.2). The ledger records thin legs but leaves them out of every stat (8.5).
- All thresholds are editable in a collapsible Filters panel; changing them only hides/shows legs.
  So the board files (`board/*.json`) contain every leg that passes 6.1–6.2 **plus** every risky candidate, each with
  its numbers, and the browser filters them.

### 6.4 Both sides of a market (Claude's call, accepted by the owner)
A YES-only board misses many of soccer's safest legs: "Under 4.5 goals", "Chelsea won't win",
"Not both teams to score" are the **NO** side of a listed market. v1 includes the NO side of every
threshold market whose venue has a real NO ask (Kalshi `no_ask_dollars` < 1.00; Polymarket US
`marketSides[long=false].quote` present) [verified 2026-12-09, S8]. The hit definition is the inverse
of 7.2, the price is the NO ask, and the leg is
labelled in plain words ("Under 4.5 goals", "Chelsea not to win"). Player props stay YES-only
("won't score" is not a parlay leg the owner asked for).

**Dedupe (one leg per outcome).** Different contracts can pay on the same outcome. Neither venue lists
an outcome twice (no separate "Under" markets, no double chance, Polymarket's opposite spread is the NO
side of the same market) [verified 2026-12-09, S8], so dedupe is **across venues**:
- Polymarket "Under 2.5" (NO side) ≡ Kalshi NO on "Over 2.5".
- Polymarket "Man City +1.5" (NO side of "Chelsea −1.5") ≡ Kalshi NO on "Chelsea wins by more than 1.5".
- NO on "X to win" ≡ "X not to win" on either venue.

**Same outcome for this match.** Contracts merge only when they settle on the same outcome for that
match, decided from each venue's rules text (settlement period) plus the match format (whether it can go
to extra time, as defined in 7.2) [rules verified 2026-12-09, S8b]:
- Always the same (merge): full-game winner/tie, totals, spreads, BTTS and team totals (90 min +
  stoppage, no extra time, on both venues, cups included); first- and second-half winner, totals,
  spreads and BTTS.
- Same only in a match that can't go to extra time (merge there): total corners and first team to
  score (Kalshi's rules count extra time, Polymarket's 90 min + stoppage). In a match that can go to
  extra time they differ and stay separate legs, each with its own hit definition (7.2).
- Never the same: player markets (see below).
- A contract family not in this list is treated as different until its rules are checked.

**Player markets are never equivalent across venues.** A Polymarket player-goal market (settles only if
the player starts) and a Kalshi player market (any appearance counts) on the same player and line are
separate legs with separate hit rates (7.1) and are never merged by this dedupe.

Each outcome gets a canonical key `(game, period, outcome type, team position or none, line, direction)`, where
game = the FotMob match id and team position = home/away of the matched fixture. Spreads are keyed from the home team:
(away, L, yes) ≡ (home, −L, no), so Kalshi NO on "Southport wins by more than 1.5" and Polymarket YES on
"Northfield +1.5" share a key. When contracts don't settle the same for that match, the key also includes the venue:
player markets always (plus the player), Kalshi's extra-time families (corners, team corners, first to score, no goal)
in a match that can go to extra time. Legs keep every contract; the YES side is kept even without an ask (step 6
sends a leg with no ask anywhere to Skipped), a NO side only with the venue's NO ask, never for player markets.
All contracts with the same key become one leg; its price is the **cheapest all-in cost** among them
(7.3 `cheaper()` extended to n contracts), and the leg detail lists every equivalent contract with
its venue, side and ask. Equivalence is decided only from parsed market type, period, team and
line, never from titles alone. A contract whose equivalence can't be decided stays a separate leg (no flag: keys
are always decided from parsed fields, so there is nothing left to flag; owner, step 12).

### 6.5 Matching games, teams and players (step 5, owner's rules)
Deterministic, never similarity-based (`matching.py`). Names are normalized: accents folded (incl. ø ł æ ı), case,
punctuation, and legal-form tokens dropped (`NAME_DROP_TOKENS`: FC, CF, SC, AFC, AC, …). Team qualifiers are never
dropped (II, B, U19/U21/U23, W, Women, Femenino, Reserves, Castilla-style names): "Real Madrid" ≠ "Real Madrid II".
`config/aliases.yaml` overrides names (teams, players), both sides normalized.
- **League map:** `config/leagues.yaml` maps `polymarket:<code>` / `kalshi:<league>` to a FotMob league id, hand-
  confirmed (`scripts/dev/match.py --leagues` proposes ids from FotMob's league sitemap; slugs collide). `null` =
  FotMob lacks the league ("stats source lacks this league"); absent = "league not mapped".
- **Game ↔ FotMob fixture:** kickoffs equal within `KICKOFF_TOL` (15 min; measured equal on all 161 matched games),
  the fixture in the game's mapped league, and at least one team's normalized name equal (FotMob name or short name)
  with home/away positions agreeing; the other team is then identified by position. Exactly one fixture must qualify
  and no other game of the same venue may claim it, else "ambiguous match"; none = "no stats match: team".
- **Polymarket ↔ Kalshi:** same rule, and both leagues must map to the same FotMob league; when either is unmapped or
  null, both names must be equal. A Polymarket game and a Kalshi game that don't pair by name but each match the same
  fixture are one game. Two venue views pointing to different fixtures = "ambiguous match".
- **Players:** the venue name, normalized, must equal exactly one player's normalized name among the players who
  appeared for that team in its FotMob history (both teams when the venue gives none); otherwise "no stats match:
  player" or "ambiguous player name".
- Futures listed as soccer events (e.g. Polymarket "MLS Eastern Conference Champion", more than two teams) are
  "not a game".

## 7. Metrics

### 7.1 Window (Claude's call)
- **Team legs:** the team's last **20** (`TEAM_WINDOW`) competitive matches, all competitions mixed (the owner agreed to
  the mixed default): the current season first, topped up from cached records of earlier seasons. FotMob's
  earlier-season list can't be fetched (5), so **after a season change the window may be short until the cache
  holds older matches**; a team is then judged on the shorter window (`MIN_GAMES` and the obscure-league
  minimum still apply). The leg detail shows the split by competition and home/away.
- **Player legs, Polymarket:** the player's last **20 starts** (`PLAYER_WINDOW`) for his current club. Only starts count,
  because a Polymarket player-goal market refunds at last fair price when the player doesn't start.
- **Player legs, Kalshi:** the player's last **20 appearances** (`PLAYER_WINDOW`; starts and sub appearances) for his
  current club, because every Kalshi player series counts sub appearances [verified 2026-12-09, S6].
  A Polymarket and a Kalshi leg on the same player and line are different legs with different windows
  and hit rates; they are never merged (6.4).
- `window_n` = matches in the window. `window_n < 20` is normal early in a season or for a new player.

### 7.2 Hit definitions per market (regulation = 90 min + stoppage)

| Market | Hit in a past match when… | Whose matches | Opponent mirror (7.3) |
|---|---|---|---|
| Team total goals over $X.5$ | team's regulation goals ≥ $X+1$ | that team | opponent **conceded** ≥ $X+1$ |
| Team first-half goals over $X.5$ | team's half-time goals ≥ $X+1$ | that team | opponent conceded ≥ $X+1$ by HT |
| Match total over $X.5$ (full / 1st half / 2nd half) | regulation / HT / (regulation − HT) total ≥ $X+1$ | both teams, pooled | — (pooled) |
| BTTS (full / 1st / 2nd half) | both teams scored in that period | both teams, pooled | — (pooled) |
| Winner "Will X win" (full / halves) | X ahead at end of that period | that team | opponent **behind** at end of that period |
| "Will it be a draw / tied" | level at end of that period | both teams, pooled | — (pooled) |
| Spread "X cover $L$" | X's margin $+ L > 0$ in that period | that team | opponent's margin $- L < 0$ |
| First team to score (full / halves) | X scored the first goal of that period | that team | opponent **conceded** the first goal |
| First team to score: no goal (full / halves) | no goal in that period | both teams, pooled | — (pooled) |
| Total corners over $X.5$ | regulation corners taken ≥ $X+1$ (Kalshi in a match that can go to extra time: see the 7.2 note) | both teams, pooled | — (pooled) |
| Player goals $N$+ (Polymarket) | goals in that start ≥ $N$, **extra time included**, own goals excluded | that player's starts | — |
| Player goals / assists / score-or-assist (Kalshi) | stat in that appearance ≥ line, extra time included | that player's appearances | — |

- **Pooled** (Claude's call): the home team's last 20 and the away team's last 20 combined, a match
  between the two counted once. Both teams' separate hit rates are shown side by side (FotMob-style
  comparison bar). Pooled legs already blend both sides, so they take no opponent mirror.
- **Opponent mirror:** the same event seen from the opponent's matches (e.g. "Chelsea concede 1+ in
  15/20"). For "that team" legs it is **part of $p$** (7.3), not display-only.
- NO-side legs (6.4) invert both the team's hit definition and the opponent mirror.
- Team markets use the regulation score, in league and knockout matches alike (all team-market rules
  on both venues say 90 min + stoppage), with one exception:
- **Can a match go to extra time** (`matching.can_go_to_et`, step 5): yes on any sign of a knockout match: a
  "to advance" market on either venue, Kalshi's milestone `is_ko`, or FotMob's round data (the match is in the league
  page's `playoff` bracket and isn't the first leg of a two-legged tie, or its round is a bracket stage). No only on a
  sign it can't (a numbered round outside the bracket, e.g. league rounds and the UCL league phase; Kalshi `is_ko`
  false) and no sign it can. Unknown = yes. FA Cup rounds are numbered like league rounds, so the bracket decides,
  not the number. A first leg with a "to advance" market counts as yes (conservative: only Skips more).
- **Kalshi total corners, team corners, first team to score and no goal** settle on the whole game
  including extra time. FotMob separates extra time in past matches [verified 2026-12-09, step 3]: corners
  `All` includes the extra-time halves, regulation = `FirstHalf + SecondHalf`; goals with minute > 90 are
  extra time. But a window is mostly league matches, so history can't capture the extra chance extra time
  gives a **future** knockout tie. So, in a match that can go to extra time (a single-leg cup tie or a second
  leg; any game with a "to advance" market on either venue, or whose format can't be determined):
  - sides extra time can only help (corners over, team corners over, first-to-score YES, no-goal NO) are
    computed with the extra-time-inclusive hit definition (whole-game corners; first goal and "a goal" over all
    goal events);
  - sides extra time can hurt (corners under, team corners under, first-to-score NO, no-goal YES) go to
    **Skipped** with "settles including extra time; history can't price it".
  In matches that can't go to extra time they use the regulation definitions above. Polymarket legs always use
  regulation (their rules say 90 min + stoppage). The two venues' legs stay separate in such matches (6.4).
- Kalshi player-goal rules don't say whether own goals count. Hit rates count only goals whose FotMob
  event has `ownGoal` not true, and the leg gets a grey flag "own-goal rule not stated"; the rules text
  is shown.
- A match missing the needed field (e.g. corners) is dropped from that leg's window, never counted as
  0. The detail shows "n matches missing corners".
- **Regulation score of a past extra-time match** (owner, step 4): the full-game and second-half score is
  rebuilt from goal events with minute ≤ 90 (stoppage included, own goals credited to the benefiting team),
  never taken from the after-extra-time score. Without goal events the match is dropped as missing
  ("n matches missing regulation score"). Matches without extra time use the stored FT score.
- **Half-lines only** (owner, step 4): totals, team totals, corners, team corners and spreads must have an
  X.5 line; any other line goes to Skipped with "unsupported line (push possible)".

### 7.3 Probability and edge (as NBA, with soccer inputs)
**Shrinkage** (as NBA). With $h$ hits in $n$ matches, prior mean $m = 0.80$ and prior weight
$k = 10$ (`PRIOR_MEAN`, `PRIOR_WEIGHT`):

\[ s(h, n) = \frac{h + k\,m'}{n + k}, \qquad m' = \min\!\left(m, \tfrac{h}{n}\right) \qquad (h/n \ge 0.5) \]
\[ s(h, n) = 1 - s(n - h, n) \qquad (h/n < 0.5) \]

Only the side with $h/n \ge 0.5$ is computed; its complement is $1 - p$, so a leg and its complement
always sum to 1, through the blend and on pooled legs too (revision 2026-12-09, owner; before it the low
side was left unshrunk and pairs summed to less than 1). Shrinkage is conservative on the ≥ 0.5 side, so the
complement side is correspondingly generous (pulled up toward $1 - m = 0.2$ below a 20 % rate).
The complement rule only applies where a complement can be published: **player legs** (YES only, 6.4) keep the
one-sided formula above for every $h/n$ (`shrink_one_sided`), so a low-rate player leg is not pulled up.
**Open items for v2:** rates in 0.2–0.8 are not shrunk at all ($m' = h/n$ there, so $s = h/n$); and the fixed
0.8/0.2 prior should become market-specific base rates, since longshot spreads and totals are over-pulled today
(pulled up toward 0.2 regardless of how rarely that market hits). Also open: should pooled legs be capped by
`different_leagues`? On 2026-12-10 (a European night) all 616 legs meeting the safe numbers carried it, so the Safe
view and Featured were empty; decide from the ledger (owner, step 12).

**Opponent adjustment** (Claude's call, accepted by the owner). Why: a team's own history ignores who
it plays, while the venue price does not. Ranking a team-only probability by edge would push to the
top exactly the legs where the market has priced in a strong opponent (adverse selection). So for
every leg whose "whose matches" column is **that team**, with the team's own record $(h_t, n_t)$ and
the opponent mirror's record $(h_o, n_o)$ from 7.2:

\[ p_{\text{adj}} = w\,s(h_t, n_t) + (1-w)\,s(h_o, n_o), \qquad
   p_{\text{raw}} = w\,\tfrac{h_t}{n_t} + (1-w)\,\tfrac{h_o}{n_o}, \qquad
   n = \min(n_t, n_o) \]

- $w = 0.5$ (`OPP_WEIGHT` in config) is a v1 choice, not a fitted value. A backtest against settled
  markets is the way to tune it later; until then it stays 0.5.
- If the opponent mirror can't be computed (opponent unmatched, $n_o = 0$), the leg goes to
  Skipped with that reason; it is never ranked on the team's record alone.
- **Pooled legs** (match totals, BTTS, draw, corners): $p_{\text{adj}} = s(h, n)$ and
  $p_{\text{raw}} = h/n$ on the pooled sample. **Player legs:** the one-sided $s(h, n)$ on the player's window.
- The leg detail shows both components (team and opponent, shrunk and raw) so the blend is visible.
- **Known v1 limit: competition strength** (owner, step 6). Windows mix competitions and the blend doesn't weigh
  opposition quality, so a team that dominates a weaker league inflates its record and its mirror against a stronger
  opponent (first board: Porto never behind at half-time in 20/20, mostly Liga Portugal, made Liverpool–Porto five of
  the top ten). v1 guard: each team's **primary league** is the most common domestic league in its window (cups and
  European competitions left out); when the two teams' primary leagues differ (or one is unknown), team and pooled legs
  get an orange flag "records from different leagues" and are **risky at most**, never safe. Player legs are not
  affected. The planned v2 fix is a backtest against settled markets (which also tunes $w$).

Worked example (for the unit tests): Man City scored 1+ in 19/20, Chelsea conceded 1+ in 12/20.

\[ s_t = \frac{19 + 10 \cdot 0.8}{30} = 0.900, \quad
   s_o = \frac{12 + 10 \cdot 0.6}{30} = 0.600, \quad
   p_{\text{adj}} = 0.750, \quad p_{\text{raw}} = \tfrac{1}{2}(0.95 + 0.60) = 0.775 \]

**Cost and edge.**
- Polymarket cost per contract: $c_P = a_P + \theta\,a_P(1-a_P)$.
- Kalshi cost per contract: $c_K = a_K + 0.07\,M\,a_K(1-a_K)$.
- **Contract for the leg:** the cheapest all-in cost among all equivalent contracts (6.4), using
  `cheaper()` from NBA (tolerance $0.001$) extended to n candidates. If only one contract exists,
  that one.
- $\text{edge}_{\text{adj}} = p_{\text{adj}} - c$ (ranking default), $\text{edge}_{\text{raw}} = p_{\text{raw}} - c$.
- Also shown: streak (consecutive most recent hits, team's own record), last 10 as hit/miss squares
  (season break marked), hits/games for team and opponent, every equivalent contract's ask, bid,
  spread and fee.

### 7.4 Same formulas in the browser
`web/src/pricing.ts` implements only fee, cost, edge, cheaper and the empty-book rule (`usable`, 6.2), plus the per-contract price block and the
leg's contract choice built from them (step 10), and the combo products (`combo`, step 11, section 10). A shared file
`tests/vectors/pricing.json` (inputs and expected outputs generated by the Python functions) is
checked by both `pytest` and the frontend test runner, so the two can't drift.

### 7.5 Flags (display only; never change $p$ or ranking)
One flag icon per leg, coloured by its most serious flag (as NBA):
- **Red:** player not in the confirmed XI, or listed injured or suspended. *Not computed yet (owner, step 6): upcoming
  lineups aren't fetched, so player legs carry a grey "lineup not checked" flag instead of red/orange lineup flags.*
- **Orange:** lineups not confirmed yet (player legs), or the team's and opponent's raw rates
  disagree by ≥ 30 points (`OPP_DISAGREE = 0.30`, Claude's call; ≥ since step 6, owner): the blend is hiding a
  conflict; records from different leagues (7.3, owner); unusually large edge, `edge_adj` > `BIG_EDGE` (0.10, owner):
  more likely a model gap than a mispriced market.
- **Yellow:** fixture congestion (team played ≤ 3 days ago, `CONGESTION_DAYS`), wide spread
  (`WIDE_SPREAD`), or small sample (n < 10, `SMALL_SAMPLE`).
- **Grey:** home/away split differs by > 20 points (`HOME_AWAY_SPLIT`),
  Kalshi own-goal rule not stated (7.2), a flag that couldn't be computed, or no usable price (6.2; it replaces the
  wide-spread flag, since such a leg has no chosen contract).

## 8. Architecture: B with fallback A (owner)

### 8.1 Pieces
```
GitHub repo (public)
├── src/sspi/            Python: sources, discovery, matching, analytics, board assembly
├── web/                 React + Vite + TypeScript + Tailwind static site
└── .github/workflows/
    ├── refresh.yml      schedule (every 20 min) + push to main (not docs/markdown) + manual
    └── ci.yml           ruff + pytest, tsc + oxlint + Vitest, on pushes to main and pull requests
```

### 8.2 refresh.yml (one job, `concurrency: refresh` without cancelling a run in progress, 35-min timeout)
Every 20 minutes (owner, step 7: one run is ~20 min, ~5 min discovery + ~13 min FotMob at 240 pages). Operations:
`docs/OPERATIONS.md`.
1. **Discover** open soccer games and markets on Polymarket US and Kalshi for the next 7 days
   (New York dates). Gateway calls spaced ≥ 2 s (`GATEWAY_MIN_INTERVAL`), honour `Retry-After`.
2. **Match** markets across venues and to stats-source teams/players (exact, normalized, 6.5), via the
   venue league → FotMob league map `config/leagues.yaml` and FotMob league pages, then **dedupe** equivalent
   contracts (6.4). A hand-editable `config/aliases.yaml` overrides names that differ.
3. **Fetch history** from FotMob: restore the cache with `restore-keys: fotmob-`, fetch only finished
   matches not in it, save under `fotmob-${{ github.run_id }}` (section 5) with `if: always()` right after the
   refresh step, so a failed build or deploy never loses fetched pages. An empty cache is normal after a long pause.
4. **Compute** hit rates, $p_{\text{adj}}$ (opponent-adjusted, 7.3), snapshot edges, flags.
5. **Write** `site/data/board/index.json` (games, sources status, dates) and `site/data/board/{New York date}.json`
   (that day's legs, snapshot prices with timestamp) (owner, step 6: split for size),
   `site/data/match/{id}.json` (per-match legs, form squares, comparison bars), `site/data/skipped.json`.
   League cards (`league/{id}.json`) aren't published until the league page shows them (owner, step 12).
6. **Build** the web app (Vite copies `site/data` into the build) and **deploy** it as a Pages artifact (8.4).
- **Early skip** (owner, step 7): the FotMob fill (step 3) is skipped when no mapped game kicks off in the next 36 h
  **and** every team in the discovered mapped games has a complete history (`board.fill_needed`, checked by a
  cache-only pass). Otherwise the budget is spent as usual, so the first fill keeps going on quiet days. Prices are
  always rebuilt and deployed.
- **Self-chain** (owner, 2026-12-10: the `*/20` schedule never fired). A `chain` job (`needs: refresh`,
  `if: always()`, `actions: write` on that job only) sleeps until ~20 min after the refresh job started, then
  dispatches the next run with `GITHUB_TOKEN`, up to 3 tries. Guards checked before dispatching
  (`scripts/ops/chain.py`, each logs its reason): repo variable `CHAIN_ENABLED` is `'true'`; fewer than 2 schedule runs
  in the last 60 min (the cron works, it takes over); fewer than 80 refresh runs today (UTC); no other refresh run
  queued. The cron stays in place. The run report's first line names the trigger.
- Logs show only the run report (counts, source statuses, block reason), never response bodies.
- No secrets beyond the built-in `GITHUB_TOKEN` (all sources are keyless).
- Known GitHub behaviour: scheduled runs can start minutes late; scheduled workflows in public repos
  are disabled after 60 days without repository activity [GitHub docs; check during setup].

### 8.3 Live price layer (B)
- On page open, every leg shows its snapshot price stamped "as of HH:MM".
- The browser then refreshes prices **for the games in view**: one Polymarket event call per game
  (≥ 2 s apart), then recomputes cost, edge and cheaper with
  `pricing.ts` across each leg's equivalent contracts. Updated legs show "live". Progress shown per
  game, as NFL's progressive load.
- Ranking re-sorts after live prices land; $p_{\text{adj}}$ never changes in the browser.
- **Live prices are Polymarket only.** The gateway allows any origin (`Access-Control-Allow-Origin: *`);
  Kalshi allow-lists origins (`kalshi.com`, some localhost ports) and answers 403 to a GitHub Pages
  origin [verified 2026-12-09, S3/S4]. Kalshi legs always keep snapshot prices and its pill says
  "snapshot (CORS)" by design. Don't test the Kalshi path on localhost:3000 or :8080: those origins are
  allowed and hide the production failure.
- **Fallback A:** if Polymarket refuses or errors, its pill shows "snapshot" and its legs keep snapshot
  prices. The site works without the live layer.
- **Built (step 10, owner's rules).** `web/src/live.ts` + `web/src/pricing.ts`:
  - *When:* once when a view opens (games without an answer yet this session) and on the "Refresh prices" button.
    No background polling.
  - *Which games:* only games in view and before kickoff (checked again before each request): expanded league
    cards, the open match, the league page's games, or on the Board the first 30 games in published rank order
    (`MAX_GAMES`). One `GET /v1/events/slug/{slug}` per game (`index.json` game `polymarket` = event slug), one
    at a time, ≥ 2 s apart, in a queue cancelled when the view changes.
  - *Fields:* the same ones `polymarket.parse_event` reads (`bestAskQuote`, `bestBidQuote`,
    `marketSides[long=false].quote`, `feeCoefficient`; closed or inactive markets dropped).
  - *What changes:* each Polymarket contract's ask, bid, spread, fee and cost, then each leg's contract
    (cheapest all-in across its equivalent contracts, so a live Polymarket price can beat a snapshot Kalshi price
    or lose to it) and its edges. Ranking, a game's best edge and Featured re-sort on live edges. $p_{\text{adj}}$,
    $p_{\text{raw}}$, class and flags never change. A live chosen ask above `MAX_PRICE` (the same ask test as
    the `over_price` class) keeps the class and adds a "now above max price" tag. A chosen contract that is a
    snapshot more than 30 min older than the game's live fetch gets a "stale price" tag. Live contracts with no
    usable price (6.2) are never chosen; if no contract of a leg is usable live, the leg keeps its snapshot price
    and shows a "no usable live price" tag (like "no live ask"), and is not hidden (owner, 2026-12-10).
  - *Display:* every price reads "live HH:MM" or "snapshot HH:MM"; the leg detail marks each contract. A bar
    shows per-game progress (queued / loading / live / snapshot with the reason).
  - *Errors:* a game is live whole or not at all. A failed request for one game (HTTP error, bad JSON) keeps
    that game on snapshot with the reason, as does a published market missing or closed in the answer. A fetch
    the browser rejects outright (network, CORS) or 3 failed games in a row (`MAX_FAILS`) drop every live price:
    the pill shows "snapshot" and every leg shows its snapshot price until "Refresh prices".
  - *Checked against Python:* `tests/vectors/pricing.json` `legs` cases run `board._contract`, `cheaper`, edge and
    the max-price test in Python, and since 1.2.0 the empty-book rule (`usable` cases); pytest and Vitest both
    assert them. No formula is in TypeScript without a vector.

### 8.4 Deployment, and if the stats source blocks GitHub's servers
- **Pages artifacts, no `gh-pages` branch** (owner, step 7): `actions/upload-pages-artifact` + `actions/deploy-pages`
  (Settings → Pages → Source: GitHub Actions). The site is ~40–60 MB and rebuilt many times a day; artifact deploys
  leave no git history. Nothing on `main` changes on a scheduled run.
- **Local fallback: documented, not built** (owner, step 7; S1 passed, FotMob answers GitHub's runners). If FotMob
  ever blocks GitHub's servers, the steps are in `docs/OPERATIONS.md`; `refresh.py --publish` is a stub pointing there.

### 8.5 Forward-test ledger (step 7.5)
Every published leg is recorded before kickoff and graded after the match, so the model can be judged on outcomes
(and later tuned: $w$, shrinkage, thresholds). `src/sspi/ledger/`; no UI.
- **Version.** `MODEL_VERSION` (semver, `config.py`) is written into `board/index.json` and every ledger snapshot.
  It is bumped on any change to a threshold, `OPP_WEIGHT`, shrinkage, a flag rule or a hit definition, with an entry in
  `docs/CHANGELOG-model.md`. 1.1.0 is the first ledgered version (the 2026-12-09 shrink fix, 7.3); 1.2.0 adds the
  empty-book rule (6.2).
- **Record.** One row per canonical key (6.4), every class (safe, risky, over_price, thin). First sight appends the row
  with `first_seen`; each later run replaces `last_pre_kickoff`. A snapshot's time is the chosen contract's price
  fetch time (the first contract's, when there is no chosen contract); a snapshot at or after kickoff is never recorded and never updates a row, so both freeze at kickoff.
  Fields: key, match id, kickoff (UTC), league and both teams' primary leagues, market family, period, team/player
  FotMob id, line, side, incl-ET rule, label; per snapshot: venue, $p_{\text{adj}}$ and $p_{\text{raw}}$ (full
  precision), the chosen contract's ask, bid and spread (so price rules can be re-applied to past rows; null with
  no chosen contract, as are venue, $c$ and edge), all-in cost $c$, edge, class, flags, time, model version. Nothing else from FotMob.
- **Grade.** From kickoff + `MATCH_DONE_HOURS`, with the board's own hit functions (`markets.hit`,
  `markets.player_value`) on the cached FotMob record (fetched within the run budget if not cached): `hit`, `miss` or
  `void`. Rerun every refresh until kickoff + `GRADE_WINDOW_HOURS` (72), then the row is `final` and never touched
  again. A missing record or field leaves the row ungraded with the reason, and never overwrites an earlier result.
  Cancelled, postponed and abandoned matches have no final record and stay ungraded (venue rules not verified).
- **Voids.** A player leg whose player didn't start (Polymarket: refund) or didn't appear (Kalshi: "active but never
  enters" settles at the last fair price) is `void`. FotMob lists only players who appeared, so a Kalshi player absent
  from the squad is assumed to settle the same way (owner, 2026-12-09).
- **Storage.** Orphan branch `ledger`: `legs/{New York kickoff date}.jsonl` (only changed shards rewritten) and
  `summary.json`. Pushed by `refresh.yml` with `GITHUB_TOKEN` (`contents: write` on the job), inside the `refresh`
  concurrency group. Never on main, never in the Actions cache. A failed push never fails the deploy; the next run
  starts again from the pushed branch (snapshots taken only in the lost run are lost).
- **Stats** (`ledger/stats.py` → `summary.json`, a few lines in the run report). Dedupe on key first, numbers from
  `last_pre_kickoff`. Groups: model version × class × league type (same / cross / player) × market family, plus per
  version: all legs (baseline: buy every leg at its price), $p_{\text{adj}} < 0.2$, player legs, and by class.
  Thin legs (6.3: too few games or no usable price) are left out of all of them and counted as `thin_excluded`.
  Versions recorded before the empty-book rule (1.0.0, 1.1.0) carry `note: "pre-empty-book rule (reference only)"`:
  their baseline includes empty-book prices. Each:
  $n$ and $n_{\text{matches}}$, wins $W$, $\sum c$; $z_{\text{naive}} = (W - \sum c)/\sqrt{\sum c(1-c)}$ (independent
  legs) and $z_{\text{cluster}}$ with the variance $\sum_{\text{match}} (W_m - \sum c_m)^2$; flat yield
  $W/\sum c - 1$ (one contract per leg: stake $c$, payout 1) with a 95 % CI from a bootstrap over **matches**
  (legs of one match are correlated; 2000 resamples, fixed seed); calibration in $p_{\text{adj}}$ bins of 0.05
  (predicted vs actual); mean price move from `first_seen` to `last_pre_kickoff`; voids and ungraded counts.
- **Snapshots only.** Live browser prices (8.3) never feed the ledger: it records only the pipeline's snapshots.

## 9. UI (FotMob style, owner)

**Look:** near-black page, rounded charcoal cards with a large corner radius, white primary and grey
secondary text, pill buttons, green underline on the active tab. Value chips like FotMob ratings:
hit rate green (strong) / orange (borderline); edge chip green ↔ red with the sign always written.
Hit/miss squares like FotMob's W/D/L form pills (green hit, red miss, season break marked).
Head-to-head comparison bars like FotMob "Top stats", each team's chip in its colour. No crests,
logos or photos: team-coloured round badges with abbreviations, player initials.

**Header:** site name, source pills (Polymarket, Kalshi, FotMob: ✓ / snapshot / ✗), "data as of",
disclaimer link.

**Main page**
```
┌ Top leagues ──┐ ┌ ‹  Today ▾  › ─────────────────┐ ┌ Featured ─────────┐
│ Premier League│ │ [Safe] [Risky] [By time] Filter │ │ best safe leg     │
│ Champions Lg  │ ├ Champions League ─────────── ▴ ┤ │ big edge chip     │
│ LaLiga …      │ │ 15:00  Barcelona  v  Man City   │ ├ Combo checker ────┤
│ (major list)  │ │        6 safe legs · best +7    │ │ ticked legs,      │
├ All leagues ▾ ┤ │ 15:00  Aston Villa v PSG …      │ │ P(all), cost      │
│ (others)      │ └─────────────────────────────────┘ └───────────────────┘
```
- Left: major leagues, then "All leagues" dropdown (leagues with legs today).
- Centre: ‹ date › switcher (New York dates), pills Safe / Risky / By time, Filter panel; games grouped
  in collapsible league cards; each game row: kickoff, teams, number of qualifying legs, best edge.
  A **Board** view (toggle) shows all legs of the day in one ranked table (as NBA's board).
- Right: Featured (best safe leg by edge) and the Combo checker.

**Ranked leg table columns:** tick box, rank, leg (team badge or player, market and line), venue,
best ask (live/snapshot), edge chip, hit rate chip ($h/n$; team and opponent for team legs),
$p_{\text{adj}}$, streak, last 10 squares, flag icon, Risky tag. Must fit at 1440 px without
horizontal scrolling. Row click → leg detail. *Step 8 (owner's fit rule): streak left the table (leg detail keeps it)
and the team and opponent hit rates share one chip ("12/20 v 7/20"); no text below 12 px.*

**Main page rules (step 8, owner):** filters only tighten the published thresholds (`index.json` `thresholds`),
each clamped to and labelled with its bound; Safe = class safe, Risky adds class risky, `thin` and `over_price`
are hidden with their count in a footer. Every edge-ranked view ranks cross-league legs (`different_leagues` flag)
and longshots ($p_{\text{adj}}$ < `LOW_P`) below the rest, edges greyed with a reason; a Board banner explains when
more than half the day's legs are cross-league. Featured = best safe leg with edge > 0 and no orange or red flag (so no `different_leagues`, no `big_edge`).
Team badges: one site-wide abbreviation map (`board.abbreviations`: accents, numeric and club-form tokens dropped,
`TEAM_ABBR` overrides, clashes moved to the next candidate) and team colours from `index.json`, else a hash hue
(the away hue is turned when a game's two hues are within 30°).

**Match page** (header: teams, kickoff, competition) with tabs:
- **Legs:** ranked legs for the match.
- **Form:** each team's last-20 hit/miss squares per market type.
- **Lineup:** pitch view of predicted (labelled) or confirmed starters; each player with a market
  carries a hit-rate chip where FotMob shows a rating; players without a market greyed.
- **Stats:** comparison bars (scored 1+, conceded 1+, over 2.5, BTTS, corners, first to score).
- **H2H:** the teams' recent meetings as results only.

**Leg detail** (side panel or page): every equivalent contract's price block (venue, side, ask, bid,
spread, fee, cost; the chosen one marked), $p_{\text{raw}}$, $p_{\text{adj}}$ with its team and
opponent components, edges, the window as a game-by-game list (date, opponent, H/A, competition,
value vs line) for the team and for the opponent mirror, split by competition and home/away, flags
explained in plain words with their numbers, the market's rules text.

*Step 9 (owner):* a game row's best edge uses Featured's flag rule (first ranked leg without an orange or red flag;
if none, the top-ranked edge greyed with its flag dot). Board and Featured clicks open the leg detail. Match file adds
the value compared with the line for every window, the blend's shrunk parts (`components`) and `h2h`.

**League page:** grid of cards like FotMob's team-stats grid, one per market type ("Team scores 1+",
"Over 1.5 goals", "BTTS", "Over 8.5 corners"…), each listing the top teams by hit rate; standings with
form pills.

**Skipped tab:** markets not shown, grouped by reason (no stats match: team / player, ambiguous match, ambiguous
player name, not a game, league not mapped, stats source lacks this league, opponent mirror unavailable,
not a threshold market, obscure league below 90%/10 games, no ask, stats source lacks
corners/player stats for this league, history loading, settles including extra time; history can't price
it, unsupported line (push possible), no past matches), with counts.

## 10. Combo checker (port of NBA v1.3 checker, Claude's call to include; rebuilt to the owner's brief in step 11)
A calculator, not a recommendation: no fair multiplier, no EV against a quoted multiplier, no sizing advice. The
disclaimer stays visible in the panel.
- **Inputs:** legs ticked on any table, keyed by canonical outcome key (6.4), at their current price as on the board
  (live or snapshot). Ticks live in the URL hash (`combo=key1,key2`, keys URI-encoded, on any route), so a combo
  survives reload and can be shared. Opening another combo link in the same tab (pasted, or back/forward) replaces
  the ticks; in-app links keep them (step 12). A key whose game is no longer in `index.json`, has kicked off (checked
  at each kickoff of a ticked game and when the tab shows again, without a reload; step 12), or is missing from its
  day file is dropped with a note; a key whose day file failed to load stays with the error. Day files of other dates
  load for their ticked legs.
- **Live prices:** games of ticked legs that haven't kicked off join the live queue after the view's games (same
  rules as 8.3, deduplicated). Each combo leg shows its price time, "live HH:MM" or "snapshot HH:MM".
- **Same match:** two or more ticked legs from one match → nothing is computed: "legs from the same match are
  correlated; combined probability not computed", naming the match.
- **Different matches only** (`analytics.combo`, mirrored in `pricing.ts`, vectors in `tests/vectors/pricing.json`),
  each leg at its chosen contract:
  - $P(\text{all}) = \prod p_{\text{adj}}$, labelled "assumes independent matches".
  - Parlay price $= \prod c$: the price of the equivalent parlay, stake rolled from each leg to the next; only
    executable when legs settle one after another. Combined edge $= P(\text{all}) - \prod c$.
  - Fee compounding: $\prod c$ vs $\prod a$ (no fees) vs $\prod (a - \text{spread}/2)$ (midpoint of the side bought;
    for a NO leg $= 1 - (\text{YES ask} + \text{YES bid})/2$; none when a leg has no bid). Live repricing takes the
    spread from the live book, never the snapshot's.
- **Warnings:** each leg shows its tags (cross-league, longshot, no live ask, stale, above max, risky); the header
  shows the worst in that order. Any cross-league or longshot leg labels P(all) "not comparable" and greys the edge.
  Any no-live-ask leg: "the price uses a snapshot price … may not be available now".
- **Layout:** home right column at ≥ 900 px; below 900 px, and on other pages, a "Combo n" button opening a bottom
  sheet.
- No tracker, no log, no settlement in the checker UI in v1 (the model-level forward-test ledger is 8.5).

## 11. Spike first (throwaway, before any app code)
A scratch repo or `scripts/spike/` with a tiny workflow and a static test page. Each item records
pass/fail and evidence in `docs/DATA_SOURCES.md`.

| # | Check | Decides |
|---|---|---|
| S1 | FotMob match-detail and team-fixtures calls from a **GitHub Actions runner** (status codes, any token/header FotMob requires) | 8.2 vs 8.4 |
| S2 | Same for SofaScore | whether the fallback source is built |
| S3 | Polymarket US gateway from a **browser on another origin** (CORS) | B vs A for Polymarket |
| S4 | Kalshi public API from a browser (CORS) | B vs A for Kalshi |
| S5 | Reliable list of Polymarket US soccer league codes, and which have games and player props | discovery |
| S6 | Efficient listing of open Kalshi soccer markets; rules of player markets (no-start, sub appearances, extra time, own goals) | discovery; 7.1 player window |
| S7 | FotMob fields per league: HT score, corners, starters, player shots/SOT/assists/saves, competition coverage below the major leagues | hit definitions; Skipped reasons |
| S8 | Soccer `feeCoefficient` on Polymarket US, Kalshi soccer fee multipliers, Polymarket `bestAskQuote` on soccer, how to read the **NO** side's best ask on Polymarket US, and which equivalent contracts (6.4) actually coexist on each venue | cost formula inputs; 6.4 |

If S1 and S2 both fail from GitHub's servers, the site still ships via 8.4.

**Results (2026-12-09, `docs/DATA_SOURCES.md`):** S1 pass (FotMob public pages from a runner), S2 fail
(SofaScore 403, not built), S3 pass, S4 fail (Kalshi CORS, snapshot only), S5 pass (soccer tag
discovery), S6 pass (rules from settled markets; open props list on match day), S7 pass via public pages
(coverage varies), S8 pass (θ 0.11, M 1, NO ask fields, settlement periods).

## 12. Repo and stack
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
    config.py               every threshold and list named in this doc
    models.py               pydantic models
    ledger/                 forward-test ledger: record, grade, stats.py (8.5)
  web/src/                  App, main page, match page, league page, leg detail, skipped, checker,
                            pricing.ts (live layer only)
  config/aliases.yaml       name overrides
  tests/                    pytest + synthetic fixtures; tests/vectors/pricing.json
  docs/SPEC.md              this document, kept current
  docs/DATA_SOURCES.md      verified facts and spike results
  ```
- `.gitignore`: `.env`, `data/`, `site/data/` on main, `tests/fixtures/real/` (real samples stay local).
- Every formula in `analytics.py`, every hit function and opponent mirror in `markets.py`, and the
  dedupe in `matching.py` gets a unit test with numbers worked out by hand (as NBA).

## 13. Approaches considered
- **A. Scheduled snapshot + static site.** Simplest, fully free; prices up to ~15–30 min old, which
  hurts player props around lineup announcements. Kept as the automatic fallback.
- **B. Snapshot for stats + live prices in the browser.** Chosen (owner): live asks on page load
  without a server; one small formula file in TypeScript. Polymarket only: Kalshi blocks CORS (S4).
- **C. Free always-on server (FastAPI on a free host).** Rejected: cold starts, changing free-tier
  terms, more moving parts, same scraping-block risk.
- **Probability model:** team-only history (as NBA) rejected for team legs because of adverse
  selection against the market's opponent pricing; shrinking toward the market-implied price was the
  alternative considered. Chosen: weighted average of team and opponent-mirror shrunk rates (7.3).
- Data sources rejected: Statz (no redistribution; FotMob covers it), football-data.org (scores only,
  no lineups/corners), API-Football Pro ($16/month; the owner wants it free), PitchAPI (unclear data
  provenance).

## 14. Decisions
**Owner's:** safe legs first with a Risky toggle; hit rates instead of required streaks; completely
free; public repo and public website that redeploys on push; FotMob despite its terms (the SofaScore
fallback was dropped after S2); Kalshi as a full venue despite its member agreement; every league where viable props
exist; major leagues show all filtered legs, obscure leagues need ≥ 90% (≥ 10 games); the major
league list in 6.1; architecture B with fallback A; FotMob-style design without crests or photos;
mixed competitions for hit rates; accepted the 2026-12-08 review (opponent-adjusted $p$, NO-side
price rule, dedupe, cache keys, single-commit `gh-pages` (replaced in step 7 by Pages artifacts, 8.4)). Step 6: competition strength is a known v1 limit, guarded by the different-leagues flag
and risky cap (7.3), a big-edge flag (7.5), `opp_disagree` at ≥ 30 points; backtest against settled markets is the v2
fix. After the spike (2026-12-09): FotMob public
pages only, never a forged API signature; SofaScore dropped (S2 failed); NO price = the venue's NO ask
field; Polymarket and Kalshi player markets are never merged; cross-venue dedupe only where contracts
settle on the same outcome for that match (rules text plus match format, so corners and first-to-score
merge in matches that can't go to extra time); Polymarket discovery via the soccer tag; Kalshi corners and first-to-score legs in
knockout ties go to Skipped (step 3: only the sides extra time can hurt; the sides it can only help are computed
incl. extra time, 7.2). Step 3: FotMob history from the
current season only plus cached older records; complete = all reachable fetched; <48 h records refetched with
leftover budget; budget priority major leagues then soonest kickoff. Step 5: venue league → FotMob league map (no FotMob
date page); matching rules in 6.5 (one equal name by position; venue pairing needs the same FotMob league or both
names; qualifiers never dropped).

**Claude's calls (check these):** 20-match / 20-start (Polymarket) / 20-appearance (Kalshi) windows; pooled two-team samples for match
markets; `SAFE_P_MIN` 0.75, `MIN_HIT_RATE` 0.80, `MIN_GAMES` 8; `WIDE_SPREAD` 0.05; flags in 7.5 and
their thresholds incl. `OPP_DISAGREE` 0.30; `OPP_WEIGHT` 0.5; extending the opponent mirror from
team-goal legs to winner, spread and first-to-score legs; Skipping team legs with no opponent
mirror; 20-minute schedule (owner, step 7) and the 36-hour early skip; 1 request/s to stats sources; including the
combo checker; repo name; leaving Statz out; including NO sides (6.4); `KICKOFF_TOL` 15 min; merging a
Polymarket and a Kalshi game that each match the same fixture; the can-go-to-extra-time signals and their precedence
(7.2).

## 15. Suggested build order (for the step-by-step guide)
0. Repo, `CLAUDE.md` (section 3 + stack), `docs/SPEC.md` (this file), uv + web scaffolding.
1. Spike S1–S8 → `docs/DATA_SOURCES.md`. Revise this doc where facts differ. (Done 2026-12-09.)
2. Venue clients and discovery (Polymarket, Kalshi) with synthetic fixtures.
3. FotMob client, cache, models (done 2026-12-09; extra time separable, rule revised in 7.2). Check: for one past match that went to extra time, record in
   `docs/DATA_SOURCES.md` whether FotMob's full-game corner count includes extra-time corners and whether
   they can be separated (an extra-time period or per-event corner times). If they can, revisit the
   knockout-tie Skipped rule in 7.2.
4. `markets.py` hit functions and opponent mirrors, and `analytics.py` (hand-worked tests). (Done 2026-12-09.)
5. Matching (venues ↔ venues ↔ stats), canonical outcome keys and dedupe, and Skipped reasons. (Done 2026-12-09:
   no FotMob date page, league map chosen; 6.5.)
6. `board.py` + `refresh.py` writing the JSON files; run locally end to end. (Done 2026-12-09: `flags.py` too; local
   runs limited to EPL + UCL with `--leagues`, the full major-league fill runs on GitHub in step 7.)
7. `refresh.yml` + Pages deploy; first public deploy with snapshot prices (this is architecture A). (Built 2026-12-09:
   Pages artifacts instead of `gh-pages`, every 20 min, early skip keeps filling incomplete histories; 8.2, 8.4.)
7.5. Forward-test ledger (8.5): `MODEL_VERSION` + `docs/CHANGELOG-model.md`, record/freeze, grade, stats, orphan
   `ledger` branch pushed from `refresh.yml`. No UI. (Built 2026-12-09.)
8. UI: main page and board table. (Built 2026-12-09: table virtualized, 1440 px checked with Playwright.)
9. UI: match page, leg detail, league page, Skipped tab. (Built 2026-12-09: hash routes `#/match/{id}[?tab=…][&leg={key}]`,
   `#/league/{id}[?date=]`, `#/skipped`; match files load only when a match or leg opens. Lineup tab deferred (needs new
   FotMob fetching); league page shows the date's game cards only (no standings, no market cards yet); H2H covers
   meetings within the two published last-20 windows. Checked at 1440 and 390 px with Playwright.)
10. Live price layer (`pricing.ts` + shared vectors), Polymarket only (S3 passed, S4 failed). (Built 2026-12-09:
   8.3; per-game errors keep only that game on snapshot, a rejected fetch or 3 failures in a row reverts all;
   "stale price" tag; Board capped at 30 games; checked at 1440 px with one real live fetch.)
11. Combo checker. (Built 2026-12-09: section 10 rewritten to the owner's brief: hash-persisted ticks, same-match
   refusal, no fair multiplier, fee compounding; combo games join the live queue; checked at 1440 and 390 px.)
12. Audit against this doc; screenshot check at 1440 px. (Done 2026-12-10: null `best`/edges typed in the web app;
   ruff pinned and, with tsc and oxlint, run in CI; favicon 404 removed; pasted combo links replace the ticks and a
   ticked leg drops out at kickoff without a reload; index loading/error states on every route; day file fetched once;
   league cards no longer published; the undecided-equivalence flag dropped from 7.5. Tests added for the over_price
   boundary, extra-time own goals and the Kalshi own-goal flag. Checked at 1440 and 390 px with Playwright on live
   data, incl. a 30-game live queue. No model change.)
