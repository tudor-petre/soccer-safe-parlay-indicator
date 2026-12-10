// Small display pieces for the main page (SPEC 9). Display only.
import type { ReactNode } from 'react'
import { type Game, type Leg, type Source, etTime } from './board'
import { type Item, type LiveLeg, type LiveState, effective } from './live'
import { venueName } from './site'

export function Badge({ abbr, colour, title }: { abbr: string; colour: string; title?: string }) {
  return (
    <span title={title} style={{ background: colour }}
          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-bold text-white ring-1 ring-white/15">
      {abbr}
    </span>
  )
}

const sign = (x: number, d = 1) => `${x >= 0 ? '+' : '−'}${Math.abs(x).toFixed(d)}`

/** Edge in cents per $1 contract, sign always written; greyed with a reason when it doesn't compare. */
export function EdgeChip({ edge, muted }: { edge: number | null; muted?: string | null }) {
  const tone = muted || edge === null ? 'bg-raised text-dim' : edge >= 0 ? 'bg-good text-white' : 'bg-bad text-white'
  return (
    <span title={edge === null ? 'no usable price, so no edge' : muted ?? `edge ${sign(edge * 100)}¢ per $1 contract`}
          className={`inline-block min-w-14 rounded-md px-1.5 py-0.5 text-center text-xs font-semibold ${tone}`}>
      {edge === null ? '—' : `${sign(edge * 100)}¢`}
    </span>
  )
}

/** h/n, green when strong (>= MIN_HIT_RATE), orange when borderline. Team legs fold in the opponent mirror. */
export function RateChip({ h, n, strong, title, opp }: { h: number; n: number; strong: number; title: string; opp?: [number, number] }) {
  const ok = h / n >= strong && (!opp || opp[0] / opp[1] >= strong)
  return (
    <span title={title} className={`whitespace-nowrap rounded-md px-1.5 py-0.5 text-xs font-semibold ${ok ? 'bg-good/20 text-good' : 'bg-warn/20 text-warn'}`}>
      {h}/{n}{opp && <span className="font-normal opacity-80"> v {opp[0]}/{opp[1]}</span>}
    </span>
  )
}

export function Squares({ hits, brk }: { hits: boolean[]; brk: number | null }) {
  return (
    <span className="flex items-center gap-0.5" aria-label={`last ${hits.length}: ${hits.filter(Boolean).length} hits, newest first`}>
      {hits.map((h, i) => (
        <span key={i} className="flex items-center gap-0.5">
          {brk === i && <span title="season break" className="mx-0.5 h-3 w-px bg-dim" />}
          <span className={`h-2 w-2 rounded-[2px] ${h ? 'bg-good' : 'bg-bad'}`} />
        </span>
      ))}
    </span>
  )
}

const FLAG_BG: Record<string, string> = { red: 'bg-bad', orange: 'bg-warn', yellow: 'bg-yellow-300', grey: 'bg-gray-400' }

export function FlagDot({ leg }: { leg: Leg }) {
  if (!leg.flag) return null
  const text = leg.flags.map((f) => `${f.level}: ${f.text}`).join('\n')
  return (
    <span title={text} aria-label={`flags: ${text}`}
          className={`inline-flex h-4 w-4 items-center justify-center rounded-full ${FLAG_BG[leg.flag]}`}>
      <span className="h-1.5 w-1.5 rounded-full bg-black/60" />
    </span>
  )
}

export function Pill({ on, onClick, children, title }: { on: boolean; onClick: () => void; children: ReactNode; title?: string }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={on} title={title}
            className={`rounded-full px-3.5 py-1.5 text-sm font-medium ${on ? 'bg-ink text-page' : 'bg-raised text-ink hover:bg-line'}`}>
      {children}
    </button>
  )
}

/** Source pills. Polymarket says "live" once a game's live prices landed and nothing failed, else "snapshot";
 * Kalshi is always "snapshot (CORS)" (SPEC 8.3). A source that failed in the pipeline shows ✗. */
export function SourcePills({ sources, errors, live }: { sources: Source[]; errors: string[]; live?: LiveState }) {
  const polyLive = !!live && !live.failed && Object.values(live.games).some((g) => g.markets)
  const word = (s: Source) => !s.ok ? '✗' : s.source === 'polymarket' ? (polyLive ? 'live' : 'snapshot')
    : s.source === 'kalshi' ? 'snapshot (CORS)' : '✓'
  return (
    <div className="flex flex-wrap items-center gap-2">
      {sources.map((s) => (
        <span key={s.source} title={s.source === 'polymarket' && live?.failed ? live.failed : s.message ?? `fetched ${s.fetched_at}`}
              className={`rounded-full px-3 py-1 text-xs font-semibold ${s.ok ? 'bg-good/15 text-good' : 'bg-bad text-white'}`}>
          {venueName(s.source)} {word(s)}
        </span>
      ))}
      {errors.map((e) => (
        <span key={e} className="rounded-full bg-bad px-3 py-1 text-xs font-semibold text-white">data unavailable: {e}</span>
      ))}
    </div>
  )
}

const TAGS: [keyof LiveLeg, string, string][] = [
  ['above_max', 'above max', 'now above max price: the live ask is above the published maximum; the class is unchanged'],
  ['stale', 'stale', 'stale price: the chosen contract is a snapshot more than 30 min older than the live prices'],
  ['no_live_ask', 'no live ask', 'no live ask: no contract has a price now; the snapshot is shown'],
  ['no_usable_live', 'no usable live price', 'no usable live price: every live ask is an empty book (ask 95¢+ with no bid, or spread above 50¢); the snapshot is shown'],
]

/** Live-price tags on a leg. `full` writes the whole sentence (leg detail, Featured). */
export function LiveTags({ leg, full = false }: { leg: LiveLeg; full?: boolean }) {
  const on = TAGS.filter(([k]) => leg[k])
  if (!on.length) return null
  return (
    <>
      {on.map(([k, short, long]) => (
        <span key={k} title={long} className="whitespace-nowrap rounded-md bg-warn/20 px-1.5 py-0.5 text-xs font-semibold text-warn">
          {full ? long.split(':')[0] : short}
        </span>
      ))}
    </>
  )
}

const STATUS = { queued: 'queued', loading: 'loading…', live: 'live', snapshot: 'snapshot' }

/** Live price progress for the games in view, and the manual refresh (no polling, SPEC 8.3). */
export function LiveBar({ items, state, legs, games, onRefresh }: {
  items: Item[]; state: LiveState; legs: Leg[]; games: Map<string, Game>; onRefresh: () => void
}) {
  const eff = effective(state, legs)
  return (
    <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-2xl bg-card px-4 py-2 text-xs" aria-live="polite">
      <button type="button" onClick={onRefresh} className="rounded-full bg-raised px-3 py-1 font-semibold hover:bg-line">Refresh prices</button>
      {state.failed ? <span className="text-warn">Polymarket prices unavailable, showing snapshot ({state.failed}).</span>
        : !items.length ? <span className="text-dim">No Polymarket games before kickoff in view; prices are the snapshot.</span>
          : <span className="text-dim">Polymarket live prices:</span>}
      {!state.failed && items.map((i) => {
        const g = eff[i.id]
        const gm = games.get(i.id)
        const name = gm ? `${gm.home.abbr}–${gm.away.abbr}` : i.id
        const text = !g ? 'queued' : g.status === 'live' && g.at ? `live ${etTime(g.at)}` : STATUS[g.status]
        return (
          <span key={i.id} title={g?.reason} className={g?.status === 'live' ? 'text-good' : g?.status === 'snapshot' ? 'text-warn' : 'text-dim'}>
            {name} {text}
          </span>
        )
      })}
      <span className="text-dim">Kalshi prices stay snapshot (the browser can't reach Kalshi).</span>
    </div>
  )
}
