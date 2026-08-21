import assert from 'node:assert/strict'
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'

import {
  NtExecutable,
  NtExecutableResource,
  Resource
} from 'resedit'
import { test } from 'vitest'

import { stampExeIdentity } from './set-exe-identity.mjs'
import packageJson from '../package.json' with { type: 'json' }

const DESKTOP_ROOT = path.resolve(import.meta.dirname, '..')

function createElectronLikeExecutable() {
  const executable = NtExecutable.createEmpty(false, false)
  const resources = NtExecutableResource.from(executable)
  const versionInfo = Resource.VersionInfo.createEmpty()
  versionInfo.setStringValues(
    { lang: 0x0409, codepage: 1200 },
    {
      ProductName: 'Electron',
      FileDescription: 'Electron',
      CompanyName: 'Electron',
      LegalCopyright: 'Copyright Electron'
    }
  )
  versionInfo.outputToResourceEntries(resources.entries)
  resources.outputResource(executable)
  return Buffer.from(executable.generate())
}

test('stamps Hermes identity and icon into a real PE executable', async () => {
  const workdir = await mkdtemp(path.join(os.tmpdir(), 'hermes-pe-stamp-'))
  const executablePath = path.join(workdir, 'Hermes.exe')
  try {
    await writeFile(executablePath, createElectronLikeExecutable())

    await stampExeIdentity(executablePath, DESKTOP_ROOT)

    const executable = NtExecutable.from(await readFile(executablePath))
    const resources = NtExecutableResource.from(executable)
    const versionInfo = Resource.VersionInfo.fromEntries(resources.entries)
    assert.equal(versionInfo.length, 1)
    const languages = versionInfo[0].getAllLanguagesForStringValues()
    assert.ok(languages.length > 0)
    const strings = versionInfo[0].getStringValues(languages[0])
    const windowsVersion = `${packageJson.version}.0`
    assert.deepEqual(
      {
        ProductName: strings.ProductName,
        FileDescription: strings.FileDescription,
        CompanyName: strings.CompanyName,
        LegalCopyright: strings.LegalCopyright,
        InternalName: strings.InternalName,
        OriginalFilename: strings.OriginalFilename,
        FileVersion: strings.FileVersion,
        ProductVersion: strings.ProductVersion
      },
      {
        ProductName: 'Hermes',
        FileDescription: 'Hermes',
        CompanyName: 'Nous Research',
        LegalCopyright: 'Copyright (c) 2026 Nous Research',
        InternalName: 'Hermes',
        OriginalFilename: 'Hermes.exe',
        FileVersion: windowsVersion,
        ProductVersion: windowsVersion
      }
    )

    const [major, minor, micro, revision] = windowsVersion
      .split('.')
      .map(Number)
    assert.equal(
      versionInfo[0].fixedInfo.fileVersionMS >>> 0,
      ((major << 16) | minor) >>> 0
    )
    assert.equal(
      versionInfo[0].fixedInfo.fileVersionLS >>> 0,
      ((micro << 16) | revision) >>> 0
    )
    assert.equal(
      versionInfo[0].fixedInfo.productVersionMS >>> 0,
      ((major << 16) | minor) >>> 0
    )
    assert.equal(
      versionInfo[0].fixedInfo.productVersionLS >>> 0,
      ((micro << 16) | revision) >>> 0
    )

    const iconGroups = Resource.IconGroupEntry.fromEntries(resources.entries)
    assert.ok(iconGroups.length > 0)
    assert.ok(iconGroups[0].getIconItemsFromEntries(resources.entries).length > 0)
  } finally {
    await rm(workdir, { recursive: true, force: true })
  }
})
