// Small display pieces for the main page (SPEC 9). Display only.
import type { ReactNode } from 'react'
import type { Leg, Source } from './board'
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
export function EdgeChip({ edge, muted }: { edge: number; muted?: string | null }) {
  const tone = muted ? 'bg-raised text-dim' : edge >= 0 ? 'bg-good text-white' : 'bg-bad text-white'
  return (
    <span title={muted ?? `edge ${sign(edge * 100)}¢ per $1 contract`}
          className={`inline-block min-w-14 rounded-md px-1.5 py-0.5 text-center text-xs font-semibold ${tone}`}>
      {sign(edge * 100)}¢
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

export function SourcePills({ sources, errors }: { sources: Source[]; errors: string[] }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {sources.map((s) => (
        <span key={s.source} title={s.message ?? `fetched ${s.fetched_at}`}
              className={`rounded-full px-3 py-1 text-xs font-semibold ${s.ok ? 'bg-good/15 text-good' : 'bg-bad text-white'}`}>
          {venueName(s.source)} {s.ok ? '✓' : '✗'}
        </span>
      ))}
      {errors.map((e) => (
        <span key={e} className="rounded-full bg-bad px-3 py-1 text-xs font-semibold text-white">data unavailable: {e}</span>
      ))}
    </div>
  )
}
