import assert from 'node:assert/strict'

import { test } from 'vitest'

import { getAppIconPaths } from './app-icon-paths'

test('packaged apps probe the real unpacked icon before ASAR paths', () => {
  assert.deepEqual(
    getAppIconPaths('/opt/Hermes/resources/app.asar'),
    [
      '/opt/Hermes/resources/app.asar.unpacked/dist/apple-touch-icon.png',
      '/opt/Hermes/resources/app.asar/public/apple-touch-icon.png',
      '/opt/Hermes/resources/app.asar/dist/apple-touch-icon.png'
    ]
  )
})

test('development roots keep the built icon before the public fallback', () => {
  assert.deepEqual(
    getAppIconPaths('/repo/apps/desktop'),
    [
      '/repo/apps/desktop/dist/apple-touch-icon.png',
      '/repo/apps/desktop/public/apple-touch-icon.png'
    ]
  )
})
