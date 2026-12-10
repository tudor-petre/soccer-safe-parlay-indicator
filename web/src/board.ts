// Pure board logic for the main page (SPEC 9): ranking, filtering, Featured, badge colours.
// It only orders, hides and shows published legs; it never computes a probability (SPEC 3).

export type Source = { source: string; ok: boolean; message: string | null; fetched_at: string }
export type Team = { id: string; name: string; abbr: string; colour?: string }
export type Game = {
  id: string; league_id: string; league: string | null; kickoff: string; date: string
  home: Team; away: Team; venues: string[]
  polymarket?: string | null  // Polymarket event slug for live prices (SPEC 8.3)
}
export type Thresholds = { SAFE_P_MIN: number; MIN_HIT_RATE: number; MIN_GAMES: number; MAX_PRICE: number; LOW_P: number }
export type Index = {
  generated_at: string; model_version?: string; sources: Source[]
  dates: { date: string; games: number; legs: number }[]; games: Game[]
  thresholds?: Thresholds; major_leagues?: string[]
}
export type Contract = {
  venue: string; side: string; ask: number | null; spread: number | null; fetched_at: string
  market_id?: string; bid?: number | null; fee?: number | null; cost?: number | null
  live?: boolean  // price fetched in this browser (SPEC 8.3); otherwise the pipeline snapshot
}
export type Flag = { level: string; code: string; text: string }
export type Leg = {
  key: string; game: string; league: string; kickoff: string; label: string; kind: 'team' | 'pooled' | 'player'
  team: string | null; team_id: string | null; player: string | null; class: string
  p_adj: number; p_raw: number; n: number; team_h: number; team_n: number; opp_h: number | null; opp_n: number | null
  streak: number; last10: boolean[]; season_break: number | null
  // null on a thin leg with no usable price (SPEC 6.2): no chosen contract, no edge
  edge_adj: number | null; edge_raw?: number | null; best: number | null
  contracts: Contract[]; flags: Flag[]; flag: string | null
}
export type Day = { date: string; generated_at: string; legs: Leg[] }
export type View = 'safe' | 'risky'
export type Filters = { safeP: number; minHit: number; minGames: number; maxPrice: number }

// Pre-load placeholder for hooks only, never rendered: every view waits for index.json's own thresholds.
export const FALLBACK_THRESHOLDS: Thresholds = { SAFE_P_MIN: 0.75, MIN_HIT_RATE: 0.8, MIN_GAMES: 8, MAX_PRICE: 0.95, LOW_P: 0.2 }

export const leagueName = (g: Pick<Game, 'league' | 'league_id'>) => g.league ?? `League ${g.league_id}`

export const crossLeague = (l: Leg) => l.flags.some((f) => f.code === 'different_leagues')
export const longshot = (l: Leg, t: Thresholds) => l.p_adj < t.LOW_P
/** Edges that don't compare with the rest: shown greyed and ranked below them. */
export const demoted = (l: Leg, t: Thresholds) => crossLeague(l) || longshot(l, t)
export const demotedReason = (l: Leg, t: Thresholds) =>
  crossLeague(l) ? 'not comparable: records from different leagues' : longshot(l, t) ? 'longshot: model prior unreliable' : null

/** Edge ranking for every edge-ranked view: comparable legs by edge, then cross-league and longshot legs by edge. */
export function rank(legs: Leg[], t: Thresholds): Leg[] {
  return [...legs].sort((a, b) =>
    Number(demoted(a, t)) - Number(demoted(b, t)) || Number(a.edge_adj === null) - Number(b.edge_adj === null) ||
    (b.edge_adj ?? 0) - (a.edge_adj ?? 0) || a.key.localeCompare(b.key))
}

/** A published leg with no chosen contract: every ask is an empty book (SPEC 6.2), class thin. */
export const unpriced = (l: Leg) => l.best === null

/** The leg's chosen contract (cheapest usable all-in), or null on a thin leg with no usable price. */
export const chosen = <C extends Contract>(l: { best: number | null; contracts: C[] }): C | null =>
  l.best === null ? null : l.contracts[l.best] ?? null

export const ask = (l: Leg) => chosen(l)?.ask ?? null

/** Filters may only tighten the published thresholds (owner): each value is clamped to its published bound. */
export function clampFilters(f: Filters, t: Thresholds): Filters {
  const c = (x: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, x))
  return {
    safeP: c(f.safeP, t.SAFE_P_MIN, 1), minHit: c(f.minHit, t.MIN_HIT_RATE, 1),
    minGames: c(Math.round(f.minGames), t.MIN_GAMES, 20), maxPrice: c(f.maxPrice, 0.01, t.MAX_PRICE),
  }
}

export const defaultFilters = (t: Thresholds): Filters =>
  ({ safeP: t.SAFE_P_MIN, minHit: t.MIN_HIT_RATE, minGames: t.MIN_GAMES, maxPrice: t.MAX_PRICE })

/** Legs shown in a view. Safe: class safe; Risky adds class risky. thin and over_price never show.
 * A filter left at its published value checks nothing, so the defaults show exactly the published classes. */
export function visible(legs: Leg[], view: View, filters: Filters, t: Thresholds): Leg[] {
  const f = clampFilters(filters, t)
  return legs.filter((l) => {
    if (!(l.class === 'safe' || (view === 'risky' && l.class === 'risky'))) return false
    const a = ask(l)
    if (f.minGames > t.MIN_GAMES && l.n < f.minGames) return false
    if (f.maxPrice < t.MAX_PRICE && (a === null || a > f.maxPrice)) return false
    if (l.class !== 'safe') return true  // risky legs fail the safe rule by definition
    if (f.safeP > t.SAFE_P_MIN && l.p_adj < f.safeP) return false
    return !(f.minHit > t.MIN_HIT_RATE && l.p_raw < f.minHit)
  })
}

/** Featured: the best safe leg with a positive edge and no orange or red flag (so no different_leagues or
 * big_edge), or null ("no featured leg today"). */
export const serious = (l: Leg) => l.flags.some((f) => f.level === 'orange' || f.level === 'red')

export function featured(legs: Leg[], t: Thresholds): Leg | null {
  return rank(legs.filter((l) => l.class === 'safe' && !serious(l) && l.edge_adj !== null && l.edge_adj > 0), t)[0] ?? null
}

/** A game row's best edge, with Featured's flag rule: the first ranked leg without an orange or red flag. If every
 * leg has one, the top-ranked leg comes back greyed (shown with its flag dot). `ranked` must already be rank()ed. */
export function bestEdge(ranked: Leg[]): { leg: Leg; greyed: boolean } | null {
  const ok = ranked.find((l) => !serious(l))
  return ok ? { leg: ok, greyed: false } : ranked[0] ? { leg: ranked[0], greyed: true } : null
}

export function hue(id: string): number {
  let h = 2166136261  // FNV-1a
  for (const c of id) h = Math.imul(h ^ c.charCodeAt(0), 16777619)
  return (h >>> 0) % 360
}

const hueGap = (a: number, b: number) => Math.min(Math.abs(a - b), 360 - Math.abs(a - b))

/** Badge colours for one game: the published colour, else a hash hue dark enough for white text.
 * If both hues are within 30 degrees, the away team's hue is turned half way round the wheel. */
export function pairColours(home: Team, away: Team): [string, string] {
  const hh = hue(home.id)
  let ha = hue(away.id)
  if (hueGap(hh, ha) < 30) ha = (hh + 180) % 360
  const css = (h: number) => `hsl(${h} 60% 30%)`
  return [home.colour ?? css(hh), away.colour ?? css(ha)]
}

/** "HH:MM" in New York time. */
export function etTime(iso: string): string {
  return new Intl.DateTimeFormat('en-GB', { timeZone: 'America/New_York', hour: '2-digit', minute: '2-digit' })
    .format(new Date(iso))
}

/** "live 12:04" or "snapshot 11:40" (New York time) for one contract's price (SPEC 8.3). */
export const priceTime = (c: Contract) => `${c.live ? 'live' : 'snapshot'} ${etTime(c.fetched_at)}`

/** The row's leg count. `onPage` is what the match page lists; when the current view or filters hide all of them the
 * row says so instead of "no legs" (the match page always lists Risky legs at the published thresholds). */
export function legCount(shown: number, onPage: number, view: View): { text: string; title?: string } {
  if (shown) return { text: `${shown} leg${shown > 1 ? 's' : ''}` }
  if (!onPage) return { text: 'no legs' }
  return view === 'safe'
    ? { text: `${onPage} risky`, title: 'No safe legs here; switch to Risky or open the match to see them' }
    : { text: `${onPage} filtered out`, title: 'Your filters hide these legs; the match page lists them' }
}
