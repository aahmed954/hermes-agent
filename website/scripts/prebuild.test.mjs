import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import {
  runRequiredGenerator,
  validateNonEmptyJsonArray,
} from "./prebuild-lib.mjs";

const scriptDir = import.meta.dirname;
const prebuildSource = readFileSync(path.join(scriptDir, "prebuild.mjs"), "utf8");
const extractScript = path.join(scriptDir, "extract-skills.py");

test("runs Python generators through their locked PEP 723 environment", () => {
  const calls = [];
  runRequiredGenerator(extractScript, "extract-skills.py", {
    cwd: path.dirname(scriptDir),
    spawn(command, args, options) {
      calls.push({ command, args, options });
      return { status: 0 };
    },
  });

  assert.equal(calls.length, 1);
  assert.equal(calls[0].command, "uv");
  assert.deepEqual(calls[0].args, [
    "run",
    "--locked",
    "--script",
    extractScript,
  ]);
  assert.equal(calls[0].options.cwd, path.dirname(scriptDir));
});

test("fails closed when a required generator cannot launch or exits nonzero", () => {
  assert.throws(
    () =>
      runRequiredGenerator(extractScript, "extract-skills.py", {
        cwd: path.dirname(scriptDir),
        spawn: () => ({ error: Object.assign(new Error("uv missing"), { code: "ENOENT" }) }),
      }),
    /failed to launch.*uv missing/,
  );
  assert.throws(
    () =>
      runRequiredGenerator(extractScript, "extract-skills.py", {
        cwd: path.dirname(scriptDir),
        spawn: () => ({ status: 23 }),
      }),
    /exited with status 23/,
  );
});

test("rejects empty or malformed generated JSON catalogs", () => {
  const workdir = mkdtempSync(path.join(os.tmpdir(), "hermes-prebuild-"));
  try {
    const catalog = path.join(workdir, "catalog.json");
    writeFileSync(catalog, "[]\n");
    assert.throws(
      () => validateNonEmptyJsonArray(catalog, "catalog"),
      /must contain at least one item/,
    );
    writeFileSync(catalog, "{}\n");
    assert.throws(
      () => validateNonEmptyJsonArray(catalog, "catalog"),
      /must be a JSON array/,
    );
    writeFileSync(catalog, "[{\"id\":1}]\n");
    assert.equal(validateNonEmptyJsonArray(catalog, "catalog"), 1);
  } finally {
    rmSync(workdir, { recursive: true, force: true });
  }
});

test("prebuild has no silent empty-catalog fallback", () => {
  assert.doesNotMatch(prebuildSource, /writeEmptyFallback/);
  assert.doesNotMatch(prebuildSource, /spawnSync\("python3"/);
  assert.match(prebuildSource, /runRequiredGenerator/);
  assert.match(prebuildSource, /validateNonEmptyJsonArray/);
});
