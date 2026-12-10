// Live Polymarket prices for the games in view (SPEC 8.3). Kalshi stays on snapshot prices (no browser CORS, S4).
// Only asks, bids, costs, edges and each leg's contract change; p_adj, p_raw, class and flags never do (SPEC 3).
// Live prices stay in the browser and never reach the forward-test ledger (SPEC 8.5).
import { useEffect, useReducer, useRef, useState } from 'react'
import type { Contract, Leg } from './board'
import { type Quote, contract, priceLeg } from './pricing'

export const GATEWAY = 'https://gateway.polymarket.us'
export const GAP_MS = 2000  // config.GATEWAY_MIN_INTERVAL
export const MAX_GAMES = 30  // board view: the first 30 games in rank order (owner)
export const MAX_FAILS = 3  // this many failed games in a row -> every price back to snapshot
export const STALE_MS = 30 * 60_000  // a snapshot contract this much older than the live fetch is tagged "stale price"

export type Item = { id: string; slug: string; kickoff: string }
export type GameLive = {
  status: 'queued' | 'loading' | 'live' | 'snapshot'
  at?: string; reason?: string; markets?: Record<string, Quote>
}
export type LiveState = { games: Record<string, GameLive>; failed: string | null }
export type LiveEvent =
  | { type: 'game'; id: string; s: GameLive }
  | { type: 'fail'; reason: string }
  | { type: 'drop'; ids: string[] }  // queue cancelled: unfinished games are fetched again next time they're in view
  | { type: 'refresh' }

/** A fetch the browser refused outright (network down, CORS). Unlike an HTTP error, it sends every price to snapshot. */
export class Rejected extends Error {}

export function reduce(st: LiveState, e: LiveEvent): LiveState {
  switch (e.type) {
    case 'game': {
      const old = st.games[e.id]
      // a refetch keeps the previous live prices (with their time) until the new answer lands
      const s = e.s.status === 'loading' && old?.markets ? { ...e.s, at: old.at, markets: old.markets } : e.s
      return { ...st, games: { ...st.games, [e.id]: s } }
    }
    case 'fail': return { games: {}, failed: e.reason }  // drop every live price: nothing partial stays live
    case 'drop': {
      const games = { ...st.games }
      for (const id of e.ids) if (games[id]?.status === 'queued' || games[id]?.status === 'loading') {
        if (games[id].markets) games[id] = { ...games[id], status: 'live' }
        else delete games[id]
      }
      return { ...st, games }
    }
    case 'refresh': return { ...st, failed: null }
  }
}

const num = (q: { value?: unknown } | null | undefined): number | null => {
  if (!q || q.value == null) return null
  const x = Number(q.value)
  if (Number.isNaN(x)) throw new Error('bad price')
  return x
}

type RawMarket = {
  slug: string; closed?: boolean; active?: boolean; feeCoefficient?: number | null
  bestAskQuote?: { value?: unknown }; bestBidQuote?: { value?: unknown }
  marketSides?: { long?: boolean; quote?: { value?: unknown } }[]
}

/** One event's open markets -> market slug -> quote, read from the fields polymarket.parse_event reads. */
export async function fetchEvent(slug: string, signal: AbortSignal, f: typeof fetch = fetch): Promise<Record<string, Quote>> {
  let res: Response
  try {
    res = await f(`${GATEWAY}/v1/events/slug/${encodeURIComponent(slug)}`, { signal })
  } catch (e) {
    if (signal.aborted) throw e
    throw new Rejected(`Polymarket refused the request (${(e as Error).message})`)
  }
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const markets = ((await res.json()) as { event?: { markets?: RawMarket[] } })?.event?.markets
  if (!Array.isArray(markets)) throw new Error('no markets in the answer')
  const out: Record<string, Quote> = {}
  for (const m of markets) {
    if (m.closed || m.active === false) continue
    out[m.slug] = {
      yes_ask: num(m.bestAskQuote), yes_bid: num(m.bestBidQuote),
      no_ask: num(m.marketSides?.find((s) => s.long === false)?.quote),  // the venue's NO ask; absent = no NO leg
      coef: m.feeCoefficient ?? null,
    }
  }
  return out
}

const sleep = (ms: number, signal: AbortSignal) => new Promise<void>((res) => {
  const t = setTimeout(res, ms)
  signal.addEventListener('abort', () => { clearTimeout(t); res() }, { once: true })
})

/** One request at a time, starts >= gapMs apart, games that have kicked off skipped (checked again before each
 * request), stopped by the signal. A rejected fetch or MAX_FAILS failed games in a row end it with a 'fail'. */
export async function runQueue(items: Item[], fetchOne: (slug: string, signal: AbortSignal) => Promise<Record<string, Quote>>,
                               signal: AbortSignal, emit: (e: LiveEvent) => void, gapMs = GAP_MS) {
  const started = (i: Item) => Date.parse(i.kickoff) <= Date.now()
  for (const i of items) emit({ type: 'game', id: i.id, s: started(i) ? { status: 'snapshot', reason: 'kicked off' } : { status: 'queued' } })
  let last = -Infinity
  let fails = 0
  for (const i of items) {
    if (signal.aborted) return
    if (started(i)) continue
    const wait = last + gapMs - Date.now()
    if (wait > 0) await sleep(wait, signal)
    if (signal.aborted) return
    if (started(i)) { emit({ type: 'game', id: i.id, s: { status: 'snapshot', reason: 'kicked off' } }); continue }
    last = Date.now()
    emit({ type: 'game', id: i.id, s: { status: 'loading' } })
    try {
      const markets = await fetchOne(i.slug, signal)
      if (signal.aborted) return
      fails = 0
      emit({ type: 'game', id: i.id, s: { status: 'live', at: new Date().toISOString(), markets } })
    } catch (e) {
      if (signal.aborted) return
      if (e instanceof Rejected) { emit({ type: 'fail', reason: e.message }); return }
      emit({ type: 'game', id: i.id, s: { status: 'snapshot', reason: (e as Error).message } })
      if (++fails >= MAX_FAILS) { emit({ type: 'fail', reason: `${MAX_FAILS} failed requests in a row` }); return }
    }
  }
}

/** Per-game status as shown: a live game missing one of its published Polymarket markets (closed or gone) stays
 * on snapshot whole, so a game is never half live. */
export function effective(st: LiveState, legs: Pick<Leg, 'game' | 'contracts'>[]): Record<string, GameLive> {
  const out = { ...st.games }
  for (const l of legs) {
    const g = out[l.game]
    if (g?.markets && l.contracts.some((c) => c.venue === 'polymarket' && !(c.market_id! in g.markets!))) {
      out[l.game] = { status: 'snapshot', reason: 'market changed since the snapshot' }
    }
  }
  return out
}

export type LiveLeg = { above_max?: boolean; stale?: boolean; no_live_ask?: boolean; no_usable_live?: boolean }

/** Published legs with live Polymarket prices where their game is live, repriced across equivalent contracts. */
export function applyLive<L extends Leg>(legs: L[], st: LiveState, maxPrice: number): (L & LiveLeg)[] {
  if (st.failed) return legs
  const eff = effective(st, legs)
  return legs.map((l) => {
    const g = eff[l.game]
    if (!g?.markets || !g.at || !l.contracts.some((c) => c.venue === 'polymarket')) return l
    const cs: Contract[] = l.contracts.map((c) => c.venue !== 'polymarket' ? c
      : { ...c, ...contract('polymarket', c.side, g.markets![c.market_id!]), fetched_at: g.at!, live: true })
    const p = priceLeg(cs, l.p_adj, l.p_raw, maxPrice)
    // no ask left anywhere (the pipeline would Skip it), or only empty books (6.2, the pipeline would make it thin):
    // the leg keeps its snapshot, tagged, like step 10's "no live ask"
    if (p.best === null) return p.no_usable_price ? { ...l, no_usable_live: true } : { ...l, no_live_ask: true }
    const chosen = cs[p.best]
    const stale = !chosen.live && Date.parse(g.at) - Date.parse(chosen.fetched_at) > STALE_MS
    return { ...l, contracts: cs as L['contracts'], best: p.best, edge_adj: p.edge_adj!, edge_raw: p.edge_raw!, above_max: p.above_max, stale }
  })
}

/** Live state for the games in view. A view opening fetches its games that have no answer yet; refresh() refetches
 * all of them. Changing the view cancels the queue. No polling. */
export function useLivePrices(items: Item[], fetchOne = fetchEvent) {
  const [st, dispatch] = useReducer(reduce, { games: {}, failed: null })
  const [nonce, setNonce] = useState(0)
  const ref = useRef(st)
  const force = useRef(false)
  const itemsRef = useRef(items)
  useEffect(() => { ref.current = st; itemsRef.current = items })  // runs before the queue effect below
  const key = items.map((i) => i.id).join(',')
  useEffect(() => {
    const all = itemsRef.current
    if (ref.current.failed && !force.current) return
    const todo = force.current ? all : all.filter((i) => !ref.current.games[i.id])
    force.current = false
    if (!todo.length) return
    const ac = new AbortController()
    void runQueue(todo, fetchOne, ac.signal, dispatch)
    return () => { ac.abort(); dispatch({ type: 'drop', ids: todo.map((i) => i.id) }) }
  }, [key, nonce, fetchOne])
  const refresh = () => { force.current = true; dispatch({ type: 'refresh' }); setNonce((n) => n + 1) }
  return { state: st, refresh }
}

/** Items for games with a Polymarket event that haven't kicked off, in the given order, at most `max`. */
export function liveItems(games: { id: string; kickoff: string; polymarket?: string | null }[], now = Date.now(), max = MAX_GAMES): Item[] {
  return games.filter((g) => g.polymarket && Date.parse(g.kickoff) > now).slice(0, max)
    .map((g) => ({ id: g.id, slug: g.polymarket!, kickoff: g.kickoff }))
}
