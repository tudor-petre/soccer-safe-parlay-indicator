# Data sources: verified facts and spike results

Spike for SPEC §11, run 2026-12-08 (evening ET; about 23:30–00:30 UTC into 2026-12-09) from a residential
connection unless noted. Scripts: `scripts/spike/` (throwaway). Raw responses saved only to
`tests/fixtures/real/` (gitignored). Common request headers: `User-Agent: Mozilla/5.0 (spike; research
script)`; httpx defaults otherwise. Spacing: ≥ 2 s between Polymarket gateway calls, ≥ 1 s between other calls
to the same host; `Retry-After` honoured (no 429 seen).

| # | Result | One line |
|---|---|---|
| S1 | **PASS** | FotMob public pages 200 from a GitHub Actions runner (API unsigned 401, as locally) |
| S2 | **FAIL** | SofaScore API 403 locally and from the runner: fallback source not built |
| S3 | **PASS** | Polymarket US gateway: `Access-Control-Allow-Origin: *`, browser fetch OK |
| S4 | **FAIL** for a public site | Kalshi allow-lists origins: localhost:3000/8080 OK, `*.github.io` 403 |
| S5 | **PASS** | `/v2/tags/soccer/events` (6 paged calls) returns every upcoming soccer game; `/v2/sports` lists the 161 codes |
| S6 | **PASS** (rules) / **PARTIAL** (open props) | one paged `/events?status=open` pass; no player props open at probe time |
| S7 | **PASS** via public pages; **FAIL** for the JSON API without a signature | details below |
| S8 | **PASS** | θ = 0.11 everywhere; Kalshi M = 1; NO ask = 1 − YES bid on both venues |
| S8b | **PASS** | settlement periods compared per market family (below); corners and first-to-score differ across venues |

---

## S3/S4 — CORS (`scripts/spike/cors.py`, `scripts/spike/cors.html`)

**Header probe.** `GET` with `Origin: <o>` and `OPTIONS` with `Origin: <o>`,
`Access-Control-Request-Method: GET`, `Access-Control-Request-Headers: content-type`.

- Polymarket US: `GET https://gateway.polymarket.us/v1/events/slug/ucl-ars-rma-2026-12-09`
  - Every origin tried (`https://example.com`, `https://example.github.io`, `http://localhost:3000`,
    `http://localhost:8080`): GET 200 with `access-control-allow-origin: *`,
    `access-control-allow-credentials: true`, `vary: Origin,Accept-Encoding`; OPTIONS 204 with
    `access-control-allow-methods: GET`, `access-control-allow-headers: content-type`.
- Kalshi: `GET https://api.elections.kalshi.com/trade-api/v2/markets?limit=1&status=open`
  - No `Origin`: 200.
  - `https://kalshi.com`, `http://localhost:3000`, `http://localhost:8080`: 200, origin echoed in
    `access-control-allow-origin`, `access-control-allow-credentials: true`, `access-control-expose-headers:
    X-Csrf-Token,X-Retry-After,X-Ratelimit-*`; OPTIONS 204.
  - `https://example.com`, `https://example.github.io`, `https://example.vercel.app`,
    `http://127.0.0.1:3000`, `http://localhost:5173`, `null`: **403, no CORS headers**, GET and OPTIONS.
  - So Kalshi uses an origin allow-list. A GitHub Pages origin is not on it.

**Browser check** (Chrome, page served with `npx serve -l <port> scripts/spike`):
- `http://localhost:3000/cors`: polymarket OK 200, kalshi OK 200.
- `http://localhost:5173/cors`: polymarket OK 200, kalshi `TypeError: Failed to fetch`.
- Caution: a Kalshi live layer would "work" under `npx serve` on port 3000 in development and fail in
  production.

Spec says (8.3): live layer depends on S3/S4. **Found:** B for Polymarket, A (snapshot only) for Kalshi.

## S5 — Polymarket US soccer leagues (`scripts/spike/polymarket_soccer.py`)

- `GET https://gateway.polymarket.us/v1/sports` → `sports[]` (462 entries) with fields
  `sport, image, resolution, ordering, tags, series, isOperational, automaticResolution`: no sport type (as spec says).
- **Reliable marker:** `GET https://gateway.polymarket.us/v2/sports` → `sports[]` (28 sports), each with
  `id, name, slug, tagId, leagues[]`. Entry `slug == "soccer"` (`id: 2`, `tagId: 12`) lists **161 league
  codes** in `leagues[].slug`. Each league also carries `sportId: 2`. Event responses carry the `Soccer`
  tag (`events[].tags[] id "12"`) and `league.sportId: 2`.
- `GET /v2/leagues` returns only 50 leagues (all sports), not usable for discovery.
  `GET /v2/tags/soccer/events?limit=50` works but returns a mixed list including stale events.
- Per league, `GET /v2/leagues/{code}/events?limit=50` (161 calls, 2 s apart, about 5.5 min): **58 leagues
  have upcoming games** (`closed == false`, `startDate > now`).
- One event per league (the soonest) via `GET /v1/events/slug/{slug}`:
  - Full market sets (58–94 markets) only in `epl`, `lal`, `bun`, `sea`, `lg1` (Ligue 1), `ucl`, `uel`,
    `uecl`. Small sets: `eflc` 15, `eflch` 13, `mls` 4, `lpa` 4. **The other 50 leagues list only the 3 winner
    markets** (home, away, tie).
  - `soccer_player_goals`: only in `lal-ray-ath-2026-12-09` (9 markets, kickoff 19:00 UTC same day).
    `ucl-rbb-com-2026-12-09` (17:45 UTC) had none at about 00:30 UTC, consistent with "match day only, created
    08:00 UTC".
  - New market type seen: `soccer_game_to_advance` (3 leagues, cup ties).
- Event slug date is not always the game date: `ecu1-mur-cue-2026-12-13` has `startDate 2026-12-11T20:30Z`.
  Use `startDate`, not the slug, for the game date.

**Single-call discovery** (`scripts/spike/polymarket_tag_discovery.py`, 2026-12-09 ~01:00 UTC):
`GET https://gateway.polymarket.us/v2/tags/soccer/events?limit=100&offset={0,100,…}` until a page has < 100
events: **6 calls, 525 events, 452 upcoming**. Every one of the 449 upcoming games from the per-league scan is
in it (0 missing; 3 extra were created between the two runs). On the 78 events present in both, the fields are
identical except one extra key in the tag response, `primaryTag` (`slug` = league code, e.g. `tff1`, plus
`label`, `league`); market objects have the same keys. 73 events have `startDate` in the past but `closed ==
false` (in play or awaiting settlement): filter on `startDate`. **Use this as the discovery call.**

Spec says (4.1): "Probable soccer: lal, bun, sea, mls, lmx, intf, fwc". **Found:** all of these are in the
soccer list (`intf`, `fwc` included), plus 152 more. Discovery = `/v2/sports` → `soccer.leagues`.

## S6 — Kalshi open soccer markets and player rules (`scripts/spike/kalshi_soccer.py`)

- `GET https://api.elections.kalshi.com/trade-api/v2/series?category=Sports` → 4,394 series; **1,619 have
  `tags` containing `"Soccer"`** (spec: 1,621).
- **Efficient listing:** `GET /trade-api/v2/events?status=open&limit=200&with_nested_markets=true`, paged by
  `cursor`, keeping `series_ticker ∈ soccer series`: **87 pages, about 92 s, 17,231 open events of which 1,543
  soccer, 8,958 soccer markets, 332 series with open events.** `events[].category` is `"Sports"` (no
  soccer-level category; the series tag is the filter). Event fields: `event_ticker, series_ticker, title,
  sub_title, markets[], category, mutually_exclusive, strike_period, ...`. Market fields used:
  `yes_ask_dollars, yes_bid_dollars, no_ask_dollars, no_bid_dollars, yes_sub_title, strike_type,
  floor_strike, close_time, rules_primary, rules_secondary`.
- 77 `*GAME` series have open events (leagues from EPL to `KXBOLPDIVGAME`, `KXIDNSLGAME`, `KXTHAIL1GAME`).
- **Player-prop series** (latest markets via `GET /trade-api/v2/markets?series_ticker={S}&limit=5`):

  | Series | Open now | Latest markets | Rules read from |
  |---|---|---|---|
  | KXUCLGOAL, KXUCLFIRSTGOAL, KXUCLAST, KXUCLSOA | 0 | finalized 2026-12-08 | finalized market |
  | KXUCLSHOT, KXUCLSOT, KXUCLSAVE | 0 | **none ever** | — |
  | KXEPLGOAL, KXEPLFIRSTGOAL, KXEPLAST, KXEPLSOA | 0 | finalized 2026-12-06 | finalized market |
  | KXLALIGAGOAL, KXBUNDESLIGAGOAL, KXSERIEAGOAL, KXLIGUE1GOAL | 0 | finalized 2026-12-06/07 | finalized market |

  Open player markets were not available to read at probe time (match-day listing). Rules come from the most
  recent finalized market of each series, so **PARTIAL**.
- **Rules (same wording across GOAL / AST / SOA series):**
  - Extra time: **included**: "during the entire game (regulation, stoppage and any extra time periods)".
  - Did not play: "If a player is active but never enters the game, the market settles to the (last) fair
    market price before game start."
  - Substitutes: **count**: "Once a player enters the game, the market settles based on the player's
    goals scored / assists recorded / goals and assists recorded." No start is required.
  - Own goals: **not mentioned** in GOAL/AST/SOA rules. FIRSTGOAL: "If the first goal of the match is an own
    goal, the first qualifying goal will instead be the first non-own goal scored." If the first goal comes
    before the player enters as a sub → fair market price.
  - Thresholds: GOAL and AST markets are `strike_type: greater`, `floor_strike: 0.5` (1+), title
    "{Player}: 1+ goals". SOA and FIRSTGOAL are `structured`.
- Spec says (7.1): "For a Kalshi market whose rules count substitute appearances, the window becomes
  appearances". **Found:** every Kalshi player series counts sub appearances.

## S7 — FotMob (`scripts/spike/fotmob.py`)

- **JSON API:** the site's own bundle (`/_next/static/chunks/pages/_app-*.js`) calls `/api/data/*`:
  `teams`, `matchDetails`, `matches`, `match/lineup`, `allLeagues`, `search/suggest`, `tableMatches`, ...
  (old `/api/teams`, `/api/matchDetails` → 404). Unsigned requests →
  **401** (`GET https://www.fotmob.com/api/data/teams?id=8456`, `.../matchDetails?matchId=4813463`).
  The client adds an **`x-mas` header** (base64 of `{body:{url, code: ms timestamp, foo, buildTime},
  signature: MD5(body + key).upper()}`, constants embedded in the current build and rotated per build;
  errors `build-too-old` / `bad-signature`) and uses Cloudflare Turnstile (403 `TURNSTILE_REQUIRED`).
  Generating that header was **not attempted**. **Owner decision (2026-12-09): use the public pages; never
  build the signed header.**
- **Public pages work with no header:** the server-rendered `__NEXT_DATA__` (`props.pageProps`) holds the data.
  - League: `GET https://www.fotmob.com/leagues/{id}/overview/{slug}` → `fixtures.allMatches[]` (`id,
    pageUrl, home, away, status{finished, cancelled, utcTime, scoreStr}`), `table`, `details`. Any slug
    works (redirect).
  - Team fixtures: `GET https://www.fotmob.com/teams/{id}/overview/{slug}` →
    `fallback["team-{id}"].fixtures.allFixtures.fixtures[]` (`id, pageUrl, home, away, opponent,
    tournament{leagueId,name}, status`). **Current season only** (Spurs 46 fixtures / 21 finished, 4
    competitions); `fixtures.previousFixturesUrl` points to earlier ones (not followed).
  - Match details: `GET https://www.fotmob.com{pageUrl}` → `general` (`leagueId, coverageLevel,
    matchTimeUTC, homeTeam, awayTeam`), `header` (`teams[].score`, `status.halfs`), `content`
    (`matchFacts, lineup, playerStats, stats, ...`).
  - Page sizes 0.6–1.9 MB each (heavy compared with JSON).
- **League ids:** EPL 47, LaLiga 87, Bolivia Primera División 144, Faroe Islands Premier League 250.
- **Field presence** (one finished match each):

  | Field | Path | EPL 5795554 Spurs–Arsenal | LaLiga 5868159 Sevilla–Málaga | BOL 1000024836 Nacional Potosí–SA Bulo Bulo | FRO 5136440 Klaksvík–Víkingur (+ HB–B36 1rxmxv) |
  |---|---|---|---|---|---|
  | coverage | `general.coverageLevel` | `xG` | `xG` | `ratings` | `lower` |
  | FT score | `header.teams[].score` | ✓ | ✓ | ✓ | ✓ |
  | HT score | `content.matchFacts.events.events[type=Half, halfStrShort=HT].homeScore/awayScore` | ✓ | ✓ | ✓ | ✓ |
  | Goal events: minute, scorer | `...events[type=Goal].time`, `.player.id` (`overloadTime` = stoppage) | 2/2 | 7/7 | 3/3 | 0–0 game; HB–B36 4/4 |
  | Own goals | `...events[type=Goal].ownGoal` | field present | ✓ (1 true) | field present | field present |
  | Corners | `content.stats.Periods.All.stats[].stats[key=corners].stats` [home, away]; also `FirstHalf`, `SecondHalf` | ✓ | ✓ | ✓ | **✗ (no stats)** |
  | Starters | `content.lineup.{home,away}Team.starters[]` | 11 | 11 | 11 | 11 |
  | Sub minutes | `lineup.*.subs[].performance.substitutionEvents[{time,type:subIn}]`; also `events[type=Substitution]` | 9 | 10 | 10 | 8 |
  | Player shots / SOT / assists / saves | `content.playerStats[id].stats[].stats{key: total_shots, ShotsOnTarget, assists, goals, saves, minutes_played}` | ✓ | ✓ | ✓ | **✗ (playerStats empty)** |

- Spec says (5, 7.2): FotMob supplies corners and player stats. **Found:** only down to `ratings` coverage;
  at `lower` coverage (Faroe Islands) there are scores, HT, goals, lineups and subs but no corners and no
  player stats. Corner legs and Kalshi player-stat legs in such leagues → Skipped ("stats source lacks
  corners").

## S8 — Fees, quotes, NO side, equivalent contracts

**Polymarket US** (812 markets over 58 events, `polymarket_soccer.py`; detail from `ucl-ars-rma-2026-12-09`):
- `markets[].feeCoefficient` = **0.11 on all 812** soccer markets.
- `markets[].bestAskQuote.value` = YES ask, `bestBidQuote.value` = YES bid (absent on 11/91 markets of
  ARS–RMA; `bestAskQuote` absent on 3/91). `outcomePrices` = `[bid, ask]` strings.
- `markets[].marketSides[]`: two sides, `long: true` (YES / "Over" / "-1.50" team) and `long: false` (NO /
  "Under" / "+1.50" other team, with its own `team`). Each side has `price` and `quote.value`.
  - YES side: `price` = YES bid, `quote` = YES ask.
  - NO side: `quote.value` = **NO ask, always exactly 1 − YES bid** (593/593 markets with a YES bid); when
    there is no YES bid, the NO quote is absent (219/219). NO side `price` = YES ask (not used).
  - So there is one order book per market: buying NO = selling YES at the YES bid.
- Equivalent contracts (6.4):
  - **Totals:** one market per line with sides `Over`/`Under` (`outcomes ["Over","Under"]`). No separate
    "Under X.5" market; Under = the NO side.
  - **Spreads:** one market with sides `-1.50` (team A) / `+1.50` (team B). The opposite spread is the NO
    side of the same market, not a separate market.
  - **Winner:** three markets per period (A win, B win, tie). **No double-chance markets.** "A not to win" =
    NO on "A win".
  - `soccer_team_total_goals`, BTTS, corners, first-to-score: Yes/No markets.

**Kalshi** (`kalshi_soccer.py`):
- `series[].fee_multiplier` = **1 on all 1,619 soccer series**; `fee_type` = `quadratic` (1,602) or
  `quadratic_with_maker_fees` (17).
- `no_ask_dollars` = **1 − `yes_bid_dollars` on all 7,106 markets with a YES bid**; the other 1,852 have
  `yes_bid = 0` and `no_ask = 1.0000` (no real NO ask).
- Equivalent contracts (6.4):
  - `*GAME`: three markets (A, B, `TIE`). No double chance.
  - `*TOTAL`: "Over X.5 goals scored" only (`strike_type: greater`). Under = NO.
  - `*SPREAD`: "A wins by more than X.5" and "B wins by more than X.5" (positive margins only). "B +X.5" ≡ NO
    on "A wins by more than X.5"; no separate +line market.
  - Also `*1H`, `*2H`, `*BTTS`, `*1HBTTS`, `*2HBTTS`, `*FTTS` (incl. `NONE` = no goal), `*TEAMTOTAL`,
    `*CORNERS`, `*TCORNERS`, `*SCORE`, `*1HSCORE`, `*1HSPREAD`, `*1HTOTAL`, `*2HSPREAD`, `*2HTOTAL`.
- **Within one venue, no outcome is listed twice.** Dedupe (6.4) only matters across venues: e.g. Polymarket
  "Under 2.5" side ≡ Kalshi NO on "Over 2.5"; Polymarket `+1.50` side ≡ Kalshi NO on "A wins by more than 1.5".

## S8b — Settlement period per market family (`scripts/spike/kalshi_periods.py`)

Pre-check for 6.4: cross-venue dedupe is allowed only between contracts whose rules agree on the period.
Kalshi: `GET /trade-api/v2/markets?series_ticker={S}&status=settled&limit=1`, `rules_primary` +
`rules_secondary`. Cup ties checked where available (EFL Cup Everton–Newcastle 2026-10-29, Coppa Italia
Juventus–Sassuolo 2026-12-03, UCL), EPL as comparison. Polymarket: `markets[].description` of all 1,016
markets in the saved events (incl. EFL Cup Man City–Bradford, 2026-12-15).

| Family | Kalshi rules | Polymarket rules | Same period? |
|---|---|---|---|
| Winner / tie (full game) | "after 90 minutes plus stoppage time (does not include extra time or penalties)", cups and leagues | "at the end of 90 minutes plus stoppage time" (177/177) | **yes** |
| Total goals (full game) | same 90 + stoppage, no ET | "during 90 minutes plus stoppage time" (66/66) | **yes** |
| Spread (full game) | same 90 + stoppage, no ET | 90 + stoppage (44/44) | **yes** |
| BTTS (full game) | same 90 + stoppage, no ET | 90 + stoppage (10/10) | **yes** |
| Team total goals | `*TEAMTOTAL`: 90 + stoppage, no ET | `soccer_team_total_goals`: 90 + stoppage (54/54) | **yes** |
| 1st-half total / spread / winner / BTTS | "in the 1st Half" | no period phrase beyond "first half" | **yes** (no ET in a half) |
| 2nd-half total / spread / BTTS | "in the 2nd Half"; `*2H` winner "after 45 minutes plus stoppage time" | explicitly excludes extra time (8–40/each) | **yes** (ET is not part of the 2nd half) |
| Total corners | `*CORNERS`: "during the entire game (regulation, stoppage and any extra time periods)" | "90 minutes plus stoppage time", "corners taken" (63/63) | **NO**: never merge |
| First team to score | `*FTTS`: "entire game (… any extra time periods)" | 90 + stoppage (27/27) | **NO**: never merge |
| To advance | — | `soccer_game_to_advance` (includes ET/penalties) | n/a (Skipped) |
| Player goals | entire game incl. ET; subs count | ET included; must start | **NO**: never merge (starts vs appearances) |

Consequence for hit functions (7.2): Kalshi corners and first-to-score in a knockout tie that goes to extra
time count ET events. FotMob has `FirstHalf`/`SecondHalf` periods but no ET period in `stats.Periods`;
not checked on an ET match.

## S1/S2 — From a GitHub Actions runner

Run 2026-12-09 00:27 UTC, `ubuntu-latest`, workflow `spike.yml` (`workflow_dispatch`, run 48196192635),
script `scripts/spike/runner_probe.py`. Same headers as locally. The log shows status, size and key names only.
The workflow was deleted afterwards.

| Request | Runner | Local (2026-12-08) |
|---|---|---|
| `GET https://www.fotmob.com/leagues/47/overview/premier-league` | 200, 1,192,639 B, `__NEXT_DATA__` with `fixtures, table, details, …` | 200, same size |
| `GET https://www.fotmob.com/teams/8586/overview/tottenham-hotspur` | 200, 1,534,396 B, `pageProps {appFallback, fallback}` | 200, same |
| `GET https://www.fotmob.com/matches/tottenham-hotspur-vs-arsenal/2sx06r` | 200, 1,126,794 B, `general, header, content, …` | 200, same |
| `GET https://www.fotmob.com/api/data/teams?id=8586` (unsigned) | 401, 0 B | 401 |
| `GET https://www.fotmob.com/api/data/matchDetails?matchId=5795554` (unsigned) | 401, 0 B | 401 |
| `GET https://api.sofascore.com/api/v1/team/17/events/last/0` | **403**, 48 B, `{error}`, `server: Varnish` | 403 |

- **S1 PASS:** the scheduled pipeline can fetch FotMob from GitHub's servers (SPEC 8.2). No Turnstile
  challenge on page requests at 1 req/s for 3 pages. Not tested: sustained volume (hundreds of pages per run).
- **S2 FAIL:** SofaScore refuses plain HTTP clients from both places. `sources/sofascore.py` is not built
  (SPEC 5, 12). Matches FotMob doesn't cover go to Skipped.

## Step 2 findings (2026-12-09, building the venue clients)

- **Kalshi events have no kickoff field.** `occurrence_datetime` / `expected_expiration_time` are kickoff
  + 3 h or + 4 h (52 games compared with Polymarket `startDate`). Kickoff comes from
  `GET /trade-api/v2/milestones?type=soccer_tournament_multi_leg&minimum_start_date=…&limit=500` (paged by
  `cursor`, sorted by `start_date`, about 500 games per 4–5 days): `start_date`, `details.home_team_id`,
  `details.away_team_id`, `primary_event_tickers` (the `*GAME` event). All families of a game share the
  event code after the series (`KXEPLGOAL-26DEC06TOTARS`). Market `custom_strike.soccer_team` equals the
  milestone's team ids. Owner chose this source (2026-12-08). Soccer events with no milestone are futures
  (`KXJOINCLUB`, `KXEPLTOP`, relegation, managers, …): about 160 on 2026-12-09, none of them games.
- Kalshi team names differ between a game's events ("Real Sociedad" vs "Real Sociedad San Sebastian" in
  `*FTTS`); the GAME event's title is used for the whole game. Cup-tie GAME sides read
  `"Reg Time: <team>"` (Coppa Italia, EFL Cup, Scottish League Cup, MLS play-offs).
- Kalshi series suffixes can collide (`KX…TCORNERS` vs a league ending in T + `CORNERS`); the client
  resolves the split against the game's league from the milestone.
- **Polymarket** tag list: `marketCounts.numMarkets` equals the markets already listed for winner-only
  games, so `/v1/events/slug` is fetched only when it is larger (owner, 2026-12-08): ~60 calls instead of ~450.
  `teams[0]` is home (title order), except futures such as "MLS Eastern Conference Champion" (15 teams,
  skipped as ambiguous home/away). Titles transliterate ø, ł, æ, ı (Bodo/Glimt vs `teams` Bodø/Glimt).
