// The browser side of tests/vectors/pricing.json (SPEC 7.4): every vector Python generated must hold here too.
import { expect, test } from 'vitest'
import V from '../../tests/vectors/pricing.json'
import { CHEAPER_TOL, cheaper, combo, contract, cost, edge, kalshiFee, polymarketFee, priceLeg, usable } from './pricing'

type C = { venue: string; side: string; yes_ask: number | null; yes_bid: number | null; no_ask: number | null; coef: number | null }

test('fee, cost and edge vectors', () => {
  for (const c of V.polymarket_fee) expect(polymarketFee(c.ask, c.theta)).toBeCloseTo(c.fee, 12)
  for (const c of V.kalshi_fee) expect(kalshiFee(c.ask, c.multiplier)).toBeCloseTo(c.fee, 12)
  for (const c of V.cost) expect(cost(c.venue, c.ask, c.coef)).toBeCloseTo(c.cost, 12)
  for (const c of V.edge) {
    const e = edge(c.p, c.cost)
    if (c.edge === null) expect(e).toBeNull()
    else expect(e).toBeCloseTo(c.edge, 12)
  }
})

test('cheaper vectors and tolerance', () => {
  expect(CHEAPER_TOL).toBe(V.cheaper_tol)
  for (const c of V.cheaper) expect(cheaper(Object.entries(c.costs) as [string, number | null][])).toEqual(c.cheaper)
})

test('leg vectors: each contract priced, the chosen contract, edges, above max price', () => {
  expect(V.legs.length).toBeGreaterThan(10)
  for (const leg of V.legs) {
    const priced = leg.contracts.map((c: C) => contract(c.venue, c.side, c))
    expect(priced).toEqual(leg.priced)  // exact: same rounding as board._contract
    expect(priced.map((c) => usable(c.ask, c.spread))).toEqual(leg.usable)
    expect(priceLeg(priced, leg.p_adj, leg.p_raw, V.max_price)).toEqual({ best: leg.best, edge_adj: leg.edge_adj,
      edge_raw: leg.edge_raw, above_max: leg.above_max, no_usable_price: leg.no_usable_price })
  }
})

test('usable vectors (empty-book rule)', () => {
  expect(V.usable.length).toBeGreaterThan(5)
  for (const c of V.usable) expect(usable(c.ask, c.spread)).toBe(c.usable)
})

test('combo vectors', () => {
  expect(V.combo.length).toBeGreaterThanOrEqual(5)
  for (const c of V.combo) {
    const got = combo(c.legs)
    for (const k of ['p_all', 'cost', 'ask', 'mid', 'edge', 'fees', 'spread_take'] as const) {
      if (c[k] === null) expect(got[k]).toBeNull()
      else expect(got[k]).toBeCloseTo(c[k] as number, 12)
    }
  }
})
