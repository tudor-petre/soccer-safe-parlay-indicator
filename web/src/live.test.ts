// Live price layer (SPEC 8.3) on synthetic legs and a mocked fetch: no live calls.
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { FALLBACK_THRESHOLDS as T, type Leg, featured, rank } from './board'
import {
  type Item, type LiveEvent, type LiveState, applyLive, effective, fetchEvent, liveItems, reduce, runQueue,
} from './live'
import type { Quote } from './pricing'

const NOW = Date.parse('2026-12-12T12:00:00Z')
const LATER = '2026-12-12T15:00:00Z'
beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(NOW) })
afterEach(() => { vi.useRealTimers() })

const item = (id: string, kickoff = LATER): Item => ({ id, slug: `slug-${id}`, kickoff })
const empty: LiveState = { games: {}, failed: null }

function leg(key: string, o: Partial<Leg> = {}): Leg {
  return {
    key, game: 'g1', league: '47', kickoff: LATER, label: key, kind: 'team', team: 'Northfield', team_id: '10',
    player: null, class: 'safe', p_adj: 0.8, p_raw: 0.85, n: 20, team_h: 17, team_n: 20, opp_h: 17, opp_n: 20,
    streak: 3, last10: [], season_break: null, edge_adj: 0, best: 0, flags: [], flag: null,
    contracts: [{ venue: 'kalshi', side: 'yes', ask: 0.7, spread: 0.01, fetched_at: '2026-12-12T11:50:00Z', cost: 0.7147 }],
    ...o,
  }
}

// Kalshi 0.70 -> 0.7147 is chosen at the snapshot (Polymarket 0.75 -> 0.770625); edge 0.8 - 0.7147 = 0.0853
const both = (key: string, game = 'g1', o: Partial<Leg> = {}) => leg(key, {
  game, edge_adj: 0.0853, edge_raw: 0.1353, best: 1,
  contracts: [
    { venue: 'polymarket', side: 'yes', market_id: `pm-${key}`, ask: 0.75, bid: 0.73, spread: 0.02, fee: 0.020625, cost: 0.770625, fetched_at: '2026-12-12T11:50:00Z' },
    { venue: 'kalshi', side: 'yes', ask: 0.7, bid: 0.69, spread: 0.01, fee: 0.0147, cost: 0.7147, fetched_at: '2026-12-12T11:50:00Z' },
  ],
  ...o,
})

const quote = (yes_ask: number, yes_bid = yes_ask - 0.01): Quote => ({ yes_ask, yes_bid, no_ask: 1 - yes_bid, coef: 0.11 })
const liveState = (markets: Record<string, Quote>, at = '2026-12-12T12:00:00.000Z', game = 'g1'): LiveState =>
  ({ games: { [game]: { status: 'live', at, markets } }, failed: null })

/** Runs a queue to the end with fake timers, folding its events with the hook's reducer. */
async function run(items: Item[], fetchOne: (slug: string, s: AbortSignal) => Promise<Record<string, Quote>>,
                   ac = new AbortController(), start: LiveState = empty) {
  let st = start
  const events: LiveEvent[] = []
  const p = runQueue(items, fetchOne, ac.signal, (e) => { events.push(e); st = reduce(st, e) })
  await vi.runAllTimersAsync()
  await p
  return { st, events }
}

test('queue: one request at a time, starts at least 2 s apart', async () => {
  const starts: number[] = []
  const slow = async (slug: string) => { starts.push(Date.now()); await new Promise((r) => setTimeout(r, 500)); return { [slug]: quote(0.6) } }
  const { st } = await run([item('a'), item('b'), item('c')], slow)
  expect(starts.map((t) => t - NOW)).toEqual([0, 2000, 4000])
  expect(Object.values(st.games).map((g) => g.status)).toEqual(['live', 'live', 'live'])
})

test('queue: a view change aborts the request in flight and starts no more', async () => {
  const ac = new AbortController()
  const seen: AbortSignal[] = []
  const hang = (_: string, s: AbortSignal) => { seen.push(s); setTimeout(() => ac.abort(), 100); 
    // like fetch: never answers on its own, rejects when its signal aborts
    return new Promise<Record<string, Quote>>((_, rej) => s.addEventListener('abort', () => rej(new DOMException('aborted', 'AbortError')))) }
  const p = runQueue([item('a'), item('b')], hang, ac.signal, () => {})
  await vi.advanceTimersByTimeAsync(5000)
  await p
  expect(seen).toHaveLength(1)
  expect(seen[0].aborted).toBe(true)
  // the hook then drops the unfinished games, so they are fetched again when they come back into view
  const st = reduce({ games: { a: { status: 'loading' }, b: { status: 'queued' } }, failed: null }, { type: 'drop', ids: ['a', 'b'] })
  expect(st.games).toEqual({})
})

test('queue: games that have kicked off are skipped, also one that kicks off while queued', async () => {
  const fetched: string[] = []
  const ok = async (slug: string) => { fetched.push(slug); return {} }
  const { st } = await run([item('past', '2026-12-12T11:00:00Z'), item('a'), item('soon', '2026-12-12T12:00:01Z')], ok)
  expect(fetched).toEqual(['slug-a'])
  expect(st.games.past).toEqual({ status: 'snapshot', reason: 'kicked off' })
  expect(st.games.soon).toEqual({ status: 'snapshot', reason: 'kicked off' })
  expect(liveItems([{ id: 'x', kickoff: '2026-12-12T11:00:00Z', polymarket: 's' }, { id: 'y', kickoff: LATER, polymarket: null },
    { id: 'z', kickoff: LATER, polymarket: 'z-slug' }])).toEqual([{ id: 'z', slug: 'z-slug', kickoff: LATER }])
})

test('board scope: at most 30 games, in the given (rank) order', () => {
  const games = Array.from({ length: 40 }, (_, i) => ({ id: `g${i}`, kickoff: LATER, polymarket: `s${i}` }))
  expect(liveItems(games).map((i) => i.id)).toEqual(games.slice(0, 30).map((g) => g.id))
})

test('fetchEvent reads the fields the pipeline reads and drops closed markets', async () => {
  const body = { event: { markets: [
    { slug: 'm1', bestAskQuote: { value: '0.62' }, bestBidQuote: { value: '0.60' }, feeCoefficient: 0.11,
      marketSides: [{ long: true, quote: { value: '0.62' } }, { long: false, quote: { value: '0.40' } }] },
    { slug: 'm2', bestAskQuote: { value: '0.5' }, feeCoefficient: 0.11, marketSides: [{ long: false }] },
    { slug: 'gone', closed: true, bestAskQuote: { value: '0.5' } },
  ] } }
  const f = vi.fn(async (_url: string) => new Response(JSON.stringify(body)))
  const got = await fetchEvent('epl-a-b', new AbortController().signal, f as unknown as typeof fetch)
  expect(f.mock.calls[0][0]).toBe('https://gateway.polymarket.us/v1/events/slug/epl-a-b')
  expect(got).toEqual({ m1: { yes_ask: 0.62, yes_bid: 0.6, no_ask: 0.4, coef: 0.11 }, m2: { yes_ask: 0.5, yes_bid: null, no_ask: null, coef: 0.11 } })
})

/** A mocked gateway: per slug a response, or 'reject' for a refused fetch (CORS, network). */
function gateway(answers: Record<string, number | 'reject' | Record<string, unknown>[]>) {
  return (slug: string, s: AbortSignal) => fetchEvent(slug, s, (async (url: string) => {
    const a = answers[url.split('/').pop()!]
    if (a === 'reject') throw new TypeError('Failed to fetch')
    if (typeof a === 'number') return new Response('oops', { status: a })
    return new Response(JSON.stringify({ event: { markets: a } }))
  }) as unknown as typeof fetch)
}
const mk = (slug: string, ask: number) => ({ slug, bestAskQuote: { value: ask }, bestBidQuote: { value: ask - 0.01 }, feeCoefficient: 0.11 })

test('fallback: one HTTP error keeps only that game on snapshot; the others stay live', async () => {
  const legs = [both('a', 'g1'), both('b', 'g2'), both('c', 'g3')]
  const { st } = await run([item('g1'), item('g2'), item('g3')],
    gateway({ 'slug-g1': [mk('pm-a', 0.6)], 'slug-g2': 500, 'slug-g3': [mk('pm-c', 0.6)] }))
  expect(st.failed).toBeNull()
  expect(st.games.g2).toEqual({ status: 'snapshot', reason: 'HTTP 500' })
  const out = applyLive(legs, st, T.MAX_PRICE)
  expect(out.map((l) => l.contracts[0].live ?? false)).toEqual([true, false, true])
  expect(out[1]).toBe(legs[1])
})

test('fallback: a refused fetch sends every leg back to snapshot, including games already live', async () => {
  const legs = [both('a', 'g1'), both('b', 'g2')]
  const { st } = await run([item('g1'), item('g2')], gateway({ 'slug-g1': [mk('pm-a', 0.6)], 'slug-g2': 'reject' }))
  expect(st.failed).toMatch(/refused/)
  expect(applyLive(legs, st, T.MAX_PRICE)).toEqual(legs)
})

test('fallback: three failed games in a row send every leg back to snapshot', async () => {
  const legs = [both('a', 'g1')]
  const fetched: string[] = []
  const gw = gateway({ 'slug-g1': [mk('pm-a', 0.6)], 'slug-g2': 500, 'slug-g3': 502, 'slug-g4': 503, 'slug-g5': [] })
  const { st } = await run(['g1', 'g2', 'g3', 'g4', 'g5'].map((g) => item(g)), (s, sig) => { fetched.push(s); return gw(s, sig) })
  expect(st.failed).toBe('3 failed requests in a row')  // g2, g3, g4; g5 is never requested
  expect(fetched).toEqual(['slug-g1', 'slug-g2', 'slug-g3', 'slug-g4'])
  expect(applyLive(legs, st, T.MAX_PRICE)).toEqual(legs)
})

test('a live Polymarket price beats the snapshot Kalshi price: contract, edge, ranking and Featured change', () => {
  const a = both('a')
  const b = leg('b', { game: 'g2', edge_adj: 0.05 })
  // the snapshot ranks 'b' first when 'a' has a small edge; live Polymarket 0.60 -> 0.6264 beats Kalshi 0.7147,
  // so 'a' gets edge 0.8 - 0.6264 = 0.1736 and moves to the top (and becomes Featured)
  const down = applyLive([leg('a', { ...a, edge_adj: 0.03 }), b], liveState({ 'pm-a': quote(0.6) }), T.MAX_PRICE)
  expect(down[0].best).toBe(0)
  expect(down[0].contracts[0]).toMatchObject({ ask: 0.6, cost: 0.6264, live: true, fetched_at: '2026-12-12T12:00:00.000Z' })
  expect(down[0].contracts[1].live).toBeUndefined()
  expect(down[0].edge_adj).toBe(0.1736)
  expect(down[0]).toMatchObject({ p_adj: 0.8, p_raw: 0.85, class: 'safe', flags: [] })
  const slow = leg('a', { ...a, edge_adj: 0.03 })
  expect(rank([slow, b], T).map((l) => l.key)).toEqual(['b', 'a'])
  expect(rank(down, T).map((l) => l.key)).toEqual(['a', 'b'])
  expect(featured([slow, b], T)?.key).toBe('b')
  expect(featured(down, T)?.key).toBe('a')
})

test('a snapshot Kalshi price can beat the live Polymarket price', () => {
  const a = both('a', 'g1', { best: 0, edge_adj: 0.03 })
  const out = applyLive([a], liveState({ 'pm-a': quote(0.8) }), T.MAX_PRICE)  // 0.8176 vs Kalshi 0.7147
  expect(out[0].best).toBe(1)
  expect(out[0].edge_adj).toBe(0.0853)
})

test('a game missing one of its published markets stays on snapshot whole', () => {
  const legs = [both('a'), both('b')]
  const st = liveState({ 'pm-a': quote(0.6) })  // pm-b closed since the snapshot
  expect(effective(st, legs).g1).toEqual({ status: 'snapshot', reason: 'market changed since the snapshot' })
  expect(applyLive(legs, st, T.MAX_PRICE)).toEqual(legs)
})

test('a live ask above MAX_PRICE adds the tag and keeps the class', () => {
  const p = leg('p', { contracts: [{ venue: 'polymarket', side: 'yes', market_id: 'pm-p', ask: 0.9, spread: 0.01, fetched_at: '2026-12-12T11:50:00Z', cost: 0.9099 }] })
  const [out] = applyLive([p], liveState({ 'pm-p': quote(0.96) }), T.MAX_PRICE)
  expect(out).toMatchObject({ above_max: true, class: 'safe' })
  expect(applyLive([p], liveState({ 'pm-p': quote(0.95) }), T.MAX_PRICE)[0].above_max).toBe(false)
})

test('stale price: the chosen snapshot contract is more than 30 min older than the live fetch', () => {
  const a = both('a', 'g1', { contracts: both('a').contracts.map((c) => ({ ...c, fetched_at: '2026-12-12T11:29:00Z' })) })
  expect(applyLive([a], liveState({ 'pm-a': quote(0.85) }), T.MAX_PRICE)[0]).toMatchObject({ best: 1, stale: true })
  expect(applyLive([a], liveState({ 'pm-a': quote(0.85) }, '2026-12-12T11:58:00.000Z'), T.MAX_PRICE)[0].stale).toBe(false)
  expect(applyLive([a], liveState({ 'pm-a': quote(0.6) }), T.MAX_PRICE)[0]).toMatchObject({ best: 0, stale: false })
})

test('no usable live price: only empty books live, so the leg keeps its snapshot and is tagged, not hidden', () => {
  const p = leg('p', { edge_adj: 0.0901, contracts: [{ venue: 'polymarket', side: 'yes', market_id: 'pm-p', ask: 0.7, spread: 0.01, fetched_at: '2026-12-12T11:50:00Z', cost: 0.7231 }] })
  const empty: Quote = { yes_ask: 0.98, yes_bid: null, no_ask: null, coef: 0.11 }  // ask 0.98, no bid
  const [out] = applyLive([p], liveState({ 'pm-p': empty }), T.MAX_PRICE)
  expect(out).toEqual({ ...p, no_usable_live: true })  // snapshot contract, best, edge and class unchanged
  expect(out.no_live_ask).toBeUndefined()
  const wide = applyLive([p], liveState({ 'pm-p': quote(0.6, 0.05) }), T.MAX_PRICE)[0]  // spread 0.55
  expect(wide).toMatchObject({ no_usable_live: true, best: 0, edge_adj: 0.0901, class: 'safe' })
})

test('a live empty book is never chosen: the snapshot Kalshi contract stays chosen', () => {
  // live Polymarket 0.60 would cost 0.6264 < Kalshi 0.7147, but its spread is 0.55
  const [out] = applyLive([both('a')], liveState({ 'pm-a': quote(0.6, 0.05) }), T.MAX_PRICE)
  expect(out).toMatchObject({ best: 1, edge_adj: 0.0853 })
  expect(out.no_usable_live).toBeUndefined()
})
