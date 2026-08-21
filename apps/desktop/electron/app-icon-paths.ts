import path from 'node:path'

function unpackedPathFor(appRoot: string) {
  return appRoot.replace(/app\.asar(?=$|[\\/])/, 'app.asar.unpacked')
}

export function getAppIconPaths(appRoot: string) {
  return [
    path.join(unpackedPathFor(appRoot), 'dist', 'apple-touch-icon.png'),
    path.join(appRoot, 'public', 'apple-touch-icon.png'),
    path.join(appRoot, 'dist', 'apple-touch-icon.png')
  ].filter((candidate, index, candidates) => candidates.indexOf(candidate) === index)
}
