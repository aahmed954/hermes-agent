/**
 * Invariant: every root ``overrides`` entry actually took effect in the lockfile.
 *
 * npm overrides fail *silently*. While adding the ``postcss`` override that
 * cleared GHSA-r28c-9q8g-f849 from the ``web`` and ``ui-tui`` workspaces,
 * ``npm install --package-lock-only`` left the lockfile completely untouched —
 * postcss stayed on the vulnerable 8.5.15 and nothing warned. It took an
 * explicit ``npm update postcss --package-lock-only`` to re-resolve. npm also
 * does not record an ``overrides`` block in this lockfile at all, so there is
 * no self-check inside the lockfile to rely on.
 *
 * The failure mode this guards is therefore: someone adds or bumps an override
 * expecting it to pin a security fix, npm no-ops, and the tree keeps shipping
 * the vulnerable version while ``package.json`` claims otherwise.
 *
 * This asserts the RELATIONSHIP between package.json and package-lock.json —
 * it does not hardcode which packages are overridden or at what versions, so
 * routine dependency bumps don't break it.
 */

import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

import { describe, test } from 'vitest'

const REPO_ROOT = path.resolve(__dirname, '..')
const ROOT_PKG = path.join(REPO_ROOT, 'package.json')
const ROOT_LOCK = path.join(REPO_ROOT, 'package-lock.json')

interface Lockfile {
  packages: Record<string, { version?: string }>
}

function readJson<T>(file: string): T {
  return JSON.parse(fs.readFileSync(file, 'utf8')) as T
}

/** Simple-override entries only: {"pkg": "range"}. Nested objects scope to a parent. */
function simpleOverrides(): Array<[string, string]> {
  const pkg = readJson<{ overrides?: Record<string, unknown> }>(ROOT_PKG)

  return Object.entries(pkg.overrides ?? {}).filter(
    (entry): entry is [string, string] => typeof entry[1] === 'string'
  )
}

/** Every version of `name` present anywhere in the resolved tree. */
function resolvedVersions(lock: Lockfile, name: string): string[] {
  const versions = new Set<string>()

  for (const [lockPath, meta] of Object.entries(lock.packages ?? {})) {
    if (!lockPath) {
      continue
    }

    const resolvedName = lockPath.slice(lockPath.lastIndexOf('node_modules/') + 'node_modules/'.length)

    if (resolvedName === name && meta.version) {
      versions.add(meta.version)
    }
  }

  return [...versions]
}

/** Minimal check for the range styles used in root overrides ("^x.y.z" / exact). */
function satisfies(version: string, range: string): boolean {
  if (range.startsWith('^')) {
    const [wantMajor, wantMinor = '0', wantPatch = '0'] = range.slice(1).split('.')
    const [gotMajor, gotMinor = '0', gotPatch = '0'] = version.split('.')

    if (gotMajor !== wantMajor) {
      return false
    }

    if (Number(gotMinor) !== Number(wantMinor)) {
      return Number(gotMinor) > Number(wantMinor)
    }

    return Number(gotPatch) >= Number(wantPatch)
  }

  return version === range
}

describe('root package.json overrides', () => {
  test('every override resolves to at least one package in the lockfile', () => {
    const lock = readJson<Lockfile>(ROOT_LOCK)

    for (const [name] of simpleOverrides()) {
      assert.ok(
        resolvedVersions(lock, name).length > 0,
        `override "${name}" matches nothing in the lockfile — it is stale and silently doing nothing`
      )
    }
  })

  test('no version escapes its override range', () => {
    const lock = readJson<Lockfile>(ROOT_LOCK)

    for (const [name, range] of simpleOverrides()) {
      for (const version of resolvedVersions(lock, name)) {
        assert.ok(
          satisfies(version, range),
          `${name}@${version} in package-lock.json does not satisfy the override "${range}". ` +
            `npm overrides fail silently — re-resolve with: npm update ${name} --package-lock-only`
        )
      }
    }
  })
})
