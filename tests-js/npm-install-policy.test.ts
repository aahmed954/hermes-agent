import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

import { describe, test } from 'vitest'

const REPO_ROOT = path.resolve(__dirname, '..')
const NPM_VERSION = '11.19.0'

const PACKAGE_TREES = [
  '.',
  'website',
  'plugins/platforms/photon/sidecar',
  'scripts/whatsapp-bridge'
]

function readJson<T>(file: string): T {
  return JSON.parse(fs.readFileSync(file, 'utf8')) as T
}

function packageName(policyKey: string): string {
  if (policyKey.startsWith('@')) {
    return policyKey.slice(0, policyKey.indexOf('@', 1))
  }

  return policyKey.split('@', 1)[0]
}

function isVersionPinned(policyKey: string): boolean {
  return packageName(policyKey).length < policyKey.length
}

describe('npm install-script policy', () => {
  test('pins a published npm release with strict allowScripts support', () => {
    const rootPackage = readJson<{ packageManager?: string }>(
      path.join(REPO_ROOT, 'package.json')
    )

    assert.equal(rootPackage.packageManager, `npm@${NPM_VERSION}`)
  })

  test.each(PACKAGE_TREES)('%s enforces reviewed dependency scripts', (relativeDir) => {
    const projectDir = path.resolve(REPO_ROOT, relativeDir)
    const npmrc = fs.readFileSync(path.join(projectDir, '.npmrc'), 'utf8')

    const pkg = readJson<{ allowScripts?: Record<string, boolean> }>(
      path.join(projectDir, 'package.json')
    )

    assert.match(npmrc, /^strict-allow-scripts=true$/m)

    for (const [policyKey, allowed] of Object.entries(pkg.allowScripts ?? {})) {
      if (allowed) {
        assert.ok(
          isVersionPinned(policyKey),
          `approved install script must pin a reviewed version: ${policyKey}`
        )
      } else {
        assert.ok(
          !isVersionPinned(policyKey),
          `denied install script must remain name-wide: ${policyKey}`
        )
      }
    }
  })
})
