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
**Step 10 check (2026-12-09, Playwright, headless Chromium from `http://localhost:4173`):** the built site fetched
`GET /v1/events/slug/ucl-ars-rma-2026-12-09` once: 200, `Access-Control-Allow-Origin: *`; `bestAskQuote`,
`bestBidQuote`, `marketSides[].quote` and `feeCoefficient` present, every published Polymarket market of the game
found in the answer, so the game went live whole.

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

## Step 3 findings (2026-12-09, building the FotMob client)

Pages saved to `tests/fixtures/real/fotmob/` (gitignored): `team_8586.json`, `league_47.json`, matches
5750696, 5750700 (DFB-Pokal, extra time), 5840303 (EFL Cup, penalties without extra time) plus the S7 five.

**What each page carries for past matches** (so match pages are fetched only for what the list pages lack):

| Field | Team page `fallback["team-{id}"].fixtures.allFixtures.fixtures[]` | League page `fixtures.allMatches[]` | Match page |
|---|---|---|---|
| id, kickoff, competition, finished/cancelled/awarded | ✓ (`tournament.leagueId`, parent id) | ✓ (own league only) | ✓ |
| FT score | ✓ (`home.score`, `away.score`; **after extra time** in a cup tie) | `scoreStr` only | ✓ (`Half` FT event = 90 min + stoppage) |
| HT score, goal events, corners, lineups, player stats | ✗ | ✗ | ✓ (by coverage, below) |
| Seasons | current season only, all competitions (Spurs: 46 listed, 21 finished, 5 of them friendlies) | one league, any season via `?season=2025%2F2026` | — |

- So every match in a team's window needs its match page; the team page is the list. League pages are not used.
- `fixtures.previousFixturesUrl` (`https://pub.fotmob.com/prod/db/api/team/{id}/fixture-by-date?beforeTimestamp=…`)
  answers **400** unsigned (s and ms timestamps, with and without `Referer`). Not used (owner: current season
  only, 2026-12-09). Earlier seasons enter a window only from match records already in the cache.
- Friendlies: `tournament.leagueId` **489** "Club Friendlies" (team page), **114** "Friendlies" (league page name).
- **Fixture `pageUrl` is not the match.** `/matches/{slug}/{code}#{id}`: the code names the team pairing and the
  `#id` is client-side, so the server renders some match between the two teams (EFL Cup 5840303 page rendered
  Championship 5836938; `?matchId=` doesn't help). **`/match/{id}` renders the right match** (`general.matchId`
  equal). The client fetches `/match/{id}` and rejects a page whose `general.matchId` differs.
- **Request count, full first fill:** 1 team page + ≤ 20 match pages per team; a match between two tracked
  teams is fetched once. ~990 games → ≤ 1,980 team slots. See "First fill" below for the measured numbers.

**Extra-time check (§15 step 3).** DFB-Pokal 5750700 Waldhof Mannheim–Kaiserslautern (0–0, 0–1 AET) and 5750696
Saarbrücken–Hertha (1–1 AET, penalties), coverage `xG`:
- `content.stats.Periods` has **`All, FirstHalf, SecondHalf, FirstExtraHalf, SecondExtraHalf`**. Corners:
  5750700 All 5–15 = 2–6 + 1–3 + 1–3 + 1–3; 5750696 All 5–11 = 0–6 + 4–3 + 0–0 + 1–2. **`All` includes extra
  time; regulation = `FirstHalf + SecondHalf`. Separable.**
- `matchFacts` `Half` events: `HT`, `FT` (score after 90 min + stoppage), `AET` (after extra time); a shootout
  adds a `PenaltyShootout` event (goals flagged `isPenaltyShootoutEvent`). Extra-time goals have `time` > 90
  (`shotmapEvent.period` `FirstHalfExtra`/`SecondHalfExtra` where a shotmap exists).
- `header.status.halfs.firstExtraHalfStarted` is set only when extra time was played (EFL Cup 5840303, straight
  to penalties: empty, no extra-time periods). **`reason.short == "Pen"` does not imply extra time.**
- `header.teams[].score` is the score after extra time.
- Consequence (SPEC 7.2, revised): past extra-time matches can be scored on either venue's definition. History
  (mostly league matches) still can't price the extra chance extra time gives a future knockout tie, so there
  Kalshi corners/first-to-score sides extra time can only help (over, YES; no-goal NO) use the
  extra-time-inclusive definition and the sides it can hurt (under, NO; no-goal YES) stay Skipped.

**Coverage → fields** (`general.coverageLevel`, last finished match of 13 leagues + the 8 saved matches):

| coverageLevel | Leagues seen | HT, goal events, starters, subs | Corners | Player stats (minutes, shots, SOT, assists, saves) |
|---|---|---|---|---|
| `xG` | EPL, Championship, League One, League Two, Scottish Prem, LaLiga, Süper Lig, MLS, Brasileirão, Liga Profesional, Saudi Pro League, Greek Super League, UCL, DFB-Pokal, EFL Cup | ✓ | ✓ | ✓ |
| `ratings` | Bolivia Primera, Liga F, Serie A Femminile | ✓ | ✓ | ✓ |
| `lower` | Faroe Islands Premier League | ✓ | ✗ (`stats` = `{}`) | ✗ (`playerStats` null) |

Only these three values were seen. The client does not trust the label: a missing field is stored as None and
step 4 sends legs to Skipped ("stats source lacks corners/player stats for this league") from the data.

**Player stats details.** `playerStats[playerId].stats[].stats{label: {key, stat.value}}`. For a player FotMob
has stats for, zero-valued keys are omitted (`total_shots`, `ShotsOnTarget`, `assists`): on 3 matches the
players' shots and SOT sum exactly to the team totals, so an omitted key = 0. `saves` exists for goalkeepers
only. Player goals are counted from goal events (own goals excluded), so they exist at `lower` coverage too.
Some pages (both DFB-Pokal matches) have no `substitutionEvents` in the lineup; a sub with `minutes_played > 0`
counts as having come on. A compact match record is 3.7–5.8 KB.

**First fill, measured** (`scripts/dev/history.py`, 2026-12-09, 5 EPL/LaLiga/Bundesliga/Serie A games, 10 teams):
207 pages in ~8.5 min (11 league-page lookups for the dev script + 10 team pages + 186 match pages for 190 window
matches), 0 errors, no block, all 10 teams complete (windows 16–20: the season is young for some). **~2.5 s
per page** (1 MB pages plus the 1 s spacing), so a 10-minute budget is ~240 pages (`FOTMOB_RUN_BUDGET`), not 600.
Cache: 1.5 MB for 186 match records + 10 team lists.

Estimate from both venues (`history.py`, 2026-12-09): Polymarket 433 games + Kalshi 555 = 988 (the "~990"),
**949 distinct** by kickoff + normalized names, **1,492 distinct team names**. Both are upper bounds: names
that differ across venues ("Man City" / "Manchester City") count twice, and step 5's matching will merge them.
At 1 team page + 20 × (0.6 with league peers sharing pages … 1.0 with none) match pages per team: **~19k–31k pages
≈ 13–22 h of fetching ≈ 81–131 runs of 240 pages (~20–33 h on the 15-minute schedule)**, less once names
merge. Major leagues come first: about 200 teams ≈ 3–4k pages ≈ 15 runs.
After that, the steady state is about 1 team page + 1 match page per team per match played.
Sustained volume from GitHub's runners is still untested (S1 covered 3 pages).

## Step 5 findings (2026-12-08 ET / 2026-12-09 UTC, matching)

**No public "all matches on a date" page.** `GET https://www.fotmob.com/?date=20261209` and `/matches?date=20261209`
→ 200 (320 KB), but `props.pageProps` holds only `appFallback` (translation tables); the match list is loaded in
the browser from `/api/data/matches?date=20261209` → **401** unsigned (SPEC 5: never signed). `/matches/date/20261209`
→ 404. Sitemaps (`/sitemap.xml` → `sitemap/en/{matches,leagues,teams,…}.xml`): `matches/*.xml` (80 files) list
pairing URLs only (`/matches/{a}-vs-{b}/{code}`, no id or kickoff); `leagues/*.xml` (11 files) list every
`/leagues/{id}/overview/{slug}`, used only to propose league ids. **Owner decision (2026-12-08): venue league →
FotMob league map (`config/leagues.yaml`), league pages for fixtures.**

**League page upcoming fixtures** (`/leagues/{id}/overview/x` → `fixtures.allMatches[]`): `id, round, roundName,
home{id,name,shortName}, away{…}, status{utcTime, finished, cancelled}, eliminatedTeamId`. `details.type` is `league`
for EPL, LaLiga, UCL, UEL, FA Cup and MLS alike: not a cup marker. Round data:

| League | `round` values | `playoff` |
|---|---|---|
| EPL 47 | `1`–`38` | null |
| UCL 42 (2025/26) | league phase `1`–`8`; then `playoff`, `1/8`, `1/4`, `1/2`, `final` | `rounds[].stage` = the knockout rounds; matchups `bestOf: 2`, `matches[]` with `matchId`, `status.utcTime` |
| FA Cup 132 | **`1`, `2`, `3` (numbered knockout rounds)** | stages `1`, `2`, … with the matches; `bestOf: 0` (single match) |
| MLS 130 (2025) | `1`–`34`, then `1/16`, `1/8`, `1/4`, `1/2`, `final` | the play-off rounds |

So a numbered round does not mean "can't go to extra time". Rule used (`fotmob.parse_league_fixtures`): a match in the
bracket can, unless it is the first leg of a `bestOf: 2` tie; a round equal to a bracket stage can (match not listed
yet); a numbered round outside the bracket can't; else unknown. Upcoming UCL knockout matchups list no matches yet.

**Kickoffs.** 451 Polymarket events vs 7 FotMob league pages: 45 pairs with an equal name, all Δ = 0 min. Full run
(`scripts/dev/match.py`, majors mapped): 161 venue ↔ FotMob matches, all Δ = 0. `KICKOFF_TOL` = 15 min.

**Kalshi milestones** also carry `details.is_ko` (knockout flag), `details.league` (league name, e.g. "Premier League",
"EPL", "Serie C") and `tie_id`. `is_ko` and the name are now on `Market` (`knockout`, `league_name`).

**First matching run** (`scripts/dev/match.py`, 2026-12-09 ~03:00 UTC, the 9 major leagues mapped on both venues):
Polymarket 433 games → 73 matched to FotMob, 120 paired across venues, 335 league not mapped, 23 no stats match
(names, see below), 2 not a game. Kalshi 555 → 88 matched, 460 league not mapped, 7 no stats match.
- Name styles: Polymarket often uses official long names ("BV Borussia 09 Dortmund", "FC Internazionale Milano",
  "Sport Lisboa e Benfica"); Kalshi short or transliterated names ("Bodoe/Glimt", "M´gladbach", "Saint Louis");
  FotMob common names. A game matches on one equal team, so most games match; aliases fill the rest.
- A Polymarket and a Kalshi game can share no equal name ("Racing Club de Lens v FK Bodø/Glimt" / "Lens v
  Bodoe/Glimt") yet each match the same FotMob fixture by a different team: they are one game (merged), not
  ambiguous. Two games from the same venue claiming one fixture stay ambiguous.
- League-name candidates from the sitemap collide: Kalshi `BUNDESLIGA` → slug `bundesliga` = **38 (Austria)**, not 54;
  `LIGUE1` → 516. Every mapping is hand-confirmed.

## Step 6 findings (2026-12-09 UTC, first end-to-end runs)

- **Local runs were limited on purpose** (owner): `uv run python -m sspi.refresh --leagues epl,ucl`, until the EPL/UCL
  games kicking off in the next 3 days had complete histories (1 fill run). The local cache doesn't carry over to
  GitHub's Actions cache, and hours of requests from a home IP risk a block that would also kill the local fallback
  (SPEC 8.4). **The full major-league fill happens on GitHub in step 7.**
- Run 1 (`--leagues epl,ucl`, budget 240): 19 Polymarket + 19 Kalshi games, all 19 matched to FotMob; 240 pages
  fetched in 806 s (discovery included), 0 errors, no block; 36 teams, 17 incomplete (all EPL, games Dec 12+).
  Legs: 117 safe, 781 risky, 70 over max price; Skipped: 1,006 exact-score markets, 980 history loading, 292 no ask.
  First layout: `board.json` 0.96 MB and `match/` 6.9 MB for 9 games with legs (windows were 5.0 MB of the match
  files, rules text 1.2 MB). Two more runs with `--budget 0` (0 FotMob requests, fresh prices, ~320 s of venue
  discovery each) rebuilt the board after display fixes.
- **Split and normalized layout** (owner): `board/index.json` (games, sources, dates; 7.8 KB for 19 games) plus
  `board/{New York date}.json` (legs; ~119 KB per game with legs), match files with each team's window listed once and
  legs referencing it, rules text stored once per file: **~250 KB per match file** (was ~770 KB). Estimate for a full
  major-league week (~160 matched games, step 5): ~19 MB of day files, ~3–4 MB on a busy weekend date (~30 games),
  ~40 MB of match files loaded one per match page. Flag texts are 16% of a day file: a later trim can send codes only.
- Model caveat seen on the first board: the opponent mirror mixes competitions, so a team that dominates a weaker
  league (Porto never behind at half-time in 20/20, mostly Liga Portugal) lifts p_adj against a stronger opponent.
  The orange `opp_disagree` flag fires on these legs; the blend itself is unchanged (SPEC 7.3, w = 0.5). Guard added
  (owner): different primary leagues → orange flag and risky at most; edge_adj > 0.10 → orange "likely a model gap".
  With it, the 9 UCL games of 2026-12-09 (all cross-league) have 0 safe legs: 900 risky, 69 over max price.
