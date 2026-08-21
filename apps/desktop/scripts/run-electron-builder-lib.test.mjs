import assert from 'node:assert/strict'
import { describe, test } from 'vitest'

import {
  computeElectronBuilderArgs,
  requestedTargetPlatforms,
  shouldUseLocalElectronDist
} from './run-electron-builder-lib.mjs'

describe('requestedTargetPlatforms', () => {
  test.each([
    ['--linux', 'linux'],
    ['-l', 'linux'],
    ['--mac', 'darwin'],
    ['--macos', 'darwin'],
    ['-m', 'darwin'],
    ['-o', 'darwin'],
    ['--win', 'win32'],
    ['--windows', 'win32'],
    ['-w', 'win32']
  ])('normalizes %s to %s', (flag, platform) => {
    assert.deepEqual([...requestedTargetPlatforms([flag])], [platform])
  })

  test('normalizes long flags with inline target values', () => {
    assert.deepEqual([...requestedTargetPlatforms(['--windows=nsis'])], ['win32'])
  })

  test('normalizes clustered short platform flags', () => {
    assert.deepEqual(
      [...requestedTargetPlatforms(['-mwl'])].sort(),
      ['darwin', 'linux', 'win32']
    )
  })

  test('does not infer platforms from unrelated option text', () => {
    assert.deepEqual(
      [...requestedTargetPlatforms(['-p', 'never', '-c.extraMetadata.welcome=linux', '--x64'])],
      []
    )
  })
})

describe('shouldUseLocalElectronDist', () => {
  test('reuses local dist when no platform is explicit', () => {
    assert.equal(shouldUseLocalElectronDist({ argv: ['--dir'], hostPlatform: 'linux' }), true)
  })

  test('reuses local dist for the host target through aliases', () => {
    assert.equal(shouldUseLocalElectronDist({ argv: ['-l'], hostPlatform: 'linux' }), true)
    assert.equal(shouldUseLocalElectronDist({ argv: ['--macos'], hostPlatform: 'darwin' }), true)
    assert.equal(shouldUseLocalElectronDist({ argv: ['--windows'], hostPlatform: 'win32' }), true)
  })

  test('rejects local dist when any requested target differs from the host', () => {
    assert.equal(shouldUseLocalElectronDist({ argv: ['-w'], hostPlatform: 'linux' }), false)
    assert.equal(shouldUseLocalElectronDist({ argv: ['-mwl'], hostPlatform: 'linux' }), false)
  })
})

describe('computeElectronBuilderArgs', () => {
  test('prepends local electronDist only for a valid host-target build', () => {
    assert.deepEqual(
      computeElectronBuilderArgs({
        argv: ['--linux', 'AppImage'],
        dist: '/tmp/electron-dist',
        hasBinary: true,
        hostPlatform: 'linux'
      }),
      ['-c.electronDist=/tmp/electron-dist', '--linux', 'AppImage']
    )
  })

  test('preserves arguments and omits local dist for cross-target builds', () => {
    assert.deepEqual(
      computeElectronBuilderArgs({
        argv: ['--windows', 'nsis', '--dir'],
        dist: '/tmp/electron-dist',
        hasBinary: true,
        hostPlatform: 'linux'
      }),
      ['--windows', 'nsis', '--dir']
    )
  })

  test('preserves arguments when the local binary is absent', () => {
    assert.deepEqual(
      computeElectronBuilderArgs({
        argv: ['--win', 'nsis'],
        dist: '/tmp/electron-dist',
        hasBinary: false,
        hostPlatform: 'linux'
      }),
      ['--win', 'nsis']
    )
  })
})
