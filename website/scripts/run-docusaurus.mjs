#!/usr/bin/env node

import { spawnSync } from "node:child_process";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const packagePath = require.resolve("@docusaurus/core/package.json");
const { bin } = require(packagePath);
const cli = resolve(dirname(packagePath), bin.docusaurus);

const result = spawnSync(
  process.execPath,
  ["--no-experimental-webstorage", cli, ...process.argv.slice(2)],
  {
    cwd: process.cwd(),
    env: process.env,
    stdio: "inherit",
  },
);

if (result.error) {
  console.error(`[docusaurus] failed to launch: ${result.error.message}`);
  process.exit(1);
}

process.exit(result.status ?? 1);
