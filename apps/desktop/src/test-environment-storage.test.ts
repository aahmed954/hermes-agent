import { describe, expect, it } from 'vitest'

describe('desktop test browser storage', () => {
  it('binds usable jsdom storage instead of Node experimental web storage', () => {
    localStorage.clear()
    sessionStorage.clear()

    localStorage.setItem('local-key', 'local-value')
    sessionStorage.setItem('session-key', 'session-value')

    expect(localStorage).toBe(window.localStorage)
    expect(sessionStorage).toBe(window.sessionStorage)
    expect(localStorage.getItem('local-key')).toBe('local-value')
    expect(sessionStorage.getItem('session-key')).toBe('session-value')
  })
})
