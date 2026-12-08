import { expect, test } from 'vitest'
import App from './App'

test('App module loads', () => {
  expect(typeof App).toBe('function')
})
