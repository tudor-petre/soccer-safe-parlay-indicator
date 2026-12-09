// Match page (SPEC 9): header and tabs Legs, Form, Stats, H2H, Lineup (deferred). The match file loads only here.
import { BoardTable } from './BoardTable'
import { type Game, type Thresholds, defaultFilters, etTime, leagueName, pairColours, rank, visible } from './board'
import { useJson } from './data'
import { LegDetail } from './LegDetail'
import { type Item, type LiveLeg, type LiveState, applyLive } from './live'
import { type MatchFile, h2hRows, resultLine } from './match'
import { Empty, ErrorPill, HiddenNote } from './pages'
import { TABS, type Tab, build } from './route'
import { Badge, LiveBar, Squares } from './ui'

const TAB_NAME: Record<Tab, string> = { legs: 'Legs', form: 'Form', stats: 'Stats', h2h: 'H2H', lineup: 'Lineup' }
const METRIC: Record<string, string> = {
  'scored 1+': 'Scored 1+', 'conceded 1+': 'Conceded 1+', 'over 2.5': 'Over 2.5 goals', btts: 'Both teams scored',
  'over 9.5 corners': 'Over 9.5 corners', 'scored first': 'Scored first',
}
const H2H_SCOPE = 'meetings within the last 20 matches'

export function MatchPage({ id, tab, leg, indexGame, t, ticked, onTick, live, items, onRefresh }: {
  id: string; tab: Tab; leg?: string; indexGame?: Game; t: Thresholds; ticked: Set<string>; onTick: (k: string) => void
  live: LiveState; items: Item[]; onRefresh: () => void
}) {
  const { data, error } = useJson<MatchFile>(`data/match/${encodeURIComponent(id)}.json`)
  if (error) {
    return (
      <main className="rounded-3xl bg-card p-4">
        <a href="#/" className="text-xs text-dim hover:text-ink">‹ All games</a>
        <p className="my-6"><ErrorPill>Match data unavailable: {error}</ErrorPill></p>
        <p className="text-dim">This match isn't in the latest refresh, or its file failed to load. Nothing is shown in its place.</p>
      </main>
    )
  }
  if (!data) return <main className="rounded-3xl bg-card p-4"><Empty>Loading match…</Empty></main>
  const game = { ...data.game, home: { ...data.game.home, ...indexGame?.home }, away: { ...data.game.away, ...indexGame?.away } }
  const legs = applyLive(data.legs, live, t.MAX_PRICE)
  const file = { ...data, legs }
  const open = leg !== undefined ? legs.find((l) => l.key === leg) : undefined

  return (
    <div className="min-[900px]:grid min-[900px]:grid-cols-[minmax(0,1fr)_440px] min-[900px]:items-start min-[900px]:gap-5">
      <main className={`min-w-0 rounded-3xl bg-card p-4 ${leg !== undefined ? 'max-[899px]:hidden' : 'min-[900px]:col-span-2'}`}>
        <MatchHeader game={game} />
        <LiveBar items={items} state={live} legs={data.legs} games={new Map([[game.id, game]])} onRefresh={onRefresh} />
        <div role="tablist" aria-label="Match sections" className="mb-4 flex gap-5 overflow-x-auto border-b border-line">
          {TABS.map((k) => (
            <a key={k} role="tab" aria-selected={tab === k} href={build({ page: 'match', id, tab: k })}
               className={`-mb-px border-b-2 pb-2 font-semibold ${tab === k ? 'border-good text-ink' : 'border-transparent text-dim hover:text-ink'}`}>
              {TAB_NAME[k]}
            </a>
          ))}
        </div>
        {tab === 'legs' && <LegsTab file={file} game={game} t={t} ticked={ticked} onTick={onTick} />}
        <div className="mx-auto max-w-2xl">
          {tab === 'form' && <FormTab file={data} game={game} />}
          {tab === 'stats' && <StatsTab file={data} game={game} />}
          {tab === 'h2h' && <H2HTab file={data} game={game} />}
        </div>
        {tab === 'lineup' && (
          <Empty>Lineups are coming later. Predicted lineups need new FotMob fetching, which waits until the history fill is complete.</Empty>
        )}
      </main>
      {leg !== undefined && (
        <LegDetail leg={open} file={file} game={game} t={t} tab={tab} />
      )}
    </div>
  )
}

function MatchHeader({ game }: { game: Game }) {
  const [hc, ac] = pairColours(game.home, game.away)
  const day = new Intl.DateTimeFormat('en-GB', { timeZone: 'America/New_York', weekday: 'short', day: 'numeric', month: 'short' })
    .format(new Date(game.kickoff))
  return (
    <header className="mb-4">
      <a href="#/" className="text-xs text-dim hover:text-ink">‹ All games</a>
      <p className="mt-2 text-center text-xs text-dim">
        <a href={build({ page: 'league', id: game.league_id, date: game.date })} className="hover:text-ink hover:underline">{leagueName(game)}</a>
      </p>
      <div className="mt-3 grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-3">
        <div className="flex min-w-0 flex-col items-center gap-2 text-center">
          <span className="scale-125"><Badge abbr={game.home.abbr} colour={hc} title={game.home.name} /></span>
          <h2 className="mt-1 text-base font-bold leading-tight">{game.home.name}</h2>
        </div>
        <div className="text-center">
          <p className="text-2xl font-bold">{etTime(game.kickoff)}</p>
          <p className="text-xs text-dim">{day}, ET</p>
        </div>
        <div className="flex min-w-0 flex-col items-center gap-2 text-center">
          <span className="scale-125"><Badge abbr={game.away.abbr} colour={ac} title={game.away.name} /></span>
          <h2 className="mt-1 text-base font-bold leading-tight">{game.away.name}</h2>
        </div>
      </div>
    </header>
  )
}

function LegsTab({ file, game, t, ticked, onTick }: {
  file: MatchFile & { legs: LiveLeg[] }; game: Game; t: Thresholds; ticked: Set<string>; onTick: (k: string) => void
}) {
  const shown = rank(visible(file.legs, 'risky', defaultFilters(t), t), t)
  return (
    <>
      {shown.length ? <BoardTable legs={shown} games={new Map([[game.id, game]])} t={t} ticked={ticked} onTick={onTick} />
        : <Empty>{file.legs.length ? 'No legs for this match pass the published thresholds.' : 'No legs published for this match.'}</Empty>}
      <HiddenNote legs={file.legs} />
    </>
  )
}

const teams = (game: Game) => [game.home, game.away] as const

export function FormTab({ file, game }: { file: MatchFile; game: Game }) {
  const colours = pairColours(game.home, game.away)
  const metrics = Object.keys(file.form[game.home.id] ?? file.form[game.away.id] ?? {})
  if (!metrics.length) return <Empty>No past matches published for either team.</Empty>
  return (
    <div className="flex flex-col gap-4">
      <p className="text-xs text-dim">Each team's last 20 matches, newest first. Green: it happened; red: it didn't.</p>
      {metrics.map((m) => (
        <section key={m} className="rounded-2xl bg-raised/40 px-4 py-3">
          <h3 className="mb-2 font-semibold">{METRIC[m] ?? m}</h3>
          {teams(game).map((team, i) => {
            const f = file.form[team.id]?.[m]
            return (
              <div key={team.id} className="grid grid-cols-[32px_minmax(0,1fr)_40px] items-center gap-2 py-1">
                <Badge abbr={team.abbr} colour={colours[i]} title={team.name} />
                {f ? <><Squares hits={f.hits} brk={null} /><span className="text-right text-xs text-dim">{f.h}/{f.n}</span></>
                  : <span className="text-xs text-dim">no matches</span>}
              </div>
            )
          })}
        </section>
      ))}
    </div>
  )
}

export function StatsTab({ file, game }: { file: MatchFile; game: Game }) {
  const [hc, ac] = pairColours(game.home, game.away)
  const metrics = Object.keys(file.form[game.home.id] ?? file.form[game.away.id] ?? {})
  if (!metrics.length) return <Empty>No past matches published for either team.</Empty>
  const pct = (f?: { h: number; n: number }) => (f && f.n ? f.h / f.n : null)
  const chip = (x: number | null, colour: string) => (
    <span style={x !== null ? { background: colour } : undefined}
          className={`min-w-12 rounded-md px-2 py-0.5 text-center text-xs font-semibold ${x !== null ? 'text-white' : 'bg-raised text-dim'}`}>
      {x === null ? '—' : `${Math.round(x * 100)}%`}
    </span>
  )
  return (
    <div>
      <div className="mb-3 flex items-center justify-between">
        <Badge abbr={game.home.abbr} colour={hc} title={game.home.name} />
        <span className="text-xs text-dim">Share of the last 20 matches</span>
        <Badge abbr={game.away.abbr} colour={ac} title={game.away.name} />
      </div>
      <ul className="flex flex-col gap-4">
        {metrics.map((m) => {
          const fh = file.form[game.home.id]?.[m]
          const fa = file.form[game.away.id]?.[m]
          const h = pct(fh), a = pct(fa)
          return (
            <li key={m}>
              <div className="mb-1.5 grid grid-cols-[auto_1fr_auto] items-center gap-3">
                {chip(h, hc)}
                <span className="text-center text-sm">{METRIC[m] ?? m}</span>
                {chip(a, ac)}
              </div>
              <div className="grid grid-cols-2 gap-1" aria-hidden>
                <div className="flex h-1.5 justify-end rounded-full bg-raised"><div className="rounded-full" style={{ width: `${(h ?? 0) * 100}%`, background: hc }} /></div>
                <div className="h-1.5 rounded-full bg-raised"><div className="h-full rounded-full" style={{ width: `${(a ?? 0) * 100}%`, background: ac }} /></div>
              </div>
              <p className="sr-only">{game.home.name} {fh ? `${fh.h} of ${fh.n}` : 'no data'}, {game.away.name} {fa ? `${fa.h} of ${fa.n}` : 'no data'}</p>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

export function H2HTab({ file, game }: { file: MatchFile; game: Game }) {
  const rows = h2hRows(file)
  const names = [game.home.name, game.away.name]
  return (
    <div>
      <p className="mb-3 text-xs text-dim">{`Results only: the teams' ${H2H_SCOPE} of each side.`}</p>
      {rows === null ? <Empty>{`The ${H2H_SCOPE} aren't published for this match yet.`}</Empty>
        : !rows.length ? <Empty>{`No ${H2H_SCOPE}.`}</Empty> : (
          <ul className="overflow-hidden rounded-2xl bg-raised/40">
            {rows.map((r, i) => {
              const x = resultLine(r, names[r.team])
              return (
                <li key={i} className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-3 border-t border-line/60 px-4 py-2.5 first:border-t-0">
                  <span className="truncate text-right">{x.home}</span>
                  <span className="rounded-md bg-raised px-2 py-0.5 text-center font-semibold">{x.score ?? '—'}{r.aet ? ' aet' : ''}</span>
                  <span className="truncate">{x.away}</span>
                  <span className="col-span-3 text-center text-xs text-dim">{r.date}{r.competition ? `, ${r.competition}` : ''}</span>
                </li>
              )
            })}
          </ul>
        )}
    </div>
  )
}
