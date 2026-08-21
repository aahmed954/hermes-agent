import { configure } from '@testing-library/react'
import { beforeAll } from 'vitest'

// React 19 + Testing Library 16: opt into the act environment so render(),
// fireEvent(), and findBy* queries automatically flush state updates without
// spurious "not wrapped in act(...)" warnings.
;(globalThis as any).IS_REACT_ACT_ENVIRONMENT = true

// Bind the jsdom storage objects explicitly. Node 22 may define its own
// configurable global localStorage accessor before jsdom initializes; property
// existence is therefore not a valid capability check.
Object.defineProperty(globalThis, 'localStorage', {
  configurable: true,
  value: window.localStorage,
})
Object.defineProperty(globalThis, 'sessionStorage', {
  configurable: true,
  value: window.sessionStorage,
})

// jsdom has no built-in canvas implementation: its default getContext emits a
// noisy "not implemented" diagnostic and then returns null. Model that same
// capability silently; tests that exercise drawing replace this method with a
// purpose-built context mock.
Object.defineProperty(window.HTMLCanvasElement.prototype, 'getContext', {
  configurable: true,
  value: () => null,
  writable: true,
})

// Markdown intentionally code-splits these heavy modules in production. Test
// files run concurrently in shared workers, so an import completing while an
// unrelated rendered tree is mounted produces nondeterministic Suspense/act
// warnings. Prewarm only inside Vitest; production remains lazy.
beforeAll(async () => {
  await Promise.all([import('@streamdown/code'), import('./src/components/chat/shiki-block')])
})

// findBy*/waitFor default to a 1000ms deadline — too tight for async-heavy
// panels (radix menus, refetch chains) when the full suite runs under xdist
// CPU contention in CI. Success still resolves the instant the node appears;
// the wider deadline only absorbs a starved runner, killing timing flakes.
configure({ asyncUtilTimeout: 5000 })
