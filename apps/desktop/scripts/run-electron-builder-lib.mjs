const LONG_PLATFORM_FLAGS = new Map([
  ['--linux', 'linux'],
  ['--mac', 'darwin'],
  ['--macos', 'darwin'],
  ['--win', 'win32'],
  ['--windows', 'win32']
])

const SHORT_PLATFORM_FLAGS = new Map([
  ['l', 'linux'],
  ['m', 'darwin'],
  ['o', 'darwin'],
  ['w', 'win32']
])

export function requestedTargetPlatforms(argv = []) {
  const targets = new Set()
  for (const arg of argv) {
    if (typeof arg !== 'string') continue

    const longFlag = arg.split('=', 1)[0]
    const longPlatform = LONG_PLATFORM_FLAGS.get(longFlag)
    if (longPlatform) {
      targets.add(longPlatform)
      continue
    }

    if (/^-[lmow]+$/.test(arg)) {
      for (const flag of arg.slice(1)) {
        targets.add(SHORT_PLATFORM_FLAGS.get(flag))
      }
    }
  }
  return targets
}

export function shouldUseLocalElectronDist({
  argv = [],
  hostPlatform = process.platform
} = {}) {
  const targets = requestedTargetPlatforms(argv)
  if (targets.size === 0) return true
  return [...targets].every(target => target === hostPlatform)
}

export function computeElectronBuilderArgs({
  argv = [],
  dist = null,
  hasBinary = false,
  hostPlatform = process.platform
} = {}) {
  const args = []
  if (dist && hasBinary && shouldUseLocalElectronDist({ argv, hostPlatform })) {
    args.push(`-c.electronDist=${dist}`)
  }
  args.push(...argv)
  return args
}
