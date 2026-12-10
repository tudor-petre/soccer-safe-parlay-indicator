// Main page and board table (SPEC 9, step 8). Displays published numbers only; filters hide and show
// published legs and never compute probabilities (SPEC 3).
import { useEffect, useMemo, useRef, useState } from 'react'
import { BoardTable } from './BoardTable'
import { gameOf, nextKickoff, pastedCombo, readCombo, resolve, useDays, withCombo, withComboItems } from './combo'
import { type ComboProps, ComboPanel, ComboSheet } from './ComboPanel'
import {
  type Day, type Filters, type Game, type Index, type Leg, type Thresholds, type View,
  FALLBACK_THRESHOLDS, chosen, clampFilters, crossLeague, defaultFilters, etTime, featured, leagueName, pairColours, priceTime, rank, visible,
} from './board'
import { getJson, loadJson } from './data'
import { type LiveLeg, applyLive, liveItems, useLivePrices } from './live'
import { MatchPage } from './MatchPage'
import { Empty, GamesView, HiddenNote, LeaguePage, SkippedPage } from './pages'
import { legHref, useRoute } from './route'
import { DISCLAIMER, nyDate } from './site'
import { Badge, EdgeChip, LiveBar, LiveTags, Pill, RateChip, SourcePills } from './ui'

function dateLabel(date: string, today: string): string {
  const days = Math.round((Date.parse(date) - Date.parse(today)) / 86400000)
  if (days === 0) return 'Today'
  if (days === 1) return 'Tomorrow'
  if (days === -1) return 'Yesterday'
  return new Intl.DateTimeFormat('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })
    .format(new Date(date))
}

export default function App() {
  const [index, setIndex] = useState<Index | null>(null)
  const [picked, setDate] = useState<string | null>(null)
  const [loaded, setLoaded] = useState<{ date: string; day?: Day; error?: string } | null>(null)
  const [indexError, setIndexError] = useState<string | null>(null)
  const [view, setView] = useState<View>('safe')
  const [byTime, setByTime] = useState(false)
  const [mode, setMode] = useState<'games' | 'board'>('board')  // Board opens first
  const [league, setLeague] = useState<string | null>(null)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [filters, setFilters] = useState<Filters>(defaultFilters(FALLBACK_THRESHOLDS))
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set())
  // ticked legs live in the hash (`combo=`), so a combo survives reload and can be shared
  const [ticked, setTicked] = useState<Set<string>>(() => new Set(typeof location === 'undefined' ? [] : readCombo(location.hash)))
  const [today] = useState(() => nyDate(new Date()))
  const t: Thresholds = index?.thresholds ?? FALLBACK_THRESHOLDS
  const route = useRoute()
  const routeDate = route.page === 'league' ? route.date : undefined
  const date = routeDate && index?.dates.some((d) => d.date === routeDate) ? routeDate : picked  // a league link carries its date

  useEffect(() => {
    getJson<Index>('data/board/index.json')
      .then((ix) => {
        setIndex(ix)
        if (ix.thresholds) setFilters(defaultFilters(ix.thresholds))
        const ds = ix.dates.map((d) => d.date)
        setDate(ds.find((d) => d === today) ?? ds.find((d) => d > today) ?? ds.at(-1) ?? null)
      })
      .catch((e: Error) => setIndexError(e.message))
  }, [today])

  useEffect(() => {
    if (!date) return
    loadJson<Day>(`data/board/${date}.json`)  // shared with the combo's day files: fetched once
      .then((d) => setLoaded({ date, day: d }))
      .catch((e: Error) => setLoaded({ date, error: e.message }))
  }, [date])

  const current = loaded?.date === date ? loaded : null  // a slower answer for another date is ignored
  const day = current?.day ?? null
  const errors = [indexError, current?.error].filter((e): e is string => !!e)

  const games = useMemo(() => new Map(index?.games.map((g) => [g.id, g])), [index])
  const dayGames = useMemo(() => (index?.games ?? []).filter((g) => g.date === date), [index, date])

  // Live Polymarket prices for the games in view (SPEC 8.3). The scope follows the published ranking, so live
  // prices re-sorting the board never changes which games are fetched (and never cancels the queue).
  const pubLegs = useMemo(() => (day?.legs ?? []).filter((l) => !league || l.league === league), [day, league])
  const scope = useMemo(() => {
    if (route.page === 'match') return [games.get(route.id)].filter((g): g is Game => !!g)
    if (route.page === 'league') return dayGames.filter((g) => g.league_id === route.id)
    if (route.page !== 'home' || !day) return []
    if (mode === 'board') {
      const ids = [...new Set(rank(visible(pubLegs, view, filters, t), t).map((l) => l.game))]
      return ids.map((id) => games.get(id)).filter((g): g is Game => !!g)  // liveItems keeps the first 30
    }
    return dayGames.filter((g) => (!league || g.league_id === league) && !collapsed.has(g.league_id))
      .sort((a, b) => a.kickoff.localeCompare(b.kickoff) || a.id.localeCompare(b.id))
  }, [route, games, dayGames, day, mode, pubLegs, view, filters, t, league, collapsed])
  // Combo legs: resolved against their own day files (any date); their games join the live queue after the view's
  const keys = useMemo(() => [...ticked], [ticked])
  const comboDates = useMemo(() => keys.map((k) => games.get(gameOf(k))?.date).filter((d): d is string => !!d), [keys, games])
  const days = useDays(comboDates)
  // a ticked leg drops out when its match kicks off: re-check at the next kickoff, and when the tab shows again
  // (background-tab timers are throttled)
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const next = nextKickoff(keys, games, now)
    const id = next === null ? undefined : setTimeout(() => setNow(Date.now()), next - Date.now() + 1000)
    const onShow = () => { if (document.visibilityState === 'visible') setNow(Date.now()) }
    document.addEventListener('visibilitychange', onShow)
    return () => { clearTimeout(id); document.removeEventListener('visibilitychange', onShow) }
  }, [keys, games, now])
  const res = useMemo(() => resolve(keys, index ? games : null, days, now), [keys, index, games, days, now])
  const items = useMemo(() => withComboItems(liveItems(scope), keys, games, now), [scope, keys, games, now])
  const live = useLivePrices(items)
  const dayLegs = useMemo(() => applyLive(day?.legs ?? [], live.state, t.MAX_PRICE), [day, live.state, t])
  const comboLegs = useMemo(() => applyLive(res.legs, live.state, t.MAX_PRICE), [res.legs, live.state, t])

  const written = useRef<string | null>(null)  // the hash as the app last left it
  useEffect(() => {  // keep `combo=` on whatever route is open, dropped keys left out; replaceState keeps history.state
    const pasted = pastedCombo(location.hash, written.current, keys)
    if (pasted) { setTicked(new Set(pasted)); return }  // another combo link opened in this tab replaces the ticks
    const gone = new Set(res.dropped.map((d) => d.key))
    const want = withCombo(location.hash, keys.filter((k) => !gone.has(k)))
    if (want !== (location.hash || '#/') && !(want === '#/' && !location.hash)) history.replaceState(history.state, '', want)
    written.current = location.hash
  }, [keys, res, route])  // route is parsed afresh from every hash change, so this runs on each one
  const onTick = (k: string) => setTicked((s) => toggle(s, k))
  const comboProps: ComboProps = {
    legs: comboLegs, games, t, pending: res.pending.length, errors: res.errors, dropped: res.dropped,
    onUntick: onTick, onClear: () => setTicked(new Set()),
  }

  const allLegs = useMemo(() => dayLegs.filter((l) => !league || l.league === league), [dayLegs, league])
  const shown = useMemo(() => rank(visible(allLegs, view, filters, t), t), [allLegs, view, filters, t])
  // what each match page lists (Risky, published thresholds), so a game row never says "no legs" when its page has some
  const pageLegs = useMemo(() => visible(allLegs, 'risky', defaultFilters(t), t), [allLegs, t])
  const pick = useMemo(() => featured(dayLegs, t), [dayLegs, t])

  const dates = index?.dates.map((d) => d.date) ?? []
  const di = date ? dates.indexOf(date) : -1
  const toggle = (s: Set<string>, k: string) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n }

  return (
    <div className="min-h-screen px-5 py-5 text-sm">
      <header className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-2">
        <h1 className="text-lg font-bold tracking-tight"><a href="#/">Soccer Safe Parlay Indicator</a></h1>
        {index?.model_version && <span className="text-xs text-dim">model {index.model_version}</span>}
        <SourcePills sources={index?.sources ?? []} errors={errors} live={live.state} />
        {index && <span className="text-xs text-dim">data as of {etTime(index.generated_at)} ET</span>}
        <nav aria-label="Pages" className="flex gap-4 text-sm font-semibold">
          <a href="#/" aria-current={route.page === 'home' ? 'page' : undefined}
             className={route.page === 'home' ? 'text-ink' : 'text-dim hover:text-ink'}>Games</a>
          <a href="#/skipped" aria-current={route.page === 'skipped' ? 'page' : undefined}
             className={route.page === 'skipped' ? 'text-ink' : 'text-dim hover:text-ink'}>Skipped</a>
        </nav>
        <p className="basis-full text-xs text-dim">{DISCLAIMER}</p>
      </header>

      {(route.page === 'home' || route.page === 'league') && index && day && (
        <LiveBar items={items} state={live.state} legs={day.legs} games={games} onRefresh={live.refresh} />
      )}
      {route.page === 'skipped' && <SkippedPage />}
      {route.page !== 'skipped' && !index && (
        <main className="rounded-3xl bg-card p-4">
          <Empty>{indexError ? 'Games could not be loaded, so nothing is shown in their place. Try again after the next refresh.'
            : 'Loading games…'}</Empty>
        </main>
      )}
      {route.page === 'match' && index && (
        <MatchPage id={route.id} tab={route.tab} leg={route.leg} indexGame={games.get(route.id)} t={t} ticked={ticked}
                   onTick={onTick} live={live.state} items={items} onRefresh={live.refresh} />
      )}
      {route.page === 'league' && index && (
        <LeaguePage name={leagueName(index.games.find((g) => g.league_id === route.id) ?? { league: null, league_id: route.id })}
                    date={date} dateText={date ? dateLabel(date, today) : ''} t={t} loading={!!date && !current}
                    games={dayGames.filter((g) => g.league_id === route.id)}
                    legs={rank(visible(dayLegs.filter((l) => l.league === route.id), view, filters, t), t)}
                    pageLegs={visible(dayLegs.filter((l) => l.league === route.id), 'risky', defaultFilters(t), t)} view={view} />
      )}

      {route.page === 'home' && index && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[180px_minmax(0,1fr)_260px]">
          <LeagueList index={index} dayGames={dayGames} legs={day?.legs ?? []} view={view} filters={filters} t={t}
                      league={league} onPick={setLeague} />

          <main className="min-w-0 rounded-3xl bg-card p-4">
            <div className="mb-3 flex items-center justify-between">
              <button type="button" aria-label="Previous date" disabled={di <= 0} onClick={() => setDate(dates[di - 1])}
                      className="h-9 w-9 rounded-full bg-raised text-lg disabled:opacity-30">‹</button>
              <label className="flex items-center gap-2 font-semibold">
                <span className="sr-only">Date (New York)</span>
                <select value={date ?? ''} onChange={(e) => setDate(e.target.value)}
                        className="rounded-full bg-raised px-3 py-1.5 text-center">
                  {dates.map((d) => <option key={d} value={d}>{dateLabel(d, today)} ({d})</option>)}
                </select>
              </label>
              <button type="button" aria-label="Next date" disabled={di < 0 || di >= dates.length - 1}
                      onClick={() => setDate(dates[di + 1])}
                      className="h-9 w-9 rounded-full bg-raised text-lg disabled:opacity-30">›</button>
            </div>

            <div className="mb-3 flex flex-wrap items-center gap-2">
              <Pill on={view === 'safe'} onClick={() => setView('safe')}>Safe</Pill>
              <Pill on={view === 'risky'} onClick={() => setView('risky')} title="Adds major-league legs that miss the safe thresholds">Risky</Pill>
              {mode === 'games' && <Pill on={byTime} onClick={() => setByTime(!byTime)}>By time</Pill>}
              <Pill on={filtersOpen} onClick={() => setFiltersOpen(!filtersOpen)}>Filter</Pill>
              <div role="tablist" className="ml-auto flex gap-4">
                {(['games', 'board'] as const).map((m) => (
                  <button key={m} role="tab" type="button" aria-selected={mode === m} onClick={() => setMode(m)}
                          className={`border-b-2 pb-1 font-semibold ${mode === m ? 'border-good text-ink' : 'border-transparent text-dim'}`}>
                    {m === 'games' ? 'Games' : 'Board'}
                  </button>
                ))}
              </div>
            </div>

            {filtersOpen && <FilterPanel filters={filters} t={t} onChange={setFilters} />}
            {league && (
              <p className="mb-3 text-xs text-dim">
                Showing {leagueName(dayGames.find((g) => g.league_id === league) ?? index.games.find((g) => g.league_id === league)!)} only.{' '}
                <button type="button" className="text-ink underline" onClick={() => setLeague(null)}>Show all leagues</button>
              </p>
            )}

            {!date && <Empty>No games in the next 7 days.</Empty>}
            {date && !current && <Empty>Loading legs…</Empty>}
            {current?.error && <Empty>Legs for this date could not be loaded, so none are shown. Try again after the next refresh.</Empty>}
            {day && day.legs.length === 0 && <Empty>No legs published for {dateLabel(date!, today).toLowerCase()}. The games are listed below without legs.</Empty>}

            {day && mode === 'games' && (
              <GamesView games={dayGames.filter((g) => !league || g.league_id === league)} legs={shown} pageLegs={pageLegs} view={view} byTime={byTime}
                         t={t} date={date ?? undefined} collapsed={collapsed} onCollapse={(k) => setCollapsed((s) => toggle(s, k))} />
            )}
            {day && mode === 'board' && (
              <>
                {allLegs.length > 0 && allLegs.filter(crossLeague).length * 2 > allLegs.length && (
                  <p className="mb-3 rounded-2xl bg-warn/10 px-4 py-3 text-warn">
                    Most of today's legs compare teams whose records come from different leagues, so their edges aren't
                    comparable and are greyed. They rank below legs whose records share a league.
                  </p>
                )}
                {shown.length ? <BoardTable legs={shown} games={games} t={t} ticked={ticked} onTick={onTick} />
                  : day.legs.length > 0 && <Empty>No legs pass the current view and filters. Try Risky or loosen a filter.</Empty>}
              </>
            )}
            {day && <HiddenNote legs={allLegs} />}
          </main>

          <aside className="flex flex-col gap-5">
            <Featured leg={pick} game={pick ? games.get(pick.game) : undefined} t={t} />
            <div className="hidden rounded-3xl bg-card p-4 min-[900px]:block"><ComboPanel {...comboProps} /></div>
          </aside>
        </div>
      )}
      <ComboSheet props={comboProps} wide={route.page !== 'home'} />
    </div>
  )
}

function FilterPanel({ filters, t, onChange }: { filters: Filters; t: Thresholds; onChange: (f: Filters) => void }) {
  const set = (k: keyof Filters, v: string) => onChange(clampFilters({ ...filters, [k]: Number(v) }, t))
  const rows: [keyof Filters, string, number, number, number, string][] = [
    ['safeP', 'Min probability (p)', t.SAFE_P_MIN, 1, 0.01, `at least ${t.SAFE_P_MIN}`],
    ['minHit', 'Min hit rate', t.MIN_HIT_RATE, 1, 0.01, `at least ${t.MIN_HIT_RATE}`],
    ['minGames', 'Min games', t.MIN_GAMES, 20, 1, `at least ${t.MIN_GAMES}`],
    ['maxPrice', 'Max ask', 0.01, t.MAX_PRICE, 0.01, `at most ${t.MAX_PRICE}`],
  ]
  return (
    <div className="mb-4 grid grid-cols-2 gap-3 rounded-2xl bg-raised p-4 md:grid-cols-4">
      {rows.map(([k, label, min, max, step, bound]) => (
        <label key={k} className="flex flex-col gap-1">
          <span className="font-medium">{label}</span>
          <input type="number" min={min} max={max} step={step} value={filters[k]} onChange={(e) => set(k, e.target.value)}
                 className="rounded-lg bg-card px-2 py-1" />
          <span className="text-xs text-dim">Published bound: {bound}</span>
        </label>
      ))}
      <p className="col-span-full text-xs text-dim">
        Filters can only tighten the published thresholds. Safe-leg thresholds don't apply to Risky legs.{' '}
        <button type="button" className="text-ink underline" onClick={() => onChange(defaultFilters(t))}>Reset</button>
      </p>
    </div>
  )
}

function LeagueList({ index, dayGames, legs, view, filters, t, league, onPick }: {
  index: Index; dayGames: Game[]; legs: Leg[]; view: View; filters: Filters; t: Thresholds
  league: string | null; onPick: (l: string | null) => void
}) {
  const names = new Map(index.games.map((g) => [g.league_id, leagueName(g)]))
  const counts = new Map<string, number>()
  for (const l of visible(legs, view, filters, t)) counts.set(l.league, (counts.get(l.league) ?? 0) + 1)
  const today = new Set(dayGames.map((g) => g.league_id))
  const majors = (index.major_leagues ?? []).filter((id) => names.has(id))
  const others = [...today].filter((id) => !majors.includes(id) && counts.get(id))
    .sort((a, b) => names.get(a)!.localeCompare(names.get(b)!))
  const item = (id: string) => (
    <li key={id}>
      <button type="button" onClick={() => onPick(league === id ? null : id)} aria-pressed={league === id}
              className={`flex w-full items-center justify-between rounded-xl px-3 py-2 text-left ${league === id ? 'bg-raised' : 'hover:bg-raised'} ${today.has(id) ? '' : 'text-dim'}`}>
        <span>{names.get(id)}</span>
        {counts.get(id) ? <span className="text-xs text-dim">{counts.get(id)}</span> : null}
      </button>
    </li>
  )
  return (
    <nav aria-label="Leagues" className="flex flex-col gap-3">
      {majors.length > 0 && (
        <section className="rounded-3xl bg-card p-2">
          <h2 className="px-3 py-2 font-semibold">Top leagues</h2>
          <ul>{majors.map(item)}</ul>
        </section>
      )}
      <details className="rounded-3xl bg-card p-2" open={!majors.length}>
        <summary className="cursor-pointer px-3 py-2 font-semibold">All leagues</summary>
        <ul>{(majors.length ? others : [...today].sort((a, b) => names.get(a)!.localeCompare(names.get(b)!))).map(item)}</ul>
        {majors.length > 0 && !others.length && <p className="px-3 py-2 text-xs text-dim">No legs in other leagues on this date.</p>}
      </details>
    </nav>
  )
}

function Featured({ leg, game, t }: { leg: (Leg & LiveLeg) | null; game?: Game; t: Thresholds }) {
  return (
    <section className="rounded-3xl bg-card p-4">
      <h2 className="mb-3 font-semibold">Featured</h2>
      {!leg ? <p className="text-dim">No featured leg today: no safe leg has a positive edge without an orange or red flag.</p> : (
        <div className="flex flex-col gap-3">
          <div className="flex items-center gap-3">
            {game && leg.team_id && (
              <Badge abbr={leg.team_id === game.away.id ? game.away.abbr : game.home.abbr}
                     colour={pairColours(game.home, game.away)[leg.team_id === game.away.id ? 1 : 0]} />
            )}
            <div className="min-w-0">
              <a href={legHref(leg)} className="font-semibold hover:underline">{leg.label}</a>
              {game && <p className="text-xs text-dim">{game.home.name} v {game.away.name}, {etTime(game.kickoff)} ET</p>}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <EdgeChip edge={leg.edge_adj} />
            <RateChip h={leg.team_h} n={leg.team_n} strong={t.MIN_HIT_RATE} title="hits / games" />
            <span className="text-xs text-dim">p {Math.round(leg.p_adj * 100)}%</span>
            <span className="text-xs text-dim">
              ask {Math.round((chosen(leg)!.ask ?? 0) * 100)}¢, {priceTime(chosen(leg)!)} ET
            </span>
            <LiveTags leg={leg} full />
          </div>
        </div>
      )}
    </section>
  )
}
