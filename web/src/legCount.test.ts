import { describe, expect, it } from 'vitest'
import { legCount } from './board'

describe('game row leg count', () => {
  it('counts the legs the view shows', () => {
    expect(legCount(3, 9, 'safe').text).toBe('3 legs')
    expect(legCount(1, 1, 'risky').text).toBe('1 leg')
  })
  it('never says "no legs" when the match page lists some', () => {
    expect(legCount(0, 12, 'safe').text).toBe('12 risky')
    expect(legCount(0, 4, 'risky').text).toBe('4 filtered out')
  })
  it('says "no legs" only when the match page has none', () => {
    expect(legCount(0, 0, 'safe').text).toBe('no legs')
  })
})
