import assert from 'node:assert/strict'

import { test } from 'vitest'

import { getRendererIndexCandidates } from './renderer-index-paths'

test('packaged apps probe the resolved unpacked renderer before ASAR fallback', () => {
  assert.deepEqual(
    getRendererIndexCandidates(
      '/opt/Hermes/resources/app.asar',
      '/opt/Hermes/resources/app.asar.unpacked/dist'
    ),
    [
      '/opt/Hermes/resources/app.asar.unpacked/dist/index.html',
      '/opt/Hermes/resources/app.asar/dist/index.html'
    ]
  )
})

test('development roots de-duplicate their renderer path', () => {
  assert.deepEqual(
    getRendererIndexCandidates('/repo/apps/desktop', '/repo/apps/desktop/dist'),
    ['/repo/apps/desktop/dist/index.html']
  )
})
