# Model changelog

`MODEL_VERSION` in `src/sspi/config.py` (semver) is stamped into `board/index.json` and every forward-test ledger
snapshot (SPEC 8.5), and the ledger's stats are grouped by it. Bump it on **any** change to a threshold,
`OPP_WEIGHT`, the shrinkage, a flag rule or a hit definition, and add an entry here. Minor = a change to how legs
are scored or classed; major = a new probability model; patch = a fix that changes no published number.

## 1.1.0 — 2026-12-09 (first ledgered version)
- Complement rule: shrinkage is computed only on the side with $h/n \ge 0.5$ and the other side is $1 - p$, for team
  legs, their opponent mirror and pooled legs, so a leg and its complement sum to 1 (SPEC 7.3).
- Player legs keep the one-sided formula (`shrink_one_sided`) for every $h/n$: they have no published complement.
- `p_adj` and `p_raw` are published at full precision (no rounding), so complements sum to 1 exactly.

## 1.0.0 — step 6/7 (never ledgered)
- First board: shrinkage toward 0.8 with $k = 10$ on both sides independently (the low side left unshrunk, so pairs
  summed to less than 1), opponent blend $w = 0.5$, thresholds and flags as in SPEC 6.3 and 7.5.
