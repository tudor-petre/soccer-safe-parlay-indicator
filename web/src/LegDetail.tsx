// Leg detail (SPEC 9): side panel from 900 px, full page below. Shows the published numbers behind one leg.
import type { ReactNode } from 'react'
import { type Game, type Thresholds, demotedReason, pairColours, priceTime, unpriced } from './board'
import { type DetailContract, type DetailLeg, FLAG_HELP, type MatchFile, type Window, missingText, splitWindow, windowRows } from './match'
import { closeLeg, type Tab } from './route'
import { venueName } from './site'
import type { LiveLeg } from './live'
import { EdgeChip, LiveTags, Squares } from './ui'

const pct = (x: number) => `${(x * 100).toFixed(1)}%`
const cents = (x: number | null | undefined, d = 1) => (x === null || x === undefined ? '—' : `${(x * 100).toFixed(d)}¢`)
const SHORT = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })
const FLAG_DOT: Record<string, string> = { red: 'bg-bad', orange: 'bg-warn', yellow: 'bg-yellow-300', grey: 'bg-gray-400' }

export function LegDetail({ leg, file, game, t, tab }: {
  leg?: DetailLeg & LiveLeg; file: MatchFile; game: Game; t: Thresholds; tab: Tab
}) {
  return (
    <aside aria-label="Leg detail"
           className="rounded-3xl bg-card p-4 min-[900px]:sticky min-[900px]:top-5 min-[900px]:max-h-[calc(100vh-2.5rem)] min-[900px]:overflow-y-auto">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-lg font-bold leading-snug">{leg?.label ?? 'Leg not found'}</h2>
          <p className="text-xs text-dim">{game.home.name} v {game.away.name}</p>
        </div>
        <button type="button" onClick={() => closeLeg(game.id, tab)} aria-label="Close leg detail"
                className="h-9 w-9 shrink-0 rounded-full bg-raised text-lg hover:bg-line">×</button>
      </div>
      {!leg ? <p className="text-dim">This leg isn't in the latest refresh for this match, so there is nothing to show.</p>
        : <LegBody leg={leg} file={file} game={game} t={t} />}
    </aside>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className="border-t border-line/60 py-4"><h3 className="mb-2 font-semibold">{title}</h3>{children}</section>
}

function LegBody({ leg, file, game, t }: { leg: DetailLeg & LiveLeg; file: MatchFile; game: Game; t: Thresholds }) {
  const note = demotedReason(leg, t)
  const noPrice = unpriced(leg)
  const oppName = leg.team_id === game.home.id ? game.away.name : game.home.name
  return (
    <>
      {note && !noPrice && <p className="mb-3 rounded-2xl bg-raised px-3 py-2 text-xs text-dim">Edge greyed, {note}.</p>}
      {noPrice && <p className="mb-3 rounded-2xl bg-raised px-3 py-2 text-xs text-dim">
        No usable price ({leg.flags.find((f) => f.code === 'no_usable_price')?.text.replace('no usable price: ', '') ?? 'empty book'}):
        no contract is chosen and there is no edge. The leg is thin and isn't shown on the board.</p>}
      <div className="mb-1 flex flex-wrap items-center gap-2">
        {!noPrice && <EdgeChip edge={leg.edge_adj} muted={note} />}
        <span className="text-xs text-dim">{leg.class === 'risky' ? 'Risky' : leg.class === 'safe' ? 'Safe' : leg.class.replace('_', ' ')}</span>
        <LiveTags leg={leg} full />
      </div>

      <Section title="Prices">
        <div className="flex flex-col gap-2">
          {leg.contracts.map((c, i) => <PriceBlock key={i} c={c} chosen={i === leg.best} rules={c.rules !== undefined ? file.rules[c.rules] : undefined} />)}
        </div>
      </Section>

      <Section title="Probability and edge">
        <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1">
          <dt className="text-dim">Model probability (p_adj)</dt><dd className="font-semibold">{pct(leg.p_adj)}</dd>
          <dt className="text-dim">Raw hit rate (p_raw)</dt><dd>{pct(leg.p_raw)}</dd>
          <dt className="text-dim">Edge on p_adj</dt><dd>{noPrice ? '—' : cents(leg.edge_adj)}</dd>
          {leg.edge_raw !== undefined && !noPrice && <><dt className="text-dim">Edge on p_raw</dt><dd>{cents(leg.edge_raw)}</dd></>}
          <dt className="text-dim">Streak</dt><dd>{leg.streak}</dd>
        </dl>
        {leg.kind === 'team' && leg.opp_h !== null && leg.opp_n !== null && (
          <table className="mt-3 w-full text-left text-xs">
            <thead className="text-dim"><tr><th className="font-normal">Part</th><th className="font-normal">Hits</th><th className="font-normal">Raw</th><th className="font-normal">Shrunk</th></tr></thead>
            <tbody>
              <tr><td>{leg.team}</td><td>{leg.team_h}/{leg.team_n}</td><td>{pct(leg.team_h / leg.team_n)}</td><td>{leg.components ? pct(leg.components.team_s) : '—'}</td></tr>
              <tr><td>{oppName} (mirror)</td><td>{leg.opp_h}/{leg.opp_n}</td><td>{pct(leg.opp_h / leg.opp_n)}</td><td>{leg.components ? pct(leg.components.opp_s) : '—'}</td></tr>
            </tbody>
          </table>
        )}
        <p className="mt-2 text-xs text-dim">
          {leg.kind === 'team'
            ? leg.components ? `p_adj = ${leg.components.w} × team + ${1 - leg.components.w} × mirror, both shrunk toward the prior.` : 'Shrunk parts not published for this refresh yet.'
            : leg.kind === 'pooled' ? `Both teams' matches pooled: ${leg.team_h} hits in ${leg.team_n}, shrunk toward the prior.`
              : `${leg.player}: ${leg.team_h} hits in ${leg.team_n} matches, shrunk toward the prior.`}
        </p>
        <div className="mt-2 flex items-center gap-2 text-xs text-dim">Last 10 <Squares hits={leg.last10} brk={leg.season_break} /></div>
      </Section>

      {leg.flags.length > 0 && (
        <Section title="Flags">
          <ul className="flex flex-col gap-2.5">
            {leg.flags.map((f) => (
              <li key={f.code} className="grid grid-cols-[12px_1fr] gap-2">
                <span className={`mt-1 h-3 w-3 rounded-full ${FLAG_DOT[f.level] ?? 'bg-gray-400'}`} aria-label={f.level} />
                <span><span className="block">{FLAG_HELP[f.code] ?? f.text}</span><span className="text-xs text-dim">{f.text}</span></span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      <WindowSection title={leg.kind === 'pooled' ? 'Both teams’ matches' : leg.kind === 'player' ? `${leg.player}’s matches` : `${leg.team}’s matches`}
                     w={leg.window.team} file={file} game={game} line={leg.line} />
      {leg.window.opp && <WindowSection title={`Opponent mirror: ${oppName}’s matches`} w={leg.window.opp} file={file} game={game} line={leg.line} />}
      {missingText(leg.missing).map((m) => <p key={m} className="text-xs text-dim">{m}, left out of the window.</p>)}
    </>
  )
}

function PriceBlock({ c, chosen, rules }: { c: DetailContract; chosen: boolean; rules?: string }) {
  return (
    <div className={`rounded-2xl p-3 ${chosen ? 'bg-good/10 ring-1 ring-good/50' : 'bg-raised/50'}`}>
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <span className="font-semibold">{venueName(c.venue)} <span className="font-normal text-dim">{c.side.toUpperCase()}</span></span>
        <span className="flex items-center gap-2">
          <span className={`text-xs ${c.live ? 'text-good' : 'text-dim'}`}
                title={c.live ? 'fetched in this browser' : c.venue === 'kalshi' ? 'pipeline snapshot (the browser can\'t reach Kalshi)' : 'pipeline snapshot'}>
            {priceTime(c)} ET
          </span>
          {chosen && <span className="rounded-full bg-good px-2 py-0.5 text-xs font-semibold text-white">Cheapest, used</span>}
        </span>
      </div>
      {c.label && <p className="mb-1.5 truncate text-xs text-dim" title={c.label}>{c.label}</p>}
      <dl className="grid grid-cols-5 gap-x-2 gap-y-1 text-xs">
        {([['Ask', cents(c.ask, 0)], ['Bid', cents(c.bid, 0)], ['Spread', cents(c.spread, 0)], ['Fee', cents(c.fee)], ['All-in', cents(c.cost)]] as const).map(([k, v]) => (
          <div key={k}><dt className="text-dim">{k}</dt><dd className="font-semibold">{v}</dd></div>
        ))}
      </dl>
      {rules && (
        <details className="mt-2 text-xs">
          <summary className="cursor-pointer text-dim hover:text-ink">Rules</summary>
          <p className="mt-1 whitespace-pre-line text-dim">{rules}</p>
        </details>
      )}
    </div>
  )
}

function WindowSection({ title, w, file, game, line }: { title: string; w: Window; file: MatchFile; game: Game; line: number | null }) {
  const rows = windowRows(file, w)
  const split = splitWindow(rows)
  const colours = pairColours(game.home, game.away)
  const abbrs = [game.home.abbr, game.away.abbr]
  const pooled = new Set(rows.map((r) => r.team)).size > 1
  const tally = (x: { name: string; h: number; n: number }) => (
    <span key={x.name} className="rounded-full bg-raised px-2.5 py-0.5 text-xs">{x.name} <b>{x.h}/{x.n}</b></span>
  )
  return (
    <Section title={title}>
      {!rows.length ? <p className="text-dim">No matches published.</p> : (
        <>
          <div className="mb-2 flex flex-wrap gap-1.5">{split.byCompetition.map(tally)}</div>
          <div className="mb-3 flex flex-wrap gap-1.5">{[split.home, split.away].filter((x) => x.n).map(tally)}</div>
          <table className="w-full table-fixed text-left text-xs">
            <thead className="text-dim">
              <tr>
                <th className="w-[4.5rem] font-normal">Date</th>
                <th className="font-normal">Opponent</th>
                <th className="w-7 font-normal">H/A</th>
                <th className="w-16 font-normal" title={line === null ? undefined : `compared with the line ${line}`}>{line === null ? 'Value' : `v ${line}`}</th>
                <th className="w-5 font-normal"><span className="sr-only">Hit</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i} className="border-t border-line/40">
                  <td className="py-1 text-dim" title={r.date}>{SHORT.format(new Date(r.date))}</td>
                  <td className="truncate py-1" title={`${r.opponent}${r.competition ? `, ${r.competition}` : ''}`}>
                    {pooled && <span className="mr-1 rounded px-1 text-white" style={{ background: colours[r.team] }}>{abbrs[r.team]}</span>}
                    {r.opponent}
                    <span className="block truncate text-dim">{r.competition}</span>
                  </td>
                  <td className="py-1">{r.ha}</td>
                  <td className="truncate py-1">{r.value ?? r.score ?? '—'}</td>
                  <td className="py-1"><span className={`block h-2.5 w-2.5 rounded-[2px] ${r.hit ? 'bg-good' : 'bg-bad'}`} aria-label={r.hit ? 'hit' : 'miss'} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </Section>
  )
}
