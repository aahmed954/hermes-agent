// Resolve electronDist at runtime (#38673, #47917): electron-builder 26.8.x can
// re-unpack a broken Electron.app; reusing the installed dist dodges that.
// npm workspace hoisting is non-deterministic — require.resolve finds electron
// wherever it landed. Dist present → -c.electronDist=<abs>/dist; absent → let
// electron-builder fetch via @electron/get (electronVersion + ELECTRON_MIRROR).

import fs from "node:fs"
import path from "node:path"
import { spawnSync } from "node:child_process"
import { createRequire } from "node:module"

import {
  computeElectronBuilderArgs,
  requestedTargetPlatforms,
  shouldUseLocalElectronDist,
} from "./run-electron-builder-lib.mjs"
import { isMain } from "./utils.mjs"

const require = createRequire(import.meta.url)

function electronDistDir() {
  try {
    return path.join(path.dirname(require.resolve("electron/package.json")), "dist")
  } catch {
    return null
  }
}

function distBinary(dist) {
  if (process.platform === "darwin") {
    return path.join(dist, "Electron.app", "Contents", "MacOS", "Electron")
  }
  if (process.platform === "win32") {
    return path.join(dist, "electron.exe")
  }
  return path.join(dist, "electron")
}

function electronBuilderCli() {
  const pkgJson = require.resolve("electron-builder/package.json")
  const bin = require(pkgJson).bin
  const rel = typeof bin === "string" ? bin : bin["electron-builder"]
  return path.join(path.dirname(pkgJson), rel)
}

function main(argv = process.argv.slice(2)) {
  const dist = electronDistDir()
  const hasBinary = dist ? fs.existsSync(distBinary(dist)) : false
  const useLocalDist = shouldUseLocalElectronDist({
    argv,
    hostPlatform: process.platform,
  })
  const args = computeElectronBuilderArgs({
    argv,
    dist,
    hasBinary,
    hostPlatform: process.platform,
  })

  if (!dist || !hasBinary) {
    console.warn(
      "[run-electron-builder] no local electron dist; electron-builder will fetch " +
        "via @electron/get (electronVersion + ELECTRON_MIRROR)."
    )
  } else if (!useLocalDist) {
    const targets = [...requestedTargetPlatforms(argv)].join(", ")
    console.warn(
      `[run-electron-builder] cross-target build requested (${targets}); skipping host ` +
        "electronDist so electron-builder can fetch the target platform via @electron/get."
    )
  }

  const result = spawnSync(process.execPath, [electronBuilderCli(), ...args], {
    stdio: "inherit",
  })
  if (result.error) {
    console.error(`[run-electron-builder] spawn failed: ${result.error.message}`)
    return 1
  }
  return result.status == null ? 1 : result.status
}

if (isMain(import.meta.url)) {
  process.exit(main())
}
