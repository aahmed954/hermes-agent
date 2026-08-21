import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'

import { test } from 'vitest'

import afterPack from './after-pack.mjs'

test('fails the Windows package when executable identity stamping fails', async () => {
  const appOutDir = await mkdtemp(path.join(os.tmpdir(), 'hermes-after-pack-'))
  try {
    await assert.rejects(
      afterPack({
        electronPlatformName: 'win32',
        appOutDir,
        packager: { appInfo: { productFilename: 'Hermes' } }
      }),
      /target exe not found/
    )
  } finally {
    await rm(appOutDir, { recursive: true, force: true })
  }
})

test('does not run the PE identity hook for non-Windows targets', async () => {
  await afterPack({ electronPlatformName: 'linux' })
})