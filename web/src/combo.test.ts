// Combo checker (SPEC 10, step 11) on synthetic legs: hash, resolving, refusal, warnings, live prices flowing in.
import { createElement } from 'react'
import { renderToString } from 'react-dom/server'
import { expect, test } from 'vitest'
import { FALLBACK_THRESHOLDS as T, type Day, type Game, type Leg } from './board'
import { ORDER, check, nextKickoff, pastedCombo, readCombo, resolve, tags, withCombo, withComboItems } from './combo'
import { ComboPanel } from './ComboPanel'
import { type LiveState, applyLive, liveItems } from './live'
import { combo } from './pricing'
import { DISCLAIMER } from './site'

const NOW = Date.parse('2026-12-12T12:00:00Z')
const SNAP = '2026-12-12T11:50:00Z'

function game(id: string, o: Partial<Game> = {}): Game {
  return {
    id, league_id: '47', league: 'Premier League', kickoff: '2026-12-12T15:00:00Z', date: '2026-12-12',
    home: { id: `${id}h`, name: `Home${id}`, abbr: 'HOM' }, away: { id: `${id}a`, name: `Away${id}`, abbr: 'AWY' },
    venues: ['polymarket'], polymarket: `slug-${id}`, ...o,
  }
}

function leg(key: string, o: Partial<Leg> = {}): Leg {
  return {
    key, game: key.split('|')[0], league: '47', kickoff: '2026-12-12T15:00:00Z', label: key, kind: 'team',
    team: 'X', team_id: '1', player: null, class: 'safe', p_adj: 0.8, p_raw: 0.85, n: 20, team_h: 17, team_n: 20,
    opp_h: 17, opp_n: 20, streak: 3, last10: [], season_break: null, edge_adj: 0.0853, best: 0, flags: [], flag: null,
    contracts: [{ venue: 'polymarket', side: 'yes', market_id: `pm-${key}`, ask: 0.7, bid: 0.69, spread: 0.01,
                  fee: 0.0231, cost: 0.7231, fetched_at: SNAP }],
    ...o,
  }
}

const games = new Map(['1', '2', '3', '9'].map((id) => [id, game(id)]))
games.set('9', game('9', { date: '2026-12-13', kickoff: '2026-12-13T15:00:00Z' }))
const render = (props: Parameters<typeof ComboPanel>[0]) => renderToString(createElement(ComboPanel, props)).replace(/<!-- -->/g, '')
const day = (date: string, legs: Leg[]): { day: Day } => ({ day: { date, generated_at: SNAP, legs } })

test('hash: round trip on any route, keys with | , and accents, other params kept', () => {
  const keys = ['1|full|winner|home||yes', '2|full|player_goal|||yes|polymarket|josé, jr']
  const h = withCombo('#/match/1?tab=form', keys)
  expect(h.startsWith('#/match/1?tab=form&combo=')).toBe(true)
  expect(readCombo(h)).toEqual(keys)
  expect(readCombo(withCombo('#/', keys))).toEqual(keys)
  expect(withCombo(h, [])).toBe('#/match/1?tab=form')
  expect(withCombo('', [])).toBe('#/')
  expect(readCombo('#/?combo=a,a,,b')).toEqual(['a', 'b'])
})

test('resolve: drops unknown, kicked-off and unpublished keys; waits while loading; keeps keys on a load error', () => {
  const started = new Map(games).set('3', game('3', { kickoff: '2026-12-12T11:00:00Z' }))
  const keys = ['1|a', '1|gone', '7|x', '3|a', '9|a']
  const loading = resolve(keys, started, { '2026-12-12': day('2026-12-12', [leg('1|a')]) }, NOW)
  expect(loading.legs.map((l) => l.key)).toEqual(['1|a'])
  expect(loading.dropped).toEqual([
    { key: '1|gone', reason: 'no longer published' }, { key: '7|x', reason: 'no longer published' }, { key: '3|a', reason: 'kicked off' },
  ])
  expect(loading.pending).toEqual(['9|a'])  // another date, file not loaded yet: not dropped
  const thin = { ...leg('1|t', { class: 'thin' }), best: null as unknown as number }
  expect(resolve(['1|t'], started, { '2026-12-12': day('2026-12-12', [thin]) }, NOW).dropped)
    .toEqual([{ key: '1|t', reason: 'no usable price' }])
  const failed = resolve(['9|a'], started, { '2026-12-13': { error: 'HTTP 500' } }, NOW)
  expect(failed.pending).toEqual(['9|a'])
  expect(failed.errors[0]).toContain('HTTP 500')
  expect(failed.dropped).toEqual([])
  expect(resolve(keys, null, {}, NOW).pending).toEqual(keys)  // index not loaded: nothing dropped
})

test('same-match legs: refused, match named, nothing computed', () => {
  const c = check([leg('1|a'), leg('1|b'), leg('2|a')], games, T)
  expect(c.refused).toEqual(['Home1 v Away1'])
  expect(c.numbers).toBeNull()
  const html = render({
    legs: [leg('1|a'), leg('1|b')], games, t: T, pending: 0, errors: [], dropped: [], onUntick: () => {}, onClear: () => {},
  })
  expect(html).toContain('Legs from the same match are correlated; combined probability not computed (Home1 v Away1)')
  expect(html).not.toContain('P(all)')
  expect(html).toContain(DISCLAIMER)
})

test('different matches: numbers are pricing.combo of the chosen contracts', () => {
  const legs = [leg('1|a'), leg('2|a', { p_adj: 0.9 }), leg('3|a', { p_adj: 0.85 })]
  const c = check(legs, games, T)
  expect(c.refused).toEqual([])
  expect(c.numbers).toEqual(combo(legs.map((l) => ({ p_adj: l.p_adj, ask: 0.7, spread: 0.01, cost: 0.7231 }))))
  expect(c.notComparable).toBe(false)
  const html = render({
    legs, games, t: T, pending: 0, errors: [], dropped: [{ key: '7|x', reason: 'kicked off' }], onUntick: () => {}, onClear: () => {},
  })
  expect(html).toContain('assumes independent matches')
  expect(html).toContain('price of the equivalent parlay')
  expect(html).toContain('1 leg removed from the link: kicked off')
  expect(html).not.toMatch(/fair|multiplier|buying every leg/i)
  expect(html).toContain(DISCLAIMER)
})

test('warnings: each tag carried over, worst in the header, not comparable, snapshot cost note', () => {
  const cross = { flags: [{ level: 'orange', code: 'different_leagues', text: '' }] }
  const legs = [
    leg('1|a', { class: 'risky' }), { ...leg('2|a'), above_max: true }, { ...leg('3|a'), stale: true },
    { ...leg('9|a'), no_live_ask: true },
  ]
  let c = check(legs, games, T)
  expect(c.tags['1|a']).toEqual(['risky'])
  expect(c.tags['9|a']).toEqual(['no_live_ask'])
  expect(c.worst).toBe('no_live_ask')
  expect(c.snapshotCost).toBe(true)
  expect(c.notComparable).toBe(false)
  c = check([...legs.slice(0, 3), leg('9|a', { p_adj: 0.1 })], games, T)
  expect(c.worst).toBe('longshot')
  expect(c.notComparable).toBe(true)
  c = check([leg('1|a', cross), leg('2|a', { p_adj: 0.1 })], games, T)
  expect(c.worst).toBe('cross_league')
  expect(ORDER).toEqual(['cross_league', 'longshot', 'no_live_ask', 'no_usable_live', 'stale', 'above_max', 'risky'])
  expect(tags({ ...leg('1|a', { class: 'risky' }), stale: true, above_max: true }, T)).toEqual(['stale', 'above_max', 'risky'])
  c = check([leg('1|a'), { ...leg('2|a'), no_usable_live: true }], games, T)  // empty live books: like no live ask
  expect(c.tags['2|a']).toEqual(['no_usable_live'])
  expect(c.worst).toBe('no_usable_live')
  expect(c.snapshotCost).toBe(true)
})

test('live prices flow into the combo; unfetched legs show their snapshot time', () => {
  const legs = [leg('1|a'), leg('2|a')]
  const st: LiveState = { games: { '1': { status: 'live', at: '2026-12-12T12:00:00.000Z',
    markets: { 'pm-1|a': { yes_ask: 0.6, yes_bid: 0.58, no_ask: 0.42, coef: 0.11 } } } }, failed: null }
  const before = check(applyLive(legs, { games: {}, failed: null }, T.MAX_PRICE), games, T).numbers!
  const priced = applyLive(legs, st, T.MAX_PRICE)
  const after = check(priced, games, T).numbers!
  expect(after.cost).toBeCloseTo(0.6264 * 0.7231, 12)  // 0.60 + 0.11*0.6*0.4 = 0.6264
  expect(after.cost).toBeLessThan(before.cost)
  expect(after.mid).toBeCloseTo(0.59 * 0.695, 12)  // live spread 0.02, never the snapshot's 0.01
  const html = render({
    legs: priced, games, t: T, pending: 0, errors: [], dropped: [], onUntick: () => {}, onClear: () => {},
  })
  expect(html.match(/snapshot \d\d:\d\d/g)).toHaveLength(1)  // only the unfetched leg (2|a)
})

test('a live-repriced NO leg takes its spread from the live book: mid = 1 - (YES ask + YES bid)/2', () => {
  const no = leg('1|n', { contracts: [{ venue: 'polymarket', side: 'no', market_id: 'pm-1|n', ask: 0.2, spread: 0.01, cost: 0.2176, fetched_at: SNAP }] })
  const st: LiveState = { games: { '1': { status: 'live', at: '2026-12-12T12:00:00.000Z',
    markets: { 'pm-1|n': { yes_ask: 0.85, yes_bid: 0.79, no_ask: 0.21, coef: 0.11 } } } }, failed: null }
  const [l] = applyLive([no], st, T.MAX_PRICE)
  expect(l.contracts[0].spread).toBe(0.06)
  expect(check([l], games, T).numbers!.mid).toBeCloseTo(1 - (0.85 + 0.79) / 2, 12)
})

test('games of ticked legs join the live queue (another date too), deduped, kicked off left out', () => {
  const view = liveItems([games.get('1')!], NOW)
  const started = new Map(games).set('3', game('3', { kickoff: '2026-12-12T11:00:00Z' }))
  const items = withComboItems(view, ['1|a', '9|a', '9|b', '3|a', '7|x'], started, NOW)
  expect(items.map((i) => i.id)).toEqual(['1', '9'])
  expect(items[1]).toEqual({ id: '9', slug: 'slug-9', kickoff: '2026-12-13T15:00:00Z' })
  expect(withComboItems(view, [], games, NOW)).toBe(view)
})

test('pasted combo link: a new hash with other combo keys replaces the ticks; in-app links and our own writes do not', () => {
  const mine = withCombo('#/', ['1|a', '2|b'])
  expect(pastedCombo(mine, mine, ['1|a', '2|b'])).toBeNull()  // the hash the app wrote
  expect(pastedCombo('#/match/1', mine, ['1|a', '2|b'])).toBeNull()  // in-app link: ticks kept
  expect(pastedCombo('#/?combo=2%7Cb,1%7Ca', mine + 'x', ['1|a', '2|b'])).toBeNull()  // same keys, other order
  expect(pastedCombo(withCombo('#/skipped', ['3|c']), mine, ['1|a', '2|b'])).toEqual(['3|c'])
  expect(pastedCombo('#/?combo=', mine, ['1|a'])).toEqual([])  // an empty combo link clears them
})

test('nextKickoff: the soonest ticked kickoff still ahead, so the combo re-checks when it passes', () => {
  const games = new Map([['1', game('1', { kickoff: '2026-12-12T15:00:00Z' })], ['2', game('2', { kickoff: '2026-12-12T13:00:00Z' })],
    ['3', game('3', { kickoff: '2026-12-12T11:00:00Z' })]])
  expect(nextKickoff(['1|a', '2|a', '3|a', '9|a'], games, NOW)).toBe(Date.parse('2026-12-12T13:00:00Z'))
  expect(nextKickoff(['3|a'], games, NOW)).toBeNull()
  // once that kickoff passes, resolve drops the leg
  const day: Day = { date: '2026-12-12', generated_at: SNAP, legs: [leg('2|a')] }
  expect(resolve(['2|a'], games, { '2026-12-12': { day } }, Date.parse('2026-12-12T13:00:01Z')).dropped)
    .toEqual([{ key: '2|a', reason: 'kicked off' }])
})
