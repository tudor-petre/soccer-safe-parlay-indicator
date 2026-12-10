# Model changelog

`MODEL_VERSION` in `src/sspi/config.py` (semver) is stamped into `board/index.json` and every forward-test ledger
snapshot (SPEC 8.5), and the ledger's stats are grouped by it. Bump it on **any** change to a threshold,
`OPP_WEIGHT`, the shrinkage, a flag rule or a hit definition, and add an entry here. Minor = a change to how legs
are scored or classed; major = a new probability model; patch = a fix that changes no published number.

## 1.2.0 — 2026-12-10 (empty-book rule)
- A contract has no usable price when its spread is above 0.50 (`NO_PRICE_SPREAD`), or its ask is ≥ 0.95
  (`NO_PRICE_ASK`) with no bid on its side (SPEC 6.2). It is never the chosen contract.
- A leg with asks but no usable contract is class `thin`, with no chosen contract (`best`, `edge_adj`, `edge_raw`
  null) and a grey `no_usable_price` flag. Before: such legs were priced at their empty-book ask (e.g. 20+ Kalshi
  "3+ goals" player legs on 2026-12-09 at YES ask 0.98 with no bid, $p_{\text{adj}} = 0$) and classed `over_price`.
- Ledger: snapshots also store the chosen contract's ask, bid and spread. Stats leave every thin leg out (baseline,
  classes, groups) and count them as `thin_excluded`; the 1.0.0 and 1.1.0 blocks are marked
  "pre-empty-book rule (reference only)".
- Live prices: a leg whose live contracts are all empty books keeps its snapshot and shows "no usable live price".

## 1.1.0 — 2026-12-09 (first ledgered version)
- Complement rule: shrinkage is computed only on the side with $h/n \ge 0.5$ and the other side is $1 - p$, for team
  legs, their opponent mirror and pooled legs, so a leg and its complement sum to 1 (SPEC 7.3).
- Player legs keep the one-sided formula (`shrink_one_sided`) for every $h/n$: they have no published complement.
- `p_adj` and `p_raw` are published at full precision (no rounding), so complements sum to 1 exactly.

## 1.0.0 — step 6/7 (never ledgered)
- First board: shrinkage toward 0.8 with $k = 10$ on both sides independently (the low side left unshrunk, so pairs
  summed to less than 1), opponent blend $w = 0.5$, thresholds and flags as in SPEC 6.3 and 7.5.
