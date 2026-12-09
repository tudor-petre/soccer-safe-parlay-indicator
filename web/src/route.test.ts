import { expect, test } from 'vitest'
import { type Route, build, inAppBack, legHref, parse } from './route'

test('parse/build round trip every route', () => {
  const routes: Route[] = [
    { page: 'home' },
    { page: 'skipped' },
    { page: 'league', id: '47' },
    { page: 'league', id: '47', date: '2026-12-12' },
    { page: 'match', id: '5001', tab: 'legs' },
    { page: 'match', id: '5001', tab: 'h2h' },
    { page: 'match', id: '5001', tab: 'legs', leg: '5001|full|winner|home||yes' },
  ]
  for (const r of routes) expect(parse(build(r))).toEqual(r)
})

test('leg keys with | survive the URL; the default tab is left out', () => {
  const h = legHref({ game: '5001', key: '5001|full|total|2.5|no' })
  expect(h).toBe('#/match/5001?leg=5001%7Cfull%7Ctotal%7C2.5%7Cno')
  expect(parse(h)).toEqual({ page: 'match', id: '5001', tab: 'legs', leg: '5001|full|total|2.5|no' })
})

test('unknown or malformed hashes go home; bad tab and date fall back', () => {
  for (const h of ['', '#', '#/', '#/nope', '#/match/', '#/league', '#/skipped/x']) expect(parse(h)).toEqual({ page: 'home' })
  expect(parse('#/match/5001?tab=bogus')).toEqual({ page: 'match', id: '5001', tab: 'legs' })
  expect(parse('#/league/47?date=tomorrow')).toEqual({ page: 'league', id: '47' })
})

test('closing the leg detail goes back only when the previous entry is in the app', () => {
  expect(inAppBack(null)).toBe(false)        // arrived on a deep link: no in-app entry behind it
  expect(inAppBack({ i: 0 })).toBe(false)
  expect(inAppBack({ i: 3 })).toBe(true)     // opened from inside the app
  expect(inAppBack({ other: 1 })).toBe(false)
})
