// Hash routes (step 9): deep links and reloads work on GitHub Pages without server rewrites, and every link is a
// plain <a href="#/…"> so the browser's history gives back and forward.
import { useSyncExternalStore } from 'react'

export const TABS = ['legs', 'form', 'stats', 'h2h', 'lineup'] as const
export type Tab = (typeof TABS)[number]
export type Route =
  | { page: 'home' }
  | { page: 'match'; id: string; tab: Tab; leg?: string }
  | { page: 'league'; id: string; date?: string }
  | { page: 'skipped' }

export function parse(hash: string): Route {
  const [path, query = ''] = hash.replace(/^#/, '').split('?')
  const q = new URLSearchParams(query)
  const [, kind, raw] = path.split('/')
  const id = raw ? decodeURIComponent(raw) : ''
  if (kind === 'match' && id) {
    const tab = TABS.find((t) => t === q.get('tab')) ?? 'legs'
    const leg = q.get('leg')
    return leg ? { page: 'match', id, tab, leg } : { page: 'match', id, tab }
  }
  if (kind === 'league' && id) {
    const date = q.get('date')
    return date && /^\d{4}-\d{2}-\d{2}$/.test(date) ? { page: 'league', id, date } : { page: 'league', id }
  }
  if (kind === 'skipped' && !raw) return { page: 'skipped' }
  return { page: 'home' }
}

export function build(r: Route): string {
  const qs = (o: Record<string, string | undefined>) => {
    const q = new URLSearchParams(Object.entries(o).filter((e): e is [string, string] => !!e[1])).toString()
    return q ? `?${q}` : ''
  }
  switch (r.page) {
    case 'home': return '#/'
    case 'skipped': return '#/skipped'
    case 'league': return `#/league/${encodeURIComponent(r.id)}${qs({ date: r.date })}`
    case 'match': return `#/match/${encodeURIComponent(r.id)}${qs({ tab: r.tab === 'legs' ? undefined : r.tab, leg: r.leg })}`
  }
}

/** The leg detail's link: it opens over the leg's match page. */
export const legHref = (l: { game: string; key: string }) => build({ page: 'match', id: l.game, tab: 'legs', leg: l.key })

/** Each history entry the app creates is numbered in history.state; entry 0 is where the visitor arrived. */
export const inAppBack = (state: unknown) => ((state as { i?: number } | null)?.i ?? 0) > 0

let last = 0
function subscribe(cb: () => void) {
  const on = () => {
    if ((history.state as { i?: number } | null)?.i === undefined) history.replaceState({ i: ++last }, '')
    else last = (history.state as { i: number }).i
    cb()
  }
  window.addEventListener('hashchange', on)
  return () => window.removeEventListener('hashchange', on)
}

export function useRoute(): Route {
  const hash = useSyncExternalStore(subscribe, () => location.hash, () => '')
  return parse(hash)
}

/** Close the leg detail: back when the previous entry is in the app, else to the match page. */
export function closeLeg(matchId: string, tab: Tab) {
  if (inAppBack(history.state)) history.back()
  else location.hash = build({ page: 'match', id: matchId, tab })
}
