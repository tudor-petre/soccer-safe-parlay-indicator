// Minimal "site is alive" page (step 7). The real UI is step 8 (SPEC 9).
// Displays published numbers only; it never computes probabilities (SPEC 3).
import { useEffect, useState } from 'react'
import { DISCLAIMER, nyDate } from './site'

type Source = { source: string; ok: boolean; message: string | null; fetched_at: string }
type Game = { id: string; date: string; home: { name: string }; away: { name: string } }
type Index = { generated_at: string; sources: Source[]; dates: { date: string; games: number; legs: number }[]; games: Game[] }
type Contract = { venue: string; side: string; ask: number | null }
type Flag = { level: string; code: string; text: string }
type Leg = {
  key: string; game: string; label: string; class: string; p_adj: number; edge_adj: number
  best: number; contracts: Contract[]; flags: Flag[]; flag: string | null
}

const FLAG_COLOUR: Record<string, string> = { red: 'bg-red-500', orange: 'bg-orange-400', yellow: 'bg-yellow-300', grey: 'bg-gray-400' }

async function getJson<T>(path: string): Promise<T> {
  const r = await fetch(path, { cache: 'no-store' })
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`)
  return r.json() as Promise<T>
}

export default function App() {
  const [index, setIndex] = useState<Index | null>(null)
  const [day, setDay] = useState<{ date: string; legs: Leg[] } | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    getJson<Index>('data/board/index.json')
      .then(async (ix) => {
        setIndex(ix)
        const today = nyDate(new Date())
        const pick = ix.dates.find((d) => d.date === today) ?? ix.dates.find((d) => d.date > today)
        if (pick) setDay(await getJson(`data/board/${pick.date}.json`))
      })
      .catch((e: Error) => setError(e.message))
  }, [])

  const games = new Map(index?.games.map((g) => [g.id, `${g.home.name} v ${g.away.name}`]))
  const legs = [...(day?.legs ?? [])].sort((a, b) => b.edge_adj - a.edge_adj)

  return (
    <div className="min-h-screen bg-neutral-950 p-6 text-sm text-white">
      <header className="flex flex-wrap items-center gap-3">
        <h1 className="mr-4 text-lg font-semibold">Soccer Safe Parlay Indicator</h1>
        {index?.sources.map((s) => (
          <span key={s.source} title={s.message ?? ''}
                className={`rounded-full px-3 py-1 ${s.ok ? 'bg-green-800' : 'bg-red-800'}`}>
            {s.source} {s.ok ? '✓' : '✗'}
          </span>
        ))}
        {error && <span className="rounded-full bg-red-800 px-3 py-1">data unavailable: {error}</span>}
        {index && (
          <span className="text-neutral-400">
            data as of {new Date(index.generated_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
          </span>
        )}
      </header>
      <p className="mt-2 text-neutral-400">{DISCLAIMER}</p>

      {day && (
        <section className="mt-6 rounded-2xl bg-neutral-900 p-4">
          <h2 className="mb-3 font-semibold">Legs for {day.date} (New York), by edge</h2>
          <table className="w-full text-left">
            <thead className="text-neutral-400">
              <tr>
                <th>Leg</th><th>Game</th><th>Class</th><th>p_adj</th><th>Cheapest ask</th><th>Edge</th><th>Flags</th>
              </tr>
            </thead>
            <tbody>
              {legs.map((l) => {
                const c = l.contracts[l.best]
                return (
                  <tr key={l.key} className="border-t border-neutral-800">
                    <td>{l.label}</td>
                    <td className="text-neutral-400">{games.get(l.game)}</td>
                    <td>{l.class}</td>
                    <td>{l.p_adj.toFixed(3)}</td>
                    <td>{c.ask?.toFixed(2)} {c.venue} {c.side.toUpperCase()}</td>
                    <td className={l.edge_adj >= 0 ? 'text-green-400' : 'text-red-400'}>
                      {l.edge_adj >= 0 ? '+' : ''}{l.edge_adj.toFixed(3)}
                    </td>
                    <td title={l.flags.map((f) => f.text).join('\n')}>
                      {l.flag && <span className={`mr-2 inline-block h-2 w-2 rounded-full ${FLAG_COLOUR[l.flag]}`} />}
                      {l.flags.map((f) => f.code).join(', ')}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </section>
      )}
      {index && !day && !error && <p className="mt-6 text-neutral-400">No legs today or on a later date.</p>}
    </div>
  )
}
