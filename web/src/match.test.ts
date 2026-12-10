// Synthetic match files only (SPEC 3).
import { createElement } from 'react'
import { renderToString } from 'react-dom/server'
import { expect, test } from 'vitest'
import type { Game } from './board'
import { FormTab, H2HTab, StatsTab } from './MatchPage'
import { type MatchFile, type Row, h2hRows, missingText, resultLine, splitWindow, windowRows } from './match'
import { HiddenNote, LeaguePage, SkipGroup, SkippedView } from './pages'
import { FALLBACK_THRESHOLDS as T } from './board'

const row = (o: Partial<Row>): Row => ({ date: '2026-12-01', opponent: 'Eastbay', ha: 'H', competition: 'League', score: '1-0', ht: '0-0', ...o })
const GAME: Game = {
  id: '5001', league_id: '47', league: 'Test League', kickoff: '2026-12-12T15:00:00+00:00', date: '2026-12-12',
  home: { id: '10', name: 'Northfield', abbr: 'NOR' }, away: { id: '20', name: 'Southport', abbr: 'SOU' }, venues: ['kalshi'],
}
function file(o: Partial<MatchFile> = {}): MatchFile {
  return {
    game: GAME, rules: [], legs: [], form: {},
    matches: [
      [row({ opponent: 'Southport', score: '2-1' }), row({ opponent: 'Eastbay', ha: 'A', competition: 'Cup', score: '0-0' }), row({ opponent: 'Westcliff' })],
      [row({ opponent: 'Northfield', ha: 'A', score: '1-2' }), row({ opponent: 'Northfield', ha: 'H', score: '3-1', date: '2025-04-01' })],
    ],
    ...o,
  }
}

test('windowRows resolves refs with hit and value; without values it leaves value null', () => {
  const f = file()
  const w = { refs: [[0, 0], [1, 1]] as [number, number][], hits: [true, false], values: ['2', '1'] }
  expect(windowRows(f, w).map((r) => [r.opponent, r.hit, r.value, r.team])).toEqual([['Southport', true, '2', 0], ['Northfield', false, '1', 1]])
  expect(windowRows(f, { refs: w.refs, hits: w.hits }).map((r) => r.value)).toEqual([null, null])
  expect(windowRows(f, { refs: [[0, 9]], hits: [true] })).toEqual([])   // a dangling ref is dropped, never invented
})

test('splitWindow counts hits by competition (most matches first) and home/away', () => {
  const f = file()
  const rows = windowRows(f, { refs: [[0, 0], [0, 1], [0, 2]], hits: [true, false, true] })
  expect(splitWindow(rows)).toEqual({
    byCompetition: [{ name: 'League', h: 2, n: 2 }, { name: 'Cup', h: 0, n: 1 }],
    home: { name: 'Home', h: 2, n: 2 }, away: { name: 'Away', h: 0, n: 1 },
  })
  expect(splitWindow([]).byCompetition).toEqual([])
})

test('h2hRows: null before the field is deployed, [] with no meetings, rows otherwise', () => {
  expect(h2hRows(file())).toBeNull()
  expect(h2hRows(file({ h2h: [] }))).toEqual([])
  expect(h2hRows(file({ h2h: [[0, 0], [1, 1]] }))!.map((r) => r.date)).toEqual(['2026-12-01', '2025-04-01'])
})

test('resultLine puts the home side first and flips an away score back', () => {
  expect(resultLine(row({ ha: 'H', opponent: 'Southport', score: '2-1' }), 'Northfield')).toEqual({ home: 'Northfield', away: 'Southport', score: '2-1' })
  expect(resultLine(row({ ha: 'A', opponent: 'Northfield', score: '1-2' }), 'Southport')).toEqual({ home: 'Northfield', away: 'Southport', score: '2-1' })
})

test('missingText', () => {
  expect(missingText({ corners: 3, score: 1 })).toEqual(['3 matches missing corners', '1 match missing score'])
})

const html = (el: Parameters<typeof renderToString>[0]) => renderToString(el)

test('empty states: H2H (none, not deployed), league with no games, nothing skipped, no form', () => {
  expect(html(createElement(H2HTab, { file: file({ h2h: [] }), game: GAME }))).toContain('No meetings within the last 20 matches')
  expect(html(createElement(H2HTab, { file: file(), game: GAME }))).toContain('meetings within the last 20 matches aren&#x27;t published')
  expect(html(createElement(H2HTab, { file: file({ h2h: [[0, 0]] }), game: GAME }))).toContain('2-1')
  expect(html(createElement(LeaguePage, { name: 'Test League', date: '2026-12-12', dateText: 'Today', games: [], legs: [], pageLegs: [], view: 'safe', t: T })))
    .toContain('No Test League games on this date')
  expect(html(createElement(SkippedView, { data: { generated_at: '', counts: {}, items: [] } }))).toContain('No markets were skipped')
  expect(html(createElement(FormTab, { file: file(), game: GAME }))).toContain('No past matches published')
  expect(html(createElement(StatsTab, { file: file(), game: GAME }))).toContain('No past matches published')
})

test('Skipped groups by reason with counts, items render only when opened', () => {
  const item = { reason: 'no ask', venue: 'kalshi', league: 'EPL', game: 'A v B', kickoff: '2026-12-12T15:00:00Z', market_id: 'x', label: 'A to win', count: 1 }
  const out = html(createElement(SkippedView, { data: { generated_at: '', counts: { 'no ask': 2, 'not a game': 5 }, items: [item, item] } }))
  expect(out.indexOf('not a game')).toBeLessThan(out.indexOf('no ask'))   // biggest group first
  expect(out).toContain('7 markets')
  expect(out).not.toContain('A to win')
})

test('an opened Skipped group renders its first 200 items, the rest on request', () => {
  const items = Array.from({ length: 250 }, (_, i) => ({ reason: 'no ask', venue: 'kalshi', league: 'EPL', game: 'A v B',
    kickoff: '2026-12-12T15:00:00Z', market_id: null, label: `item ${i}`, count: 1 }))
  const out = html(createElement(SkipGroup, { reason: 'no ask', count: 250, items, initiallyOpen: true }))
  expect(out).toContain('item 199')
  expect(out).not.toContain('item 200')
  expect(out).toContain('Show all 250 items')
})

test('hidden note splits thin legs: too few games vs no usable price', () => {
  const l = (cls: string, best: number | null) => ({ class: cls, best }) as unknown as Parameters<typeof HiddenNote>[0]['legs'][number]
  const out = html(createElement(HiddenNote, { legs: [l('thin', 0), l('thin', null), l('thin', null), l('over_price', 0)] }))
    .replace(/<!-- -->/g, '')
  expect(out).toContain('1 leg above max price, 1 with too few games and 2 with no usable price hidden.')
})
