import { createElement } from 'react'
import { renderToString } from 'react-dom/server'
import { expect, test } from 'vitest'
import App from './App'
import { DISCLAIMER, nyDate } from './site'

test('every render shows the disclaimer, before any data loads', () => {
  expect(renderToString(createElement(App))).toContain(DISCLAIMER)
})

test('nyDate uses the New York calendar date', () => {
  expect(nyDate(new Date('2026-12-13T03:00:00Z'))).toBe('2026-12-12') // 22:00 ET
  expect(nyDate(new Date('2026-12-13T05:00:00Z'))).toBe('2026-12-13') // 00:00 ET
})
