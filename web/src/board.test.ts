// Synthetic legs only (SPEC 3).
import { expect, test } from 'vitest'
import { FALLBACK_THRESHOLDS as T, ask, bestEdge, clampFilters, defaultFilters, featured, hue, pairColours, rank, visible, type Leg } from './board'

const CROSS = { level: 'orange', code: 'different_leagues', text: 'records from different leagues: A vs B' }

function leg(key: string, o: Partial<Leg> = {}): Leg {
  return {
    key, game: 'g1', league: '47', kickoff: '2026-12-12T15:00:00+00:00', label: key, kind: 'team',
    team: 'Northfield', team_id: '10', player: null, class: 'safe', p_adj: 0.8, p_raw: 0.85, n: 20,
    team_h: 17, team_n: 20, opp_h: 17, opp_n: 20, streak: 3, last10: [], season_break: null, edge_adj: 0.02,
    best: 0, contracts: [{ venue: 'kalshi', side: 'yes', ask: 0.7, spread: 0.01, fetched_at: '2026-12-12T12:00:00Z' }],
    flags: [], flag: null, ...o,
  }
}

test('rank: cross-league and longshot legs sort below the rest, each part by edge', () => {
  const legs = [
    leg('cross-big', { edge_adj: 0.2, flags: [CROSS] }),
    leg('low', { edge_adj: -0.01 }),
    leg('longshot', { edge_adj: 0.15, p_adj: 0.1 }),
    leg('high', { edge_adj: 0.05 }),
    leg('cross-small', { edge_adj: 0.01, flags: [CROSS] }),
  ]
  expect(rank(legs, T).map((l) => l.key)).toEqual(['high', 'low', 'cross-big', 'longshot', 'cross-small'])
})

test('rank: p_adj exactly at LOW_P is not a longshot', () => {
  expect(rank([leg('a', { p_adj: 0.2, edge_adj: 0 }), leg('b', { edge_adj: 0.1, p_adj: 0.19 })], T).map((l) => l.key))
    .toEqual(['a', 'b'])
})

test('a thin leg with no usable price (best and edges null) ranks last, has no ask and is never featured', () => {
  const thin = leg('thin', { class: 'safe', best: null, edge_adj: null, edge_raw: null })
  expect(rank([thin, leg('neg', { edge_adj: -0.3 }), leg('pos')], T).map((l) => l.key)).toEqual(['pos', 'neg', 'thin'])
  expect(ask(thin)).toBeNull()
  expect(featured([thin], T)).toBeNull()
})

test('visible: Safe shows safe only, Risky adds risky; thin and over_price never show', () => {
  const legs = ['safe', 'risky', 'thin', 'over_price'].map((c) => leg(c, { class: c }))
  const f = defaultFilters(T)
  expect(visible(legs, 'safe', f, T).map((l) => l.key)).toEqual(['safe'])
  expect(visible(legs, 'risky', f, T).map((l) => l.key)).toEqual(['safe', 'risky'])
})

test('visible: at the published defaults every safe leg shows, even an obscure-league one under SAFE_P_MIN', () => {
  expect(visible([leg('obscure', { p_adj: 0.74 })], 'safe', defaultFilters(T), T)).toHaveLength(1)
})

test('visible: tightened filters hide legs; risky legs answer only to games and price', () => {
  const legs = [
    leg('ok', { p_adj: 0.85, p_raw: 0.9, n: 15 }),
    leg('low-p', { p_adj: 0.78 }),
    leg('low-hit', { p_adj: 0.85, p_raw: 0.82 }),
    leg('few', { p_adj: 0.85, p_raw: 0.9, n: 9 }),
    leg('dear', { p_adj: 0.85, p_raw: 0.9, contracts: [{ venue: 'kalshi', side: 'yes', ask: 0.92, spread: 0, fetched_at: '' }] }),
    leg('risky', { class: 'risky', p_adj: 0.3, p_raw: 0.3, n: 15 }),
  ]
  const f = { safeP: 0.8, minHit: 0.85, minGames: 10, maxPrice: 0.9 }
  expect(visible(legs, 'risky', f, T).map((l) => l.key)).toEqual(['ok', 'risky'])
})

test('clampFilters: filters only tighten, never loosen past the published bound', () => {
  expect(clampFilters({ safeP: 0.5, minHit: 0.6, minGames: 3, maxPrice: 0.99 }, T))
    .toEqual({ safeP: 0.75, minHit: 0.8, minGames: 8, maxPrice: 0.95 })
  expect(clampFilters({ safeP: 0.9, minHit: 0.95, minGames: 12.4, maxPrice: 0.5 }, T))
    .toEqual({ safeP: 0.9, minHit: 0.95, minGames: 12, maxPrice: 0.5 })
})

test('featured: best safe same-league leg with positive edge', () => {
  const legs = [
    leg('cross', { edge_adj: 0.2, flags: [CROSS] }),
    leg('risky', { class: 'risky', edge_adj: 0.3 }),
    leg('good', { edge_adj: 0.04 }),
    leg('better', { edge_adj: 0.06 }),
  ]
  expect(featured(legs, T)?.key).toBe('better')
})

test('featured: a big_edge (orange) leg is skipped for a smaller unflagged one; red is skipped too', () => {
  const legs = [
    leg('big', { edge_adj: 0.12, flags: [{ level: 'orange', code: 'big_edge', text: 'unusually large edge +0.12' }] }),
    leg('red', { edge_adj: 0.09, flags: [{ level: 'red', code: 'injured', text: 'listed injured' }] }),
    leg('plain', { edge_adj: 0.03, flags: [{ level: 'yellow', code: 'small_sample', text: 'only 9 matches' }] }),
  ]
  expect(featured(legs, T)?.key).toBe('plain')
})

test('featured: none when no safe same-league leg has edge > 0', () => {
  expect(featured([leg('zero', { edge_adj: 0 }), leg('cross', { edge_adj: 0.1, flags: [CROSS] })], T)).toBeNull()
  expect(featured([], T)).toBeNull()
})

test('pairColours: similar hues in one game are pulled apart; a published colour wins', () => {
  const ids = Array.from({ length: 400 }, (_, i) => String(i))
  const a = ids[0]
  const b = ids.find((x) => x !== a && Math.min(Math.abs(hue(x) - hue(a)), 360 - Math.abs(hue(x) - hue(a))) < 30)!
  const [home, away] = pairColours({ id: a, name: 'A', abbr: 'AAA' }, { id: b, name: 'B', abbr: 'BBB' })
  expect(home).toBe(`hsl(${hue(a)} 60% 30%)`)
  expect(away).toBe(`hsl(${(hue(a) + 180) % 360} 60% 30%)`)
  expect(pairColours({ id: a, name: 'A', abbr: 'AAA', colour: '#123456' }, { id: b, name: 'B', abbr: 'BBB' })[0])
    .toBe('#123456')
})

test('bestEdge: the Featured flag rule, first ranked leg without an orange or red flag', () => {
  const red = { level: 'red', code: 'x', text: 'x' }
  const ranked = rank([leg('big', { edge_adj: 0.2, flags: [{ ...CROSS, code: 'big_edge' }] }), leg('ok', { edge_adj: 0.03 }),
    leg('yellow', { edge_adj: 0.05, flags: [{ level: 'yellow', code: 'congestion', text: '' }] })], T)
  expect(bestEdge(ranked)).toEqual({ leg: ranked.find((l) => l.key === 'yellow'), greyed: false })   // yellow still counts
  const flagged = rank([leg('a', { edge_adj: 0.01, flags: [red] }), leg('b', { edge_adj: 0.09, flags: [CROSS] })], T)
  expect(bestEdge(flagged)).toEqual({ leg: flagged[0], greyed: true })   // none qualify: top-ranked, greyed
  expect(bestEdge([])).toBeNull()
})
