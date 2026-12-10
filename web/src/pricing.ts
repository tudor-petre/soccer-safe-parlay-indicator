// Mirror of the pricing steps in src/sspi/analytics.py and board.assemble, for live Polymarket prices (SPEC 7.4, 8.3).
// Every function here is checked against tests/vectors/pricing.json, which Python generates. No other formula
// lives in the browser.

export const CHEAPER_TOL = 0.001  // config.CHEAPER_TOL; pricing.test.ts checks it against the vectors
const KALSHI_FEE_RATE = 0.07

export const polymarketFee = (ask: number, theta: number) => theta * ask * (1 - ask)
export const kalshiFee = (ask: number, multiplier = 1) => KALSHI_FEE_RATE * multiplier * ask * (1 - ask)
export const cost = (venue: string, ask: number, coef: number) =>
  ask + (venue === 'polymarket' ? polymarketFee(ask, coef) : kalshiFee(ask, coef))
export const edge = (p: number | null, c: number | null) => (p === null || c === null ? null : p - c)

/** Python's round(x, d). shortcut: toFixed rounds exact binary ties up where Python rounds them to even; the
 * vectors would show any real drift, so swap in a half-even rounder only if one ever fails. */
export const r = (x: number | null, d = 4) => (x === null ? null : Number(x.toFixed(d)))

export const NO_PRICE_ASK = 0.95  // config.NO_PRICE_ASK
export const NO_PRICE_SPREAD = 0.50  // config.NO_PRICE_SPREAD
const r9 = (x: number) => Math.round(x * 1e9) / 1e9

/** analytics.usable, the empty-book rule (6.2): no usable price when the spread is above 0.50, or the ask is
 * 0.95 or more with no bid on this side (a missing spread, since both sides share one book). */
export function usable(ask: number | null, spread: number | null): boolean {
  if (ask === null) return false
  return spread === null ? r9(ask) < NO_PRICE_ASK : r9(spread) <= NO_PRICE_SPREAD
}

/** Keys within `tol` of the lowest cost, in input order; missing costs ignored. */
export function cheaper(costs: [string, number | null][], tol = CHEAPER_TOL): string[] {
  const ok = costs.filter((e): e is [string, number] => e[1] !== null && !Number.isNaN(e[1]))
  if (!ok.length) return []
  const lo = Math.min(...ok.map(([, c]) => c))
  return ok.filter(([, c]) => c - lo < tol).map(([k]) => k)
}

export type Quote = { yes_ask: number | null; yes_bid: number | null; no_ask: number | null; coef: number | null }
export type Priced = { ask: number | null; bid: number | null; spread: number | null; fee: number | null; cost: number | null }

/** board._contract: the venue's own ask for this side (in (0, 1) or none), fee, all-in cost, the book's spread. */
export function contract(venue: string, side: string, q: Quote): Priced {
  let ask = side === 'yes' ? q.yes_ask : q.no_ask
  if (ask !== null && !(ask > 0 && ask < 1)) ask = null
  const c = ask === null || q.coef === null ? null : cost(venue, ask, q.coef)
  const spread = q.yes_ask === null || q.yes_bid === null ? null : q.yes_ask - q.yes_bid
  return { ask, bid: side === 'yes' ? q.yes_bid : null, spread: r(spread), fee: c === null ? null : r(c - ask!, 6), cost: r(c, 6) }
}

/** The leg's contract (cheapest usable all-in, first in order on a tie), its edges, and whether its ask is above
 * max. no_usable_price: some contract has an ask but none is usable. */
export function priceLeg(cs: { ask: number | null; spread?: number | null; cost?: number | null }[], pAdj: number,
  pRaw: number, maxPrice: number) {
  const best = cheaper(cs.map((c, i) => [String(i), usable(c.ask, c.spread ?? null) ? c.cost ?? null : null]))
  if (!best.length) {
    const no_usable_price = cs.some((c) => c.cost != null)
    return { best: null, edge_adj: null, edge_raw: null, above_max: false, no_usable_price }
  }
  const i = Number(best[0])
  const c = cs[i]
  return { best: i, edge_adj: r(edge(pAdj, c.cost!)), edge_raw: r(edge(pRaw, c.cost!)), above_max: c.ask! > maxPrice,
    no_usable_price: false }
}

export type ComboLeg = { p_adj: number; ask: number; spread: number | null; cost: number }
export type ComboNumbers = {
  p_all: number; cost: number; ask: number; mid: number | null; edge: number; fees: number; spread_take: number | null
}

const prod = (xs: number[]) => xs.reduce((a, b) => a * b, 1)

/** analytics.combo: legs from different matches only. p_all assumes independent matches; cost is the equivalent
 * parlay's price; mid uses each side's midpoint ask - spread/2 (none if any spread is missing). */
export function combo(legs: ComboLeg[]): ComboNumbers {
  const p_all = prod(legs.map((l) => l.p_adj))
  const c = prod(legs.map((l) => l.cost))
  const a = prod(legs.map((l) => l.ask))
  const mid = legs.some((l) => l.spread === null) ? null : prod(legs.map((l) => l.ask - l.spread! / 2))
  return { p_all, cost: c, ask: a, mid, edge: p_all - c, fees: c - a, spread_take: mid === null ? null : a - mid }
}
