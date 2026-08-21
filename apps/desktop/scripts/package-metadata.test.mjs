import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "vitest";

const packageDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const packageJson = JSON.parse(
  fs.readFileSync(path.join(packageDir, "package.json"), "utf8"),
);

test("Linux package metadata names the canonical project homepage", () => {
  assert.equal(
    packageJson.homepage,
    "https://github.com/NousResearch/hermes-agent",
  );
});

test("desktopName stays aligned with the Electron application ID", () => {
  assert.equal(packageJson.desktopName, packageJson.build.appId);
});
