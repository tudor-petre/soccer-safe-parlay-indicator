// Match file (site/data/match/{id}.json) types and pure helpers for the match page and leg detail (SPEC 9).
// They resolve and count published hits; they never compute a probability (SPEC 3). Fields added in step 9
// (values, components, h2h) are optional so files deployed before it still render.
import type { Contract, Game, Leg } from './board'

export type Row = {
  date: string; opponent: string; ha: 'H' | 'A'; competition: string | null
  score: string | null; ht: string | null; corners?: string; aet?: boolean
}
export type Window = { refs: [number, number][]; hits: boolean[]; values?: string[] }
export type DetailContract = Contract & { market_id?: string; label?: string; bid: number | null; fee: number | null; cost: number | null; rules?: number }
export type DetailLeg = Omit<Leg, 'contracts'> & {
  family: string; period: string | null; line: number | null; side: string; edge_raw?: number | null
  contracts: DetailContract[]
  window: { team: Window; opp?: Window }; missing: Record<string, number>
  components?: { team_s: number; opp_s: number; w: number }
}
export type FormMetric = { hits: boolean[]; h: number; n: number }
export type MatchFile = {
  game: Game; matches: [Row[], Row[]]; rules: string[]; legs: DetailLeg[]
  form: Record<string, Record<string, FormMetric>>; h2h?: [number, number][]
}
export type WindowRow = Row & { hit: boolean; value: string | null; team: 0 | 1 }

/** A window's refs resolved to table rows, newest first, with the hit and the value compared with the line.
 * Without published values (older files) `value` is null and the row's score is shown instead. */
export function windowRows(file: MatchFile, w: Window): WindowRow[] {
  return w.refs.flatMap(([t, i], k) => {
    const row = file.matches[t]?.[i]
    return row ? [{ ...row, hit: w.hits[k], value: w.values?.[k] ?? null, team: t as 0 | 1 }] : []
  })
}

export type Tally = { name: string; h: number; n: number }

/** Hits per competition (most matches first) and at home / away. */
export function splitWindow(rows: WindowRow[]): { byCompetition: Tally[]; home: Tally; away: Tally } {
  const comp = new Map<string, Tally>()
  const home = { name: 'Home', h: 0, n: 0 }
  const away = { name: 'Away', h: 0, n: 0 }
  for (const r of rows) {
    const name = r.competition ?? 'Unknown competition'
    const c = comp.get(name) ?? { name, h: 0, n: 0 }
    comp.set(name, c)
    for (const t of [c, r.ha === 'H' ? home : away]) { t.n++; if (r.hit) t.h++ }
  }
  return { byCompetition: [...comp.values()].sort((a, b) => b.n - a.n || a.name.localeCompare(b.name)), home, away }
}

/** Head-to-head rows (results only), or null when the file predates the h2h field. */
export function h2hRows(file: MatchFile): (Row & { team: 0 | 1 })[] | null {
  if (!file.h2h) return null
  return file.h2h.flatMap(([t, i]) => {
    const row = file.matches[t]?.[i]
    return row ? [{ ...row, team: t as 0 | 1 }] : []
  })
}

/** "3 matches missing corners" from the published missing counts (keys are already field names in words). */
export const missingText = (m: Record<string, number>) =>
  Object.entries(m).map(([k, n]) => `${n} match${n > 1 ? 'es' : ''} missing ${k}`)

/** Plain words for each flag code (SPEC 7.5); the published text adds the numbers. */
export const FLAG_HELP: Record<string, string> = {
  different_leagues: "The two teams' records come mostly from different leagues, so their hit rates don't measure the same thing. The leg is risky at most.",
  big_edge: 'The edge is unusually large. A gap that big is more often a hole in the model than a mispriced market.',
  opp_disagree: "The team's own record and the opponent's mirror disagree by 30 points or more; the blended probability hides that conflict.",
  congestion: 'A team involved played very recently, so rotation or fatigue may matter.',
  wide_spread: 'The gap between the best bid and ask is wide, so the price is less reliable.',
  small_sample: 'Fewer than 10 matches in the window, so the hit rate can swing a lot.',
  home_away: "The team's hit rate at home and away differs by more than 20 points.",
  lineup_not_checked: "Upcoming lineups aren't fetched yet, so this player may not start.",
  own_goal_rule: "Kalshi's rules don't say whether own goals count; the hit rate leaves them out.",
}

/** A table row (seen from `team`) as a result: home side first, score flipped back from the team's view. */
export function resultLine(row: Row, team: string): { home: string; away: string; score: string | null } {
  const flip = (s: string | null) => s && s.split('-').reverse().join('-')
  return row.ha === 'H' ? { home: team, away: row.opponent, score: row.score }
    : { home: row.opponent, away: team, score: flip(row.score) }
}
