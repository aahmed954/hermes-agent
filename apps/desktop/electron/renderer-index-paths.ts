import path from 'node:path'

export function getRendererIndexCandidates(appRoot: string, webDist: string) {
  return [
    path.join(webDist, 'index.html'),
    path.join(appRoot, 'dist', 'index.html')
  ].filter((candidate, index, candidates) => candidates.indexOf(candidate) === index)
}
