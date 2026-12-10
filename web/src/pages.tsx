// Game lists (main and league pages) and the Skipped tab (SPEC 9). Display only.
import { type ReactNode, useState } from 'react'
import { type Game, type Leg, type Thresholds, type View, legCount, bestEdge, demotedReason, etTime, leagueName, pairColours, unpriced } from './board'
import { useJson } from './data'
import { build } from './route'
import { venueName } from './site'
import { Badge, EdgeChip, FlagDot } from './ui'

export function Empty({ children }: { children: ReactNode }) {
  return <p className="my-6 text-center text-dim">{children}</p>
}

export function ErrorPill({ children }: { children: ReactNode }) {
  return <span className="inline-block rounded-full bg-bad px-3 py-1 text-xs font-semibold text-white">{children}</span>
}

export function HiddenNote({ legs }: { legs: Leg[] }) {
  const over = legs.filter((l) => l.class === 'over_price').length
  const noPrice = legs.filter(unpriced).length
  const thin = legs.filter((l) => l.class === 'thin').length - noPrice
  const parts = [over && `${over} leg${over > 1 ? 's' : ''} above max price`, thin && `${thin} with too few games`,
    noPrice && `${noPrice} with no usable price`].filter(Boolean)
  const text = parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}` : parts[0]
  return text ? <p className="mt-3 text-xs text-dim">{text} hidden.</p> : null
}

function GameRow({ g, legs, onPage, view, t, showLeague }: {
  g: Game; legs: Leg[]; onPage: number; view: View; t: Thresholds; showLeague: boolean
}) {
  const [hc, ac] = pairColours(g.home, g.away)
  const best = bestEdge(legs)
  const count = legCount(legs.length, onPage, view)
  return (
    <li className="border-t border-line/60">
      <a href={build({ page: 'match', id: g.id, tab: 'legs' })}
         className="grid grid-cols-[44px_minmax(0,1fr)_auto_auto] items-center gap-2 px-3 py-2.5 hover:bg-raised/60 sm:grid-cols-[64px_minmax(0,1fr)_auto_72px] sm:gap-3 sm:px-4">
        <span className="text-xs text-dim">{etTime(g.kickoff)} ET</span>
        <span className="min-w-0">
          <span className="flex items-center gap-2"><Badge abbr={g.home.abbr} colour={hc} /><span className="truncate">{g.home.name}</span></span>
          <span className="mt-1 flex items-center gap-2"><Badge abbr={g.away.abbr} colour={ac} /><span className="truncate">{g.away.name}</span></span>
          {showLeague && <span className="mt-1 block text-xs text-dim">{leagueName(g)}</span>}
        </span>
        <span className="text-xs text-dim" title={count.title}>{count.text}</span>
        <span className="flex items-center justify-end gap-1">
          {best?.greyed && <FlagDot leg={best.leg} />}
          {best && <EdgeChip edge={best.leg.edge_adj}
                             muted={best.greyed ? 'every leg here has an orange or red flag' : demotedReason(best.leg, t)} />}
        </span>
      </a>
    </li>
  )
}

/** Games grouped in collapsible league cards (or one list by time). `legs` must arrive ranked. */
export function GamesView({ games, legs, pageLegs, view, byTime, t, collapsed, onCollapse, date, showLeague = byTime }: {
  games: Game[]; legs: Leg[]; pageLegs: Leg[]; view: View; byTime: boolean; t: Thresholds; collapsed: Set<string>; onCollapse: (k: string) => void
  date?: string; showLeague?: boolean
}) {
  const byGame = new Map<string, Leg[]>()
  for (const l of legs) byGame.set(l.game, [...(byGame.get(l.game) ?? []), l])
  const onPage = new Map<string, number>()
  for (const l of pageLegs) onPage.set(l.game, (onPage.get(l.game) ?? 0) + 1)
  const sorted = [...games].sort((a, b) => a.kickoff.localeCompare(b.kickoff) || a.id.localeCompare(b.id))
  if (byTime) {
    return <ul className="overflow-hidden rounded-2xl bg-raised/40">{sorted.map((g) => <GameRow key={g.id} g={g} legs={byGame.get(g.id) ?? []} onPage={onPage.get(g.id) ?? 0} view={view} t={t} showLeague={showLeague} />)}</ul>
  }
  const groups = new Map<string, Game[]>()
  for (const g of sorted) groups.set(g.league_id, [...(groups.get(g.league_id) ?? []), g])
  return (
    <div className="flex flex-col gap-3">
      {[...groups.entries()].map(([id, gs]) => {
        const open = !collapsed.has(id)
        return (
          <section key={id} className="overflow-hidden rounded-2xl bg-raised/40">
            <div className="flex items-center justify-between px-4 py-3">
              <a href={build({ page: 'league', id, date })} className="font-semibold hover:underline">{leagueName(gs[0])}</a>
              <button type="button" aria-expanded={open} aria-label={`${open ? 'Collapse' : 'Expand'} ${leagueName(gs[0])}`}
                      onClick={() => onCollapse(id)} className="h-8 w-8 rounded-full text-dim hover:bg-raised">
                <span aria-hidden>{open ? '▴' : '▾'}</span>
              </button>
            </div>
            {open && <ul>{gs.map((g) => <GameRow key={g.id} g={g} legs={byGame.get(g.id) ?? []} onPage={onPage.get(g.id) ?? 0} view={view} t={t} showLeague={false} />)}</ul>}
          </section>
        )
      })}
    </div>
  )
}

/** League page: that league's games on the selected date. Standings aren't fetched, so none are shown. */
export function LeaguePage({ name, date, dateText, games, legs, pageLegs, view, t, loading }: {
  name: string; date: string | null; dateText: string; games: Game[]; legs: Leg[]; pageLegs: Leg[]; view: View
  t: Thresholds; loading?: boolean
}) {
  return (
    <main className="mx-auto max-w-3xl rounded-3xl bg-card p-4">
      <a href="#/" className="text-xs text-dim hover:text-ink">‹ All games</a>
      <h2 className="mt-2 text-xl font-bold">{name}</h2>
      {date && <p className="mb-4 text-xs text-dim">{dateText}, {date} (New York date)</p>}
      {loading ? <Empty>Loading games…</Empty>
        : games.length ? <GamesView games={games} legs={legs} pageLegs={pageLegs} view={view} byTime showLeague={false} t={t} collapsed={new Set()} onCollapse={() => {}} />
          : <Empty>{`No ${name} games on this date. `}<a href="#/" className="text-ink underline">See all games</a></Empty>}
    </main>
  )
}

export type SkipItem = {
  reason: string; venue: string; league: string; game: string; kickoff: string; market_id: string | null; label: string
  count: number
}
export type Skipped = { generated_at: string; counts: Record<string, number>; items: SkipItem[] }

const FIRST = 200  // groups reach thousands of items; the rest render on request

export function SkipGroup({ reason, count, items, initiallyOpen = false }: {
  reason: string; count: number; items: SkipItem[]; initiallyOpen?: boolean
}) {
  const [open, setOpen] = useState(initiallyOpen)
  const [all, setAll] = useState(false)
  return (
    <details className="border-t border-line/60" open={initiallyOpen || undefined} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="flex cursor-pointer items-center justify-between gap-3 px-4 py-3 hover:bg-raised/60">
        <span className="font-medium">{reason}</span>
        <span className="rounded-full bg-raised px-2.5 py-0.5 text-xs font-semibold">{count}</span>
      </summary>
      {open && (
        <ul className="pb-2">
          {(all ? items : items.slice(0, FIRST)).map((s, i) => (
            <li key={i} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 px-4 py-1.5 text-xs">
              <span className="min-w-0 truncate text-ink" title={s.label}>{s.label}</span>
              <span className="text-dim">{venueName(s.venue)}{s.count > 1 ? `, ${s.count} markets` : ''}</span>
              <span className="col-span-2 truncate text-dim">{s.game}, {s.league}, {s.kickoff.slice(0, 10)}</span>
            </li>
          ))}
          {!all && items.length > FIRST && (
            <li className="px-4 pt-1">
              <button type="button" onClick={() => setAll(true)} className="rounded-full bg-raised px-3 py-1 text-xs font-semibold hover:bg-line">
                {`Show all ${items.length} items`}
              </button>
            </li>
          )}
        </ul>
      )}
    </details>
  )
}

export function SkippedView({ data }: { data: Skipped }) {
  const byReason = new Map<string, SkipItem[]>()
  for (const s of data.items) byReason.set(s.reason, [...(byReason.get(s.reason) ?? []), s])
  const reasons = Object.entries(data.counts).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
  const total = reasons.reduce((a, [, n]) => a + n, 0)
  return (
    <>
      <p className="mb-4 text-dim">
        {total ? `${total} markets aren't shown as legs. Open a reason to see them.` : 'No markets were skipped in the last refresh.'}
      </p>
      {total > 0 && (
        <div className="overflow-hidden rounded-2xl bg-raised/40">
          {reasons.map(([r, n]) => <SkipGroup key={r} reason={r} count={n} items={byReason.get(r) ?? []} />)}
        </div>
      )}
    </>
  )
}

export function SkippedPage() {
  const { data, error } = useJson<Skipped>('data/skipped.json')
  return (
    <main className="mx-auto max-w-3xl rounded-3xl bg-card p-4">
      <a href="#/" className="text-xs text-dim hover:text-ink">‹ All games</a>
      <h2 className="mt-2 mb-1 text-xl font-bold">Skipped markets</h2>
      {error ? <p className="my-4"><ErrorPill>Skipped list unavailable: {error}</ErrorPill></p>
        : data ? <SkippedView data={data} /> : <Empty>Loading skipped markets…</Empty>}
    </main>
  )
}
