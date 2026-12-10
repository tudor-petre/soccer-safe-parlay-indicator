# Operations

The site is rebuilt by `.github/workflows/refresh.yml` (SPEC 8.2): every 20 minutes (by the schedule, or by the
self-chain below while the schedule doesn't fire), on every push to `main` that changes more than docs or Markdown,
and by hand. One run is about 20 minutes. Runs never overlap: a new one waits for
the one in progress, and only the newest waiting run is kept.

## Run it by hand

- GitHub: **Actions → Refresh → Run workflow** (branch `main`).
- Terminal: `gh workflow run refresh.yml`, then `gh run watch` to follow it.

## The self-chain (fallback for the schedule)

The `*/20` schedule has never fired for this repo. As a fallback, each run's `chain` job queues the next run itself:
it waits until about 20 minutes after the run started, checks four guards, then runs `gh workflow run refresh.yml`
(up to 3 tries, 10 s apart). It runs after failed runs too, so one failure doesn't break the chain.

- **Start it:** `gh variable set CHAIN_ENABLED --body true`, then `gh workflow run refresh.yml` once.
- **Stop it:** `gh variable set CHAIN_ENABLED --body false`. The run in progress finishes and queues nothing.
  Cancelling a run by hand doesn't stop the chain; the variable does.
- **Is it alive?** `gh run list -w refresh.yml -L 3`. If no run started in the last 40+ minutes, it died: start one by
  hand with `gh workflow run refresh.yml`.
- **Why it stopped:** the `chain` job's log (and its job summary) has one `chain:` line:
  - `stopped - CHAIN_ENABLED is not true`: switched off.
  - `stopped - N schedule runs in the last 60 min, the schedule takes over`: the real schedule fired at least twice in
    an hour, so the chain bows out. One stray scheduled run doesn't stop it. If the schedule later dies again, restart
    the chain by hand.
  - `stopped - daily cap reached`: 80 refresh runs today (UTC, every trigger). It restarts only by hand.
  - `stopped - run N already queued`: another run (a push, say) is waiting; that run chains when it ends.
  - `stopped - could not read the run list`: `gh` failed; start a run by hand.
  - `FAILED to dispatch` (with a warning on the run): 3 tries failed; start a run by hand.
- The run report's first line, `trigger: …`, says what started the run (`schedule`, `workflow_dispatch`, `push`).
- A quick run (fill skipped, ~5 min) keeps the `chain` job's runner sleeping ~15 min. Free for a public repo.

## Read the run report

The **Refresh** step prints only the run report: counts, source statuses and the block reason. It never prints
response bodies.

- GitHub: **Actions → Refresh → (a run) → refresh → Refresh**.
- Terminal: `gh run list -w refresh.yml -L 5`, then `gh run view <run id> --log | grep -A40 'sspi.refresh'`.

Its shape (the numbers here are only an illustration):

```
trigger: workflow_dispatch
games: polymarket 433, kalshi 555, matched to FotMob 161
legs by class: risky 9000, safe 300, over_price 700, thin 40
skipped by reason (markets/legs): ...
fotmob: fetched 240, cached 1900, budget left 0, errors 0, blocked None; teams 320, incomplete 150 major + 0 other
source polymarket: ok
source kalshi: ok dropped 157
source fotmob: ok
run time: 1150 s
```

- `incomplete … major` falls run after run during the first fill (~15 runs for the major leagues). Their legs sit in
  Skipped as "history loading" until then.
- `fill skipped: …` means no mapped game kicks off in the next 36 h and every history is complete. Prices are still
  rebuilt and deployed.
- `source polymarket/kalshi: FAILED - …`: that venue's legs are left out of this run. The next run retries.
- `errors N` is FotMob pages that failed to parse, or rendered the wrong match. A few are normal. If it reaches
  dozens, FotMob may have changed its page format: run `uv run pytest` and check `docs/DATA_SOURCES.md` S7.

## A FotMob block

What it looks like:

```
fotmob: fetched 37, cached 900, budget left 203, errors 0, blocked HTTP 403; ...
source fotmob: FAILED - blocked: HTTP 403
```

The reason is `HTTP 403`, `HTTP 429 without Retry-After`, or `page without __NEXT_DATA__ (challenge page?)`. FotMob
fetching stops at once for the rest of that run. Pages fetched before the block are kept, and the cache is saved.
Legs whose histories are complete still publish. Teams that needed pages stay "history loading".

What to do:

1. **One blocked run:** nothing. The next run tries again. Never add retries, other headers or signatures (SPEC 5).
2. **Blocked for several hours** (every run): pause the schedule with `gh workflow disable refresh.yml`, so we stop
   knocking. Then wait a day and re-enable it with `gh workflow enable refresh.yml`.
3. **Blocked for days:** the local fallback (SPEC 8.4) is **documented, not built**. Building it would mean:
   - running `uv run python -m sspi.refresh` on your own computer, which keeps its own cache in `data/cache/fotmob`,
     separate from the Actions cache;
   - building with `cd web && npm ci && npm run build`;
   - publishing `web/dist` some other way, for example switching Settings → Pages → Source to a `gh-pages` branch and
     force-pushing `web/dist` as one orphan commit.
   
   Hours of requests from a home IP risk a block there too, so keep `--budget` modest.

## GitHub's 60-day rule

GitHub disables scheduled workflows in a public repository after **60 days without repository activity**. Scheduled
runs don't commit anything, so they don't count as activity. GitHub emails the owner before it disables the
workflow.

- To keep it alive, push any commit to `main` within 60 days. Docs-only commits count as activity, even though they
  don't start a refresh.
- If it was disabled: `gh workflow enable refresh.yml`, or **Actions → Refresh → Enable workflow**.

## The FotMob cache

FotMob pages are cached in GitHub's Actions cache, which is private to the repo and never published (SPEC 5). Each
run restores the newest `fotmob-*` entry and saves a new `fotmob-<run id>`, even when the build or deploy fails.

- An entry not read for 7 days is evicted. The repo cap is 10 GB, and older entries go first.
- After a long pause the cache can be empty. The next runs simply refill it, 240 pages a run.
- To inspect it: `gh cache list -k fotmob- -L 5`.

## Pages

Settings → Pages → Source must be **GitHub Actions** (one-time setup). The site is at
`https://tudor-petre.github.io/soccer-safe-parlay-indicator/`, and its data at `…/data/board/index.json`.

## Forward-test ledger (SPEC 8.5)

Every run records the published legs and grades finished ones on the orphan branch `ledger`:
`legs/{New York kickoff date}.jsonl` (one row per leg) and `summary.json` (stats per model version).

- Read it: `git fetch origin ledger && git show origin/ledger:summary.json | less`, or browse the `ledger` branch on
  GitHub. The run report ends with a few `ledger …` lines: the baseline (every leg except thin ones; the line says
  how many thin legs were left out) and each class for the current `MODEL_VERSION`. Blocks for 1.0.0 and 1.1.0 in
  `summary.json` are marked "pre-empty-book rule (reference only)": compare against 1.2.0 onward. Yield there means one contract per leg (stake c, payout 1); `z … clustered` treats legs of one match
  as correlated, `naive` as independent.
- `ledger: FAILED - …` in the report: recording or grading raised; the site was still built and deployed. Run
  `uv run pytest`.
- `ledger push: FAILED` (warning on the run): the deploy is unaffected. The next run starts again from the branch as
  pushed and re-records every leg still before kickoff; snapshots taken only in the failed run are lost.
- `Check out ledger` failing means the branch lookup itself failed; the run skips the ledger rather than risk
  starting a new one.
- Run it locally: `uv run python -m sspi.refresh --leagues epl --ledger data/ledger` (writes a local ledger, not the
  branch).
