# Design — Soccer Safe Parlay Indicator v1

Sibling of the NBA and NFL Safe Parlay Indicators (`safe-parlay-indicator`,
`nfl-safe-parlay-indicator`). Unless this document changes it, a rule, formula or
convention works exactly as in the NBA app (`docs/SPEC.md`, `CLAUDE.md`, `src/spi/analytics.py`).

Facts are tagged **[verified 2026-12-08]** with how they were checked, or **[unverified]** when the
spike (section 11) must confirm them. Decisions are marked **(owner)** when the owner made them and
**(Claude's call)** when they were filled in during design and are open to correction.

Revision 2026-12-08 (review, all accepted by the owner): opponent-adjusted probability (7.3), price rule
covers NO sides (3), cross-contract dedupe (6.4), Actions-cache keys (5, 8.2), single-commit
`gh-pages` deploys (8.4), section reference fix (2).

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
  cheaper all-in price. Kalshi is the only venue for some player props (shots, assists, saves).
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
- The site republishing FotMob/SofaScore's database (raw match data, lineups, stat tables) instead of
  conclusions (section 3).

## 3. Hard rules (go into the new repo's CLAUDE.md)

- **No combo builder.** Ranked single legs only, plus a pre-bet checker for legs the user ticks.
- **Read-only.** Public market-data endpoints only. Never place, cancel or sign orders.
- **Never fake data.** A failed source shows an error pill and its rows are left out or marked.
  No fallback to sample, cached-from-yesterday or made-up numbers on the live site.
  Tests use synthetic fixtures only.
- **Price = best ask of the side being bought** (YES ask for a YES leg, NO ask for a NO leg; what it
  costs to buy), never mid, last trade, or 1 − the other side's bid. Show the spread.
- **One leg per outcome.** Equivalent contracts (e.g. "Under 2.5" and NO on "Over 2.5") are merged
  into one leg priced at the cheapest all-in cost among them (section 6.4).
- **Exact matching across venues and to stats** (game, team, player, market, line). Names may be
  normalized (accents, "FC", "CF", punctuation, case) but never fuzzy-matched. Ambiguous = no match.
- **All formulas live in the Python package**, with one exception: `web/src/pricing.ts` mirrors
  fee, cost, edge and "cheaper" for the live price layer, tested against shared vectors (section 7.4).
  Filters in the browser only hide/show published legs; they never compute probabilities.
- **Publish conclusions, not source databases.** Published JSON holds legs, hit rates, hit/miss
  squares and flags, not raw FotMob/SofaScore responses, lineups tables or stat dumps. Raw responses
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
  `ucl-ast-psg-2026-12-08`; ET game date) [verified 2026-12-08].
- Sports codes: `GET /v1/sports` lists 462 codes with no sport-type field. Confirmed soccer: `epl`,
  `ucl`. Probable soccer: `lal`, `bun`, `sea`, `mls`, `lmx`, `intf`, `fwc` [unverified]. Discovery
  must find soccer leagues reliably (spike S5).
- Soccer market types seen [verified 2026-12-08, Man City–Chelsea 91 markets 4 days out; Aston
  Villa–PSG 124 markets on match day]:
  `soccer_team_full_time_winner`, `soccer_team_first_half_winner`, `soccer_team_second_half_winner`,
  `soccer_team_full_game_spread`, `soccer_team_first_half_spread`, `soccer_team_second_half_spread`,
  `soccer_team_full_game_total`, `soccer_team_first_half_total`, `soccer_team_second_half_total`,
  `soccer_team_total_goals`, `soccer_team_total_goals_first_half`, `soccer_game_btts`,
  `soccer_game_first_half_btts`, `soccer_game_second_half_btts`, `soccer_game_total_corners`,
  `soccer_game_first_team_to_score` (+ first/second-half versions), `soccer_game_exact_score`,
  `soccer_game_first_half_exact_score`, `soccer_player_goals`.
- **Player goal props appear on match day only:** lines 1+, 2+, 3+ (21/7/5 markets on Villa–PSG),
  created 08:00 UTC for a 20:00 UTC kickoff. None on a game 4 days out [verified 2026-12-08].
- **Rules text (quote per market, parse `description`, show in the leg detail):**
  - Player goals: "If the listed player does not start the match, the market will settle to the last
    fair market price." "Extra time is included if played. Penalty shootouts are not included."
    "Own goals do not count." "Stat corrections enforced after settlement will not count."
    Postponed beyond 48 h → last fair market price [verified 2026-12-08].
  - Team goals and corners count "90 minutes plus stoppage time"; corners are "corners taken - not
    corners awarded" [verified 2026-12-08].
- Price: market `bestAskQuote.value` = YES best ask; `bestBidQuote.value` = best bid (may be
  absent). The Yes side's `price` is the bid, never used as a price (NFL spec) [verified for NFL
  2026-12-05; soccer assumed same, confirm in S8].
- Fee: θ·p·(1−p), θ = `feeCoefficient` (0.11 on NFL markets, the owner's Tier 1) [soccer value
  unverified, S8].
- Rate limit: about one call per 2 s sustained, 429 with `Retry-After: 10` (measured 2026-12-05).

### 4.2 Kalshi (public API, no key)
- `https://api.elections.kalshi.com/trade-api/v2/series?category=Sports` lists **1,621 soccer
  series** [verified 2026-12-08], covering leagues down to the Bolivian Premier Division and the Faroe
  Islands Cup, and match markets (winner, spreads, totals, team totals, BTTS, halves, corners, to
  advance).
- Player-prop series found [verified 2026-12-08 as series definitions; open markets unverified]:

  | League | Series |
  |---|---|
  | Champions League | `KXUCLGOAL` goalscorer, `KXUCLFIRSTGOAL`, `KXUCLAST` assists, `KXUCLSOA` score or assist, `KXUCLSHOT` shots, `KXUCLSOT` shots on target, `KXUCLSAVE` goalkeeper saves |
  | Premier League | `KXEPLGOAL`, `KXEPLFIRSTGOAL`, `KXEPLAST`, `KXEPLSOA` |
  | La Liga, Bundesliga, Serie A, Ligue 1 | `KXLALIGAGOAL`, `KXBUNDESLIGAGOAL`, `KXSERIEAGOAL`, `KXLIGUE1GOAL` |

- Fee: 0.07·M·p·(1−p), M = the series fee multiplier (NBA app `kalshi_fee`) [soccer M unverified, S8].
- Rules for "did not play / did not start", extra time and own goals on Kalshi player markets:
  [unverified, S6]. Parse each market's rules and show them; never assume they match Polymarket's.
- Efficient discovery of *open* soccer markets across 1,621 series: [unverified, S6].
- First goalscorer, exact score and player-of-the-year style markets are not threshold markets:
  they go to Skipped with the reason.
- The owner accepts that publishing Kalshi data conflicts with Kalshi's member Developer Agreement and
  risks his Kalshi account (owner).

## 5. Stats source

- **Primary: FotMob's unofficial API**, called directly by a thin client in
  `src/sspi/sources/fotmob.py` (not the `fotmob-api` wrapper: 7 stars, docs unfinished). FotMob
  shows per match: full-time and half-time score, goal events with minute, scorer and assister,
  confirmed lineups with starters and substitution minutes, team and player stats incl. shots, shots
  on target, corners, saves, xG [visible on fotmob.com 2026-12-08; API fields and endpoints
  unverified, S1/S7].
- **Fallback: SofaScore's unofficial API**, same interface (`sources/sofascore.py`), used only for
  matches FotMob doesn't cover. Built only if the spike shows it's needed and reachable.
- The owner accepts that both sites' terms forbid automated retrieval and redistribution (FotMob terms,
  updated 2026-10-22, quoted in the brainstorm) (owner). Mitigations are design rules: publish
  conclusions only (section 3), fetch gently, cache finished matches.
- **Fetching:**
  - Each team's recent competitive matches (friendlies excluded) across competitions and seasons.
  - One match-detail call per finished match, kept in a **long-lived cache** (a finished match
    doesn't change after ~48 h). The cache lives in GitHub's Actions cache (private to the repo, not
    published). Actions-cache behaviour the code must respect: an entry not read for 7 days is
    evicted; each repo has a 10 GB cap; a key can't be overwritten. So each run **saves under a new
    key** (`fotmob-${{ github.run_id }}`) and **restores with `restore-keys: fotmob-`** (newest
    match). The 15-minute schedule keeps it warm; after a long pause the cache may be gone, and the
    pipeline must then refetch gently (rate limit below) rather than fail.
  - Upcoming-match lineups: predicted and confirmed are kept apart; hit rates never use predicted
    lineups.
  - At most 1 request per second to each stats source (Claude's call).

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
- **Stats must exist.** A leg whose team/player can't be matched to the stats source, or whose
  league the stats source doesn't cover, goes to **Skipped** with the reason (as NBA's Skipped tab).
- **Max price** 0.95 on the cheapest contract's ask (as NBA, editable).

### 6.3 Safe vs risky (Claude's call on the numbers)
- **Safe** (default board): $p_{\text{adj}} \ge 0.75$ (`SAFE_P_MIN`) and raw hit rate ≥ 0.80
  (`MIN_HIT_RATE`) over ≥ 8 games (`MIN_GAMES`). Major leagues only use these; obscure leagues use 6.1.
- **Risky** (toggle, default off): major-league legs, team or player, that fail `SAFE_P_MIN` or
  `MIN_HIT_RATE` but have ≥ 8 games. Player legs use the same safe rule as team legs; most anytime
  scorer legs will land in Risky on their numbers. Each risky row carries a "Risky" tag and a
  different row tint.
- All thresholds are editable in a collapsible Filters panel; changing them only hides/shows legs.
  So `board.json` contains every leg that passes 6.1–6.2 **plus** every risky candidate, each with
  its numbers, and the browser filters them.

### 6.4 Both sides of a market (Claude's call, accepted by the owner)
A YES-only board misses many of soccer's safest legs: "Under 4.5 goals", "Chelsea won't win",
"Not both teams to score" are the **NO** side of a listed market. v1 includes the NO side of every
threshold market whose venue sells NO at its own ask (Kalshi `no_ask`; Polymarket US NO side
[unverified, S8]). The hit definition is the inverse of 7.2, the price is the NO ask, and the leg is
labelled in plain words ("Under 4.5 goals", "Chelsea not to win"). Player props stay YES-only
("won't score" is not a parlay leg the owner asked for).

**Dedupe (one leg per outcome).** Different contracts can pay on the same outcome, on one venue or
across venues:
- "Under 2.5" listed as its own market ≡ NO on "Over 2.5".
- NO on "X to win" ≡ "X not to win" ≡ YES on "Draw or Y" (double chance), where listed.
- A spread's NO side ≡ the other team's opposite-line spread YES (e.g. NO on "Chelsea −1.5" ≡
  "Man City +1.5"), when periods and lines match exactly.

Each outcome gets a canonical key `(game, period, outcome type, team or none, line, direction)`.
All contracts with the same key become one leg; its price is the **cheapest all-in cost** among them
(7.3 `cheaper()` extended to n contracts), and the leg detail lists every equivalent contract with
its venue, side and ask. Equivalence is decided only from parsed market type, period, team and
line, never from titles alone. A contract whose equivalence can't be decided stays a separate leg
and gets a grey flag.

## 7. Metrics

### 7.1 Window (Claude's call)
- **Team legs:** the team's last **20** competitive matches, all competitions mixed (the owner agreed to
  the mixed default), across seasons. The leg detail shows the split by competition and home/away.
- **Player legs:** the player's last **20 starts** for his current club. Only starts count, because a
  Polymarket player-goal market refunds at last fair price when the player doesn't start. For a Kalshi
  market whose rules count substitute appearances, the window becomes appearances (S6 decides).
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
| Total corners over $X.5$ | regulation corners taken ≥ $X+1$ | both teams, pooled | — (pooled) |
| Player goals $N$+ (Polymarket) | goals in that start ≥ $N$, **extra time included**, own goals excluded | that player's starts | — |
| Player assists / shots / SOT / saves / score-or-assist (Kalshi) | stat in that match ≥ line, per the market's rules | that player (S6) | — |

- **Pooled** (Claude's call): the home team's last 20 and the away team's last 20 combined, a match
  between the two counted once. Both teams' separate hit rates are shown side by side (FotMob-style
  comparison bar). Pooled legs already blend both sides, so they take no opponent mirror.
- **Opponent mirror:** the same event seen from the opponent's matches (e.g. "Chelsea concede 1+ in
  15/20"). For "that team" legs it is **part of $p$** (7.3), not display-only.
- NO-side legs (6.4) invert both the team's hit definition and the opponent mirror.
- Knockout matches: regulation score only. Extra time never counts for team markets.
- A match missing the needed field (e.g. corners) is dropped from that leg's window, never counted as
  0. The detail shows "n matches missing corners".

### 7.3 Probability and edge (as NBA, with soccer inputs)
**Shrinkage** (as NBA). With $h$ hits in $n$ matches, prior mean $m = 0.80$ and prior weight
$k = 10$ (`PRIOR_MEAN`, `PRIOR_WEIGHT`):

\[ s(h, n) = \frac{h + k\,m'}{n + k}, \qquad m' = \min\!\left(m, \tfrac{h}{n}\right) \]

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
  $p_{\text{raw}} = h/n$ on the pooled sample. **Player legs:** $s(h, n)$ on the player's window.
- The leg detail shows both components (team and opponent, shrunk and raw) so the blend is visible.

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
`web/src/pricing.ts` implements only fee, cost, edge and cheaper. A shared file
`tests/vectors/pricing.json` (inputs and expected outputs generated by the Python functions) is
checked by both `pytest` and the frontend test runner, so the two can't drift.

### 7.5 Flags (display only; never change $p$ or ranking)
One flag icon per leg, coloured by its most serious flag (as NBA):
- **Red:** player not in the confirmed XI, or listed injured or suspended.
- **Orange:** lineups not confirmed yet (player legs), or the team's and opponent's raw rates
  disagree by > 30 points (`OPP_DISAGREE = 0.30`, Claude's call): the blend is hiding a conflict.
- **Yellow:** fixture congestion (team played ≤ 3 days ago), wide spread, or small sample (n < 10).
- **Grey:** home/away split differs by > 20 points, an equivalence that couldn't be decided (6.4),
  or a flag that couldn't be computed.

## 8. Architecture: B with fallback A (owner)

### 8.1 Pieces
```
GitHub repo (public)
├── src/sspi/            Python: sources, discovery, matching, analytics, board assembly
├── web/                 React + Vite + TypeScript + Tailwind static site
└── .github/workflows/
    ├── refresh.yml      schedule (every 15 min) + push to main + manual
    └── ci.yml           pytest + frontend tests on pull requests
```

### 8.2 refresh.yml (one job, `concurrency: refresh`, 30-min timeout)
1. **Discover** open soccer games and markets on Polymarket US and Kalshi for the next 7 days
   (New York dates). Gateway calls spaced ≥ 2 s (`GATEWAY_MIN_INTERVAL`), honour `Retry-After`.
2. **Match** markets across venues and to stats-source teams/players (exact, normalized), then
   **dedupe** equivalent contracts (6.4). A hand-editable `config/aliases.yaml` overrides names that
   differ.
3. **Fetch history** from FotMob: restore the cache with `restore-keys: fotmob-`, fetch only finished
   matches not in it, save under `fotmob-${{ github.run_id }}` (section 5). An empty cache is normal
   after a long pause.
4. **Compute** hit rates, $p_{\text{adj}}$ (opponent-adjusted, 7.3), snapshot edges, flags.
5. **Write** `site/data/board.json` (games, legs, snapshot prices with timestamp, sources status),
   `site/data/match/{id}.json` (per-match legs, form squares, comparison bars),
   `site/data/league/{id}.json` (league cards), `site/data/skipped.json`.
6. **Build** the web app and **deploy** to the `gh-pages` branch (8.4).
- Skips steps 3–6 early when no game kicks off in the next 36 h and nothing changed (Claude's call).
- No secrets beyond the built-in `GITHUB_TOKEN` (all sources are keyless).
- Known GitHub behaviour: scheduled runs can start minutes late; scheduled workflows in public repos
  are disabled after 60 days without repository activity [GitHub docs; check during setup].

### 8.3 Live price layer (B)
- On page open, every leg shows its snapshot price stamped "as of HH:MM".
- The browser then refreshes prices **for the games in view**: one Polymarket event call per game
  (≥ 2 s apart) and Kalshi market calls by event, then recomputes cost, edge and cheaper with
  `pricing.ts` across each leg's equivalent contracts. Updated legs show "live". Progress shown per
  game, as NFL's progressive load.
- Ranking re-sorts after live prices land; $p_{\text{adj}}$ never changes in the browser.
- **Fallback A:** if a venue refuses browser requests (CORS) or errors, that venue's pill shows
  "snapshot" and its legs keep snapshot prices. The site works without the live layer.

### 8.4 Deployment, and if the stats source blocks GitHub's servers
- Both paths publish to a **`gh-pages` branch as a single orphan commit, force-pushed each deploy**,
  so the branch stays one commit deep instead of growing ~100 JSON commits a day. Pages serves from
  that branch. Nothing on `main` changes on a scheduled run.
- If FotMob blocks GitHub's servers, run the same pipeline locally:
  `uv run python -m sspi.refresh --publish` builds the site and force-pushes the same single commit
  to `gh-pages`. The site then updates only when the owner's computer runs it.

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
├ All leagues ▾ ┤ │ 15:00  Aston Villa v PSG …      │ │ P(all), fair ×    │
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
horizontal scrolling. Row click → leg detail.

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

**League page:** grid of cards like FotMob's team-stats grid, one per market type ("Team scores 1+",
"Over 1.5 goals", "BTTS", "Over 8.5 corners"…), each listing the top teams by hit rate; standings with
form pills.

**Skipped tab:** markets not shown, grouped by reason (no stats match, opponent mirror unavailable,
not a threshold market, obscure league below 90%/10 games, no ask, ambiguous name), with counts.

## 10. Combo checker (port of NBA v1.3 checker, Claude's call to include)
- Tick legs on any table; ticks live in memory only (cleared on reload), keyed by canonical outcome
  key (6.4).
- Shows $P(\text{all}) = \prod p_{\text{adj}}$, fair multiplier $1/\prod p_{\text{adj}}$, and with an
  entered quoted multiplier, EV per \$1 $= \prod p_{\text{adj}} \times \text{multiplier} - 1$.
- **Same-match legs are marked rough (≈)** with a note: soccer legs in one match are strongly linked
  (BTTS and over 2.5; a team's win and its team total).
- Implied combo price per venue (product of all-in prices) only when every leg has a price there.
- No tracker, no log, no settlement in v1.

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
    sources/sofascore.py    fallback, same interface (only if S2 says build it)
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
  without a server; depends on CORS (S3, S4); one small formula file in TypeScript.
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
free; public repo and public website that redeploys on push; FotMob (and SofaScore fallback) despite
their terms; Kalshi as a full venue despite its member agreement; every league where viable props
exist; major leagues show all filtered legs, obscure leagues need ≥ 90% (≥ 10 games); the major
league list in 6.1; architecture B with fallback A; FotMob-style design without crests or photos;
mixed competitions for hit rates; accepted the 2026-12-08 review (opponent-adjusted $p$, NO-side
price rule, dedupe, cache keys, single-commit `gh-pages`).

**Claude's calls (check these):** 20-match / 20-start window; pooled two-team samples for match
markets; `SAFE_P_MIN` 0.75, `MIN_HIT_RATE` 0.80, `MIN_GAMES` 8; `WIDE_SPREAD` 0.05; flags in 7.5 and
their thresholds incl. `OPP_DISAGREE` 0.30; `OPP_WEIGHT` 0.5; extending the opponent mirror from
team-goal legs to winner, spread and first-to-score legs; Skipping team legs with no opponent
mirror; 15-minute schedule and the 36-hour early skip; 1 request/s to stats sources; including the
combo checker; repo name; leaving Statz out; including NO sides (6.4).

## 15. Suggested build order (for the step-by-step guide)
0. Repo, `CLAUDE.md` (section 3 + stack), `docs/SPEC.md` (this file), uv + web scaffolding.
1. Spike S1–S8 → `docs/DATA_SOURCES.md`. Revise this doc where facts differ.
2. Venue clients and discovery (Polymarket, Kalshi) with synthetic fixtures.
3. FotMob client, cache, models.
4. `markets.py` hit functions and opponent mirrors, and `analytics.py` (hand-worked tests).
5. Matching (venues ↔ venues ↔ stats), canonical outcome keys and dedupe, and Skipped reasons.
6. `board.py` + `refresh.py` writing the JSON files; run locally end to end.
7. `refresh.yml` + `gh-pages` deploy; first public deploy with snapshot prices (this is architecture A).
8. UI: main page and board table.
9. UI: match page, leg detail, league page, Skipped tab.
10. Live price layer (`pricing.ts` + shared vectors), if S3/S4 passed.
11. Combo checker.
12. Audit against this doc; screenshot check at 1440 px.
