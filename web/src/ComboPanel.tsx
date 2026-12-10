// Combo checker panel (SPEC 10, step 11). A calculator, not a recommendation: no fair multiplier, no sizing.
// Numbers come from combo.check -> pricing.combo; this file only lays them out.
import { useState } from 'react'
import { type Game, type Leg, type Thresholds, chosen, priceTime } from './board'
import { type Check, type Tag, TAG_TEXT, check } from './combo'
import type { LiveLeg } from './live'
import { legHref } from './route'
import { DISCLAIMER } from './site'
import { EdgeChip } from './ui'

export type ComboProps = {
  legs: (Leg & LiveLeg)[]; games: Map<string, Game>; t: Thresholds
  pending: number; errors: string[]; dropped: { key: string; reason: string }[]
  onUntick: (key: string) => void; onClear: () => void
}

const cents = (x: number) => `${(x * 100).toFixed(1)}¢`
const pct = (x: number) => `${(x * 100).toFixed(1)}%`

function TagChip({ tag }: { tag: Tag }) {
  return <span className="whitespace-nowrap rounded-md bg-warn/20 px-1.5 py-0.5 text-xs font-semibold text-warn">{TAG_TEXT[tag]}</span>
}

export function ComboPanel(p: ComboProps) {
  const c = check(p.legs, p.games, p.t)
  const n = p.legs.length + p.pending
  return (
    <section aria-label="Combo checker" className="flex flex-col gap-3">
      <header className="flex flex-wrap items-center gap-2">
        <h2 className="whitespace-nowrap font-semibold">Combo checker</h2>
        {n > 0 && <span className="rounded-full bg-raised px-2 py-0.5 text-xs font-semibold">{n}</span>}
        {c.worst && <TagChip tag={c.worst} />}
        {n > 0 && <button type="button" onClick={p.onClear} className="ml-auto text-xs text-dim underline hover:text-ink">Clear</button>}
      </header>

      {p.dropped.length > 0 && (
        <p className="rounded-2xl bg-raised px-3 py-2 text-xs text-dim">
          {p.dropped.length} leg{p.dropped.length > 1 ? 's' : ''} removed from the link:{' '}
          {[...new Set(p.dropped.map((d) => d.reason))].join(', ')}.
        </p>
      )}
      {p.errors.map((e) => <p key={e} className="rounded-2xl bg-bad/15 px-3 py-2 text-xs text-bad">Couldn't load: {e}</p>)}
      {n === 0 && <p className="text-dim">Tick legs on any table to check them together here.</p>}
      {p.pending > 0 && !p.errors.length && <p className="text-xs text-dim">Loading {p.pending} leg{p.pending > 1 ? 's' : ''}…</p>}

      {p.legs.length > 0 && (
        <ul className="flex flex-col gap-2">
          {p.legs.map((l) => {
            const g = p.games.get(l.game)
            const k = chosen(l)
            return (
              <li key={l.key} className="rounded-2xl bg-raised px-3 py-2">
                <div className="flex items-start gap-2">
                  <div className="min-w-0 flex-1">
                    <a href={legHref(l)} className="font-semibold hover:underline">{l.label}</a>
                    {g && <p className="text-xs text-dim">{g.home.name} v {g.away.name}</p>}
                  </div>
                  <button type="button" aria-label={`untick ${l.label}`} onClick={() => p.onUntick(l.key)}
                          className="h-6 w-6 shrink-0 rounded-full text-dim hover:bg-card hover:text-ink">×</button>
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-dim">
                  <span>p {pct(l.p_adj)}</span>
                  {k?.ask != null && <span>ask {cents(k.ask)}</span>}
                  <EdgeChip edge={l.edge_adj} />
                  {k && <span className={`whitespace-nowrap rounded-md bg-card px-1.5 py-0.5 font-semibold ${k.live ? 'text-good' : ''}`}>{priceTime(k)} ET</span>}
                  {c.tags[l.key].map((tg) => <TagChip key={tg} tag={tg} />)}
                </div>
              </li>
            )
          })}
        </ul>
      )}

      {c.refused.length > 0 && (
        <p role="alert" className="rounded-2xl bg-warn/10 px-3 py-2 text-warn">
          Legs from the same match are correlated; combined probability not computed ({c.refused.join('; ')}).
        </p>
      )}
      {c.numbers && <Numbers c={c} />}

      <p className="text-xs text-dim">A calculator, not a recommendation. {DISCLAIMER}</p>
    </section>
  )
}

function Numbers({ c }: { c: Check }) {
  const x = c.numbers!
  const row = (label: string, value: string, note?: string) => (
    <div className="flex items-baseline justify-between gap-2">
      <dt className="text-dim">{label}{note && <span className="block text-xs">{note}</span>}</dt>
      <dd className="font-semibold tabular-nums">{value}</dd>
    </div>
  )
  return (
    <div className="flex flex-col gap-2">
      <dl className="flex flex-col gap-2">
        {row('P(all)', c.notComparable ? `${pct(x.p_all)} (not comparable)` : pct(x.p_all),
          c.notComparable ? 'assumes independent matches; a cross-league or longshot leg makes it not comparable' : 'assumes independent matches')}
        {row('Parlay price, all-in', cents(x.cost),
          'price of the equivalent parlay: stake rolled from each leg to the next; only executable when legs settle one after another')}
        <div className="flex items-baseline justify-between gap-2">
          <dt className="text-dim">Combined edge</dt>
          <dd><EdgeChip edge={x.edge} muted={c.notComparable ? 'not comparable: cross-league or longshot leg' : null} /></dd>
        </div>
      </dl>
      {c.snapshotCost && (
        <p className="text-xs text-warn">The price uses a snapshot price for a leg with no live ask; it may not be available now.</p>
      )}
      <div className="rounded-2xl bg-raised px-3 py-2 text-xs">
        <p className="mb-1 font-semibold">What spread and fees take across legs</p>
        <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 tabular-nums">
          <dt className="text-dim">Π all-in cost</dt><dd className="text-right">{cents(x.cost)}</dd>
          <dt className="text-dim">Π ask, no fees</dt><dd className="text-right">{cents(x.ask)}</dd>
          <dt className="text-dim">Π midpoint</dt><dd className="text-right">{x.mid === null ? 'n/a (no bid)' : cents(x.mid)}</dd>
        </dl>
        <p className="mt-1 text-dim">
          Fees add {cents(x.fees)}{x.spread_take !== null && <>, the spread adds {cents(x.spread_take)}</>}.
        </p>
      </div>
    </div>
  )
}

/** Below 900 px, and on pages without the right column: a count button opening the panel as a bottom sheet. */
export function ComboSheet({ props, wide }: { props: ComboProps; wide: boolean }) {
  const [open, setOpen] = useState(false)
  const n = props.legs.length + props.pending
  if (!n && !open) return null
  return (
    <div className={wide ? '' : 'min-[900px]:hidden'}>
      {open && <div className="fixed inset-0 z-30 bg-black/50" onClick={() => setOpen(false)} aria-hidden />}
      {open && (
        <div role="dialog" aria-label="Combo checker" className="fixed inset-x-0 bottom-0 z-40 max-h-[80vh] overflow-y-auto rounded-t-3xl bg-card p-4 pb-6 shadow-2xl min-[900px]:inset-x-auto min-[900px]:right-5 min-[900px]:w-[360px]">
          <button type="button" onClick={() => setOpen(false)} className="mb-2 block w-full text-center text-xs text-dim">Close ▾</button>
          <ComboPanel {...props} />
        </div>
      )}
      {!open && (
        <button type="button" onClick={() => setOpen(true)}
                className="fixed bottom-4 right-4 z-30 flex items-center gap-2 rounded-full bg-good px-4 py-2.5 font-semibold text-white shadow-lg">
          Combo <span className="rounded-full bg-white px-2 text-xs text-good">{n}</span>
        </button>
      )}
    </div>
  )
}
