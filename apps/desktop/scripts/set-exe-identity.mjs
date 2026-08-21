#!/usr/bin/env node
// set-exe-identity.mjs — stamp the Hermes icon + version metadata onto the
// built Hermes.exe using resedit, completely decoupled from electron-builder's
// signing path.
//
// WHY THIS EXISTS
// ---------------
// apps/desktop/package.json sets build.win.signAndEditExecutable=false. That
// flag is load-bearing: turning electron-builder's own exe-editing ON also
// re-enables its signtool step, which fetches winCodeSign-2.6.0.7z, whose
// macOS symlinks crash 7-Zip on non-admin Windows (no Developer Mode = no
// SeCreateSymbolicLinkPrivilege). That is an unfixable dead end — we do NOT
// try to extract winCodeSign.
//
// The cost of disabling signAndEditExecutable is that electron-builder also
// skips resource editing, so the unpacked Hermes.exe keeps the stock Electron icon and
// "Electron" taskbar name. This script restores the icon + identity by calling
// resedit directly. resedit is a pure-JavaScript PE resource editor: no
// signing, no certificates, no winCodeSign archive, no Wine, and no symlinks.
//
// HOW IT RUNS
// -----------
// Primarily as an electron-builder `afterPack` hook (scripts/after-pack.mjs),
// so EVERY packed build — first install, `hermes desktop`, the installer's
// --update rebuild, or a dev's manual `npm run pack` — gets a branded exe from
// one place. Previously this stamp lived only in install.ps1, so the update
// path (which rebuilds via `hermes desktop --build-only`, never install.ps1)
// shipped a stock "Electron" exe. Keeping it in afterPack closes that gap.
//
// Also runnable standalone for ad-hoc re-stamping:
//   node scripts/set-exe-identity.mjs <path-to-Hermes.exe>
//
// Exits 0 on success, non-zero on failure when run as a CLI. As a hook,
// stampExeIdentity() resolves on success and rejects on failure. after-pack.mjs
// deliberately propagates that rejection: a package must never succeed while
// silently retaining the stock Electron identity.

import { resolve, join } from 'node:path'
import { existsSync } from 'node:fs'
import { readFile, rename, rm, stat, writeFile } from 'node:fs/promises'

import { Data, NtExecutable, NtExecutableResource, Resource } from 'resedit'

import { isMain } from './utils.mjs'

// Stamp the Hermes icon + identity onto `exe`. Resolves on success, throws on
// failure. `desktopRoot` defaults to this script's package root so the icon and
// the resedit dependency resolve regardless of cwd.
async function stampExeIdentity(exe, desktopRoot = resolve(import.meta.dirname, '..')) {
  if (!exe || !existsSync(exe)) {
    throw new Error(`target exe not found: ${exe}`)
  }

  // Icon lives at apps/desktop/assets/icon.ico
  const icon = join(desktopRoot, 'assets', 'icon.ico')
  if (!existsSync(icon)) {
    throw new Error(`icon not found: ${icon}`)
  }

  console.log(`[set-exe-identity] stamping ${exe}`)
  console.log(`[set-exe-identity] icon: ${icon}`)

  const input = await readFile(exe)
  const executable = NtExecutable.from(input)
  const resources = NtExecutableResource.from(executable)
  const versionInfoList = Resource.VersionInfo.fromEntries(resources.entries)
  const versionInfo = versionInfoList[0] || Resource.VersionInfo.createEmpty()
  const languages = versionInfo.getAllLanguagesForStringValues()
  const language = languages[0] || { lang: 0x0409, codepage: 1200 }
  const packageMetadata = JSON.parse(
    await readFile(join(desktopRoot, 'package.json'), 'utf8')
  )
  const versionMatch = /^(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?(?:[-+].*)?$/.exec(
    packageMetadata.version
  )
  if (!versionMatch) {
    throw new Error(`invalid desktop package version: ${packageMetadata.version}`)
  }
  const windowsVersion = versionMatch.slice(1, 5).map(value => Number(value || 0))
  if (windowsVersion.some(value => value > 0xffff)) {
    throw new Error(`desktop package version exceeds Windows limits: ${packageMetadata.version}`)
  }

  versionInfo.setFileVersion(...windowsVersion, language.lang)
  versionInfo.setProductVersion(...windowsVersion, language.lang)

  versionInfo.setStringValues(
    language,
    {
      ProductName: 'Hermes',
      FileDescription: 'Hermes',
      CompanyName: 'Nous Research',
      LegalCopyright: 'Copyright (c) 2026 Nous Research',
      InternalName: 'Hermes',
      OriginalFilename: 'Hermes.exe'
    }
  )
  versionInfo.outputToResourceEntries(resources.entries)

  const iconFile = Data.IconFile.from(await readFile(icon))
  Resource.IconGroupEntry.replaceIconsForResource(
    resources.entries,
    1,
    language.lang,
    iconFile.icons.map(item => item.data)
  )
  resources.outputResource(executable)

  const output = Buffer.from(executable.generate())
  const temporaryExe = `${exe}.hermes-resource-edit-${process.pid}.tmp`
  const { mode } = await stat(exe)
  try {
    await writeFile(temporaryExe, output, { mode })
    await rename(temporaryExe, exe)
  } finally {
    await rm(temporaryExe, { force: true })
  }

  console.log('[set-exe-identity] done — Hermes icon + identity stamped')
}

export { stampExeIdentity }

// CLI entry point: `node scripts/set-exe-identity.mjs <exe>`.
if (isMain(import.meta.url)) {
  const exe = process.argv[2]
  if (!exe) {
    console.error('[set-exe-identity] usage: set-exe-identity.mjs <path-to-exe>')
    process.exit(2)
  }
  stampExeIdentity(exe).catch(err => {
    console.error(`[set-exe-identity] ${err.message}`)
    process.exit(1)
  })
}
