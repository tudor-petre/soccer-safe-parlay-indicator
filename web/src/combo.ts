// Combo checker (SPEC 10, step 11): which ticked legs are in the combo, whether it can be computed, and its
// warnings. Selection and wording only: every number comes from pricing.combo (checked against Python vectors).
import { useEffect, useState } from 'react'
import { type Day, type Game, type Leg, type Thresholds, chosen, crossLeague, longshot, unpriced } from './board'
import { loadJson } from './data'
import type { Item, LiveLeg } from './live'
import { type ComboNumbers, combo } from './pricing'

// --- URL hash: `combo=` in the hash query, keys URI-encoded and comma-joined, on any route ---

export function readCombo(hash: string): string[] {
  // raw (not URLSearchParams.get, which decodes %2C before the split would see it)
  const raw = (hash.split('?')[1] ?? '').split('&').find((p) => p.startsWith('combo='))?.slice(6)
  return raw ? [...new Set(raw.split(',').filter(Boolean).map(decodeURIComponent))] : []
}

export function withCombo(hash: string, keys: string[]): string {
  const [path, query = ''] = (hash || '#/').split('?')
  const q = new URLSearchParams(query)
  q.delete('combo')
  // URLSearchParams would encode the commas too; keys are encoded by hand so the list stays readable
  const rest = q.toString()
  const combo = keys.length ? `combo=${keys.map(encodeURIComponent).join(',')}` : ''
  const qs = [rest, combo].filter(Boolean).join('&')
  return qs ? `${path}?${qs}` : path
}

/** A combo link opened in this tab (pasted, or back/forward): the hash isn't the one the app last wrote and carries
 * `combo=` with other keys. Returns its keys, which replace the ticks; null otherwise. In-app links carry no `combo=`,
 * so they keep the ticks (the app writes them back onto the new hash). */
export function pastedCombo(hash: string, written: string | null, keys: string[]): string[] | null {
  if (hash === written || !/[?&]combo=/.test(hash)) return null
  const got = readCombo(hash)
  return got.length === keys.length && got.every((k) => keys.includes(k)) ? null : got
}

/** The next kickoff (ms) among the ticked legs' games after `now`, or null: the combo re-checks then (SPEC 10). */
export function nextKickoff(keys: string[], games: Map<string, Game>, now: number): number | null {
  const ks = keys.map((k) => Date.parse(games.get(gameOf(k))?.kickoff ?? '')).filter((t) => t > now)
  return ks.length ? Math.min(...ks) : null
}

/** A leg key starts with its game id (matching.outcome_key). */
export const gameOf = (key: string) => key.split('|')[0]

// --- Resolving keys against the published day files ---

export type DayLoad = { day?: Day; error?: string }
export type Resolved = { legs: Leg[]; pending: string[]; dropped: { key: string; reason: string }[]; errors: string[] }

/** Ticked keys -> published legs. Unknown or expired keys are dropped with a reason; a key whose day file is still
 * loading waits; a key whose day file failed stays ticked with the error (never guessed). */
export function resolve(keys: string[], games: Map<string, Game> | null, days: Record<string, DayLoad>, now: number): Resolved {
  const out: Resolved = { legs: [], pending: [], dropped: [], errors: [] }
  if (!games) return { ...out, pending: keys }  // index not loaded: nothing can be judged yet
  for (const key of keys) {
    const g = games.get(gameOf(key))
    if (!g) { out.dropped.push({ key, reason: 'no longer published' }); continue }
    if (Date.parse(g.kickoff) <= now) { out.dropped.push({ key, reason: 'kicked off' }); continue }
    const d = days[g.date]
    if (d?.error) { out.pending.push(key); out.errors.push(`${g.home.name} v ${g.away.name}: ${d.error}`); continue }
    if (!d?.day) { out.pending.push(key); continue }
    const leg = d.day.legs.find((l) => l.key === key)
    if (!leg) out.dropped.push({ key, reason: 'no longer published' })
    else if (unpriced(leg)) out.dropped.push({ key, reason: 'no usable price' })
    else out.legs.push(leg)
  }
  return out
}

/** Day files for the given dates, loaded once per session (shared cache with the rest of the site). */
export function useDays(dates: string[]): Record<string, DayLoad> {
  const [days, setDays] = useState<Record<string, DayLoad>>({})
  const want = [...new Set(dates)].sort().join(',')
  useEffect(() => {
    let live = true
    for (const date of want ? want.split(',') : []) {
      loadJson<Day>(`data/board/${date}.json`).then(
        (day) => live && setDays((s) => (s[date]?.day === day ? s : { ...s, [date]: { day } })),
        (e: Error) => live && setDays((s) => ({ ...s, [date]: { error: e.message } })))
    }
    return () => { live = false }
  }, [want])
  return days
}

/** Live-queue items: the view's games first, then games of ticked legs not already queued (another date included). */
export function withComboItems(view: Item[], keys: string[], games: Map<string, Game>, now = Date.now()): Item[] {
  const seen = new Set(view.map((i) => i.id))
  const extra: Item[] = []
  for (const id of new Set(keys.map(gameOf))) {
    const g = games.get(id)
    if (!g || seen.has(id) || !g.polymarket || Date.parse(g.kickoff) <= now) continue
    seen.add(id)
    extra.push({ id, slug: g.polymarket, kickoff: g.kickoff })
  }
  return extra.length ? [...view, ...extra] : view
}

// --- Checking the combo ---

export type Tag = 'cross_league' | 'longshot' | 'no_live_ask' | 'no_usable_live' | 'stale' | 'above_max' | 'risky'
/** Worst first (owner). */
export const ORDER: Tag[] = ['cross_league', 'longshot', 'no_live_ask', 'no_usable_live', 'stale', 'above_max', 'risky']
export const TAG_TEXT: Record<Tag, string> = {
  cross_league: 'cross-league', longshot: 'longshot', no_live_ask: 'no live ask', no_usable_live: 'no usable live price', stale: 'stale price',
  above_max: 'above max price', risky: 'risky',
}

export function tags(l: Leg & LiveLeg, t: Thresholds): Tag[] {
  const on: Record<Tag, boolean> = {
    cross_league: crossLeague(l), longshot: longshot(l, t), no_live_ask: !!l.no_live_ask, no_usable_live: !!l.no_usable_live, stale: !!l.stale,
    above_max: !!l.above_max, risky: l.class === 'risky',
  }
  return ORDER.filter((k) => on[k])
}

export type Check = {
  tags: Record<string, Tag[]>
  worst: Tag | null
  refused: string[]  // matches with two or more ticked legs: nothing is computed
  numbers: ComboNumbers | null
  notComparable: boolean
  snapshotCost: boolean
}

const matchName = (id: string, games: Map<string, Game>) => {
  const g = games.get(id)
  return g ? `${g.home.name} v ${g.away.name}` : `match ${id}`
}

export function check(legs: (Leg & LiveLeg)[], games: Map<string, Game>, t: Thresholds): Check {
  const byLeg = Object.fromEntries(legs.map((l) => [l.key, tags(l, t)]))
  const all = new Set(Object.values(byLeg).flat())
  const worst = ORDER.find((k) => all.has(k)) ?? null
  const count = new Map<string, number>()
  for (const l of legs) count.set(l.game, (count.get(l.game) ?? 0) + 1)
  const refused = [...count].filter(([, n]) => n > 1).map(([id]) => matchName(id, games))
  const picked = legs.map((l) => ({ l, c: chosen(l) }))
  const priced = picked.every(({ c }) => c?.ask != null && c.cost != null)
  const numbers = refused.length || !legs.length || !priced ? null
    : combo(picked.map(({ l, c }) => ({ p_adj: l.p_adj, ask: c!.ask!, spread: c!.spread, cost: c!.cost! })))
  return {
    tags: byLeg, worst, refused, numbers,
    notComparable: all.has('cross_league') || all.has('longshot'),
    snapshotCost: all.has('no_live_ask') || all.has('no_usable_live'),
  }
}
