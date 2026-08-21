#!/usr/bin/env node

import { createRequire } from 'node:module'
import { dirname } from 'node:path'

const require = createRequire(import.meta.url)
const serveHandlerPath = require.resolve('serve-handler/package.json')
const handlerMinimatchPath = require.resolve('minimatch', {
  paths: [dirname(serveHandlerPath)]
})
const adapterRequire = createRequire(handlerMinimatchPath)
const minimatch = require(handlerMinimatchPath)
const secureMinimatch = adapterRequire('minimatch-secure')
const serializeJavaScript = require('serialize-javascript')
const serveHandler = require('serve-handler')
const sockjs = require('sockjs')
const { v4: uuidv4 } = require('uuid')
const packageLock = require('../package-lock.json')
const packageJson = require('../package.json')

function dependencyConsumers(dependency) {
  return Object.entries(packageLock.packages ?? {})
    .filter(([, metadata]) =>
      ['dependencies', 'optionalDependencies', 'peerDependencies'].some(field => dependency in (metadata[field] ?? {}))
    )
    .map(([path]) => path)
    .sort()
}

function sameValues(actual, expected) {
  return actual.length === expected.length && actual.every((value, index) => value === expected[index])
}

const serializeConsumers = dependencyConsumers('serialize-javascript')
const uuidConsumers = dependencyConsumers('uuid')
const overrides = packageJson.overrides ?? {}

const checks = [
  ['legacy callable export', typeof minimatch === 'function'],
  ['brace expansion', minimatch('page.js', '*.{js,ts}')],
  ['negative brace expansion', !minimatch('page.css', '*.{js,ts}')],
  ['patched implementation delegation', minimatch.Minimatch === secureMinimatch.Minimatch],
  ['Minimatch class export', typeof minimatch.Minimatch === 'function'],
  ['filter helper', ['page.js', 'page.ts'].filter(minimatch.filter('*.js')).join() === 'page.js'],
  ['defaults helper', minimatch.defaults({ nocase: true })('PAGE.JS', '*.js')],
  ['serve-handler export', typeof serveHandler === 'function'],
  ['serialize-javascript export', typeof serializeJavaScript === 'function'],
  ['serialize-javascript escaping', serializeJavaScript({ x: '</script>' }).includes('\\u003C')],
  [
    'serialize-javascript override consumer boundary',
    sameValues(serializeConsumers, ['node_modules/copy-webpack-plugin', 'node_modules/css-minimizer-webpack-plugin'])
  ],
  ['serialize-javascript override is not global', !('serialize-javascript' in overrides)],
  [
    'serialize-javascript overrides are scoped to current consumers',
    overrides['copy-webpack-plugin@11.0.0']?.['serialize-javascript'] === '7.0.7' &&
      overrides['css-minimizer-webpack-plugin@5.0.1']?.['serialize-javascript'] === '7.0.7'
  ],
  ['sockjs export', typeof sockjs.createServer === 'function'],
  ['uuid v4 export', /^[0-9a-f-]{36}$/.test(uuidv4())],
  ['uuid override consumer boundary', sameValues(uuidConsumers, ['node_modules/mermaid', 'node_modules/sockjs'])],
  ['uuid override is not global', !('uuid' in overrides)],
  [
    'uuid overrides are scoped to current consumers',
    overrides['mermaid@11.16.0']?.uuid === '11.1.1' && overrides['sockjs@0.3.24']?.uuid === '11.1.1'
  ],
  [
    'deploy runs required generation and dependency checks',
    packageJson.scripts?.deploy?.includes('npm run check:dependency-compat') &&
      packageJson.scripts.deploy.includes('npm run generate')
  ]
]

const failed = checks.filter(([, passed]) => !passed).map(([name]) => name)
if (failed.length > 0) {
  console.error(`Dependency compatibility check failed: ${failed.join(', ')}`)
  process.exit(1)
}

console.log(`Dependency compatibility check passed (${handlerMinimatchPath}).`)
