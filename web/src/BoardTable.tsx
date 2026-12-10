// Ranked leg table (SPEC 9), virtualized: Risky can exceed 2,000 rows. Fixed row height, so only the rows
// in view (plus a few) are rendered.
import { useState } from 'react'
import { type Game, type Leg, type Thresholds, ask, chosen, demotedReason, etTime, pairColours } from './board'
import { legHref } from './route'
import { initials, venueName } from './site'
import type { LiveLeg } from './live'
import { Badge, EdgeChip, FlagDot, LiveTags, RateChip, Squares } from './ui'

const ROW = 52
const OVERSCAN = 8
// tick, rank, leg, venue, best ask, edge, hit rate, p_adj, last 10, flag, risky. Streak was dropped to fit 1440 px
// (owner's order: streak first, then one hit-rate chip for team and opponent); it stays on the leg detail.
// Below 720 px of table width (phones, the match page beside a narrow window) only tick, leg, ask, edge and flag
// stay; the leg detail has the rest. A container query, so it follows the table's own width.
const COLS = 'grid-cols-[20px_minmax(0,1fr)_48px_64px_16px] @min-[720px]:grid-cols-[20px_28px_minmax(0,1fr)_72px_96px_64px_100px_36px_104px_16px_48px]'
const WIDE = '@max-[719px]:hidden'

function LegCell({ leg, game }: { leg: Leg; game?: Game }) {
  let badge = null
  if (leg.kind === 'player') {
    badge = <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-raised text-xs font-bold text-ink ring-1 ring-white/15">{initials(leg.player ?? '?')}</span>
  } else if (game) {
    const [hc, ac] = pairColours(game.home, game.away)
    badge = leg.kind === 'team'
      ? (leg.team_id === game.away.id ? <Badge abbr={game.away.abbr} colour={ac} title={game.away.name} />
        : <Badge abbr={game.home.abbr} colour={hc} title={game.home.name} />)
      : <span className="flex shrink-0 [&>*+*]:-ml-1 [&>*]:ring-2 [&>*]:ring-card"><Badge abbr={game.home.abbr} colour={hc} title={game.home.name} /><Badge abbr={game.away.abbr} colour={ac} title={game.away.name} /></span>
  }
  return (
    <div className="flex min-w-0 items-center gap-2.5">
      {badge}
      <div className="min-w-0">
        <a href={legHref(leg)} className="block truncate text-sm font-medium hover:underline" title={leg.label}>{leg.label}</a>
        {game && <div className="truncate text-xs text-dim">{game.home.name} v {game.away.name}, {etTime(game.kickoff)} ET</div>}
      </div>
    </div>
  )
}

export function BoardTable({ legs, games, t, ticked, onTick }: {
  legs: (Leg & LiveLeg)[]; games: Map<string, Game>; t: Thresholds; ticked: Set<string>; onTick: (key: string) => void
}) {
  const [top, setTop] = useState(0)
  const height = Math.min(legs.length * ROW, 680)
  const first = Math.max(0, Math.floor(top / ROW) - OVERSCAN)
  const last = Math.min(legs.length, Math.ceil((top + height) / ROW) + OVERSCAN)

  return (
    <div role="table" aria-label="Legs ranked by edge" aria-rowcount={legs.length + 1} className="@container text-sm">
      <div role="row" className={`grid ${COLS} items-center gap-1.5 border-b border-line px-3 pb-2 text-xs text-dim`}>
        <span role="columnheader"><span className="sr-only">Tick</span></span>
        <span role="columnheader" className={WIDE}>#</span>
        <span role="columnheader">Leg</span>
        <span role="columnheader" className={WIDE}>Venue</span>
        <span role="columnheader">Best ask</span>
        <span role="columnheader">Edge</span>
        <span role="columnheader" className={WIDE} title="hits / games: team, then opponent mirror">Hit rate</span>
        <span role="columnheader" className={WIDE} title="opponent-adjusted probability">p</span>
        <span role="columnheader" className={WIDE}>Last 10</span>
        <span role="columnheader"><span className="sr-only">Flags</span></span>
        <span role="columnheader" className={WIDE}><span className="sr-only">Class</span></span>
      </div>
      <div className="overflow-y-auto" style={{ height }} onScroll={(e) => setTop(e.currentTarget.scrollTop)}>
        <div className="relative" style={{ height: legs.length * ROW }}>
          {legs.slice(first, last).map((l, j) => {
            const i = first + j
            const c = chosen(l)!  // visible() never passes a thin leg
            const risky = l.class === 'risky'
            return (
              <div key={l.key} role="row" aria-rowindex={i + 2} style={{ top: i * ROW, height: ROW }}
                   onClick={(e) => { if (!(e.target as HTMLElement).closest('input, a')) location.hash = legHref(l) }}
                   className={`absolute inset-x-0 grid cursor-pointer ${COLS} items-center gap-1.5 border-b border-line/60 px-3 hover:bg-raised/50 ${risky ? 'bg-risky' : ''}`}>
                <span role="cell">
                  <input type="checkbox" aria-label={`tick ${l.label}`} checked={ticked.has(l.key)} onChange={() => onTick(l.key)}
                         className="h-4 w-4 accent-good" />
                </span>
                <span role="cell" className={`text-xs text-dim ${WIDE}`}>{i + 1}</span>
                <span role="cell" className="min-w-0"><LegCell leg={l} game={games.get(l.game)} /></span>
                <span role="cell" className={`truncate text-xs ${WIDE}`}>{venueName(c.venue)}</span>
                <span role="cell" className="leading-tight">
                  <span className="flex items-center gap-1 font-semibold">{ask(l) === null ? '—' : `${Math.round(ask(l)! * 100)}¢`}<LiveTags leg={l} /></span>
                  <span className={`block text-xs ${c.live ? 'text-good' : 'text-dim'}`} title="New York time of this price: live (fetched in this browser) or the pipeline snapshot">
                    <span className={WIDE}>{c.live ? 'live' : 'snapshot'} </span>{etTime(c.fetched_at)}
                  </span>
                </span>
                <span role="cell"><EdgeChip edge={l.edge_adj} muted={demotedReason(l, t)} /></span>
                <span role="cell" className={WIDE}>
                  <RateChip h={l.team_h} n={l.team_n} strong={t.MIN_HIT_RATE}
                            opp={l.kind === 'team' && l.opp_h !== null && l.opp_n !== null ? [l.opp_h, l.opp_n] : undefined}
                            title={l.kind === 'team' ? `${l.team}: ${l.team_h} hits in ${l.team_n}; opponent mirror: ${l.opp_h} in ${l.opp_n}` : `${l.team_h} hits in ${l.team_n}`} />
                </span>
                <span role="cell" className={`text-xs ${WIDE}`}>{Math.round(l.p_adj * 100)}%</span>
                <span role="cell" className={WIDE}><Squares hits={l.last10} brk={l.season_break} /></span>
                <span role="cell"><FlagDot leg={l} /></span>
                <span role="cell" className={WIDE}>{risky && <span className="rounded-full bg-warn/20 px-2 py-0.5 text-xs font-semibold text-warn">Risky</span>}</span>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
