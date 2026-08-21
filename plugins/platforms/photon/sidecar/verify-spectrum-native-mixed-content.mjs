#!/usr/bin/env node
// Fail closed unless the exact pinned Spectrum SDK natively preserves mixed
// iMessage text + attachment payloads. This is intentionally read-only: older
// Hermes releases rewrote compiled third-party code at install and startup.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const SUPPORTED_VERSION = "12.6.0";
const REQUIRED_ANCHORS = [
  "const toOrderedParts = (text, attachments) => {",
  "const buildOrderedPartMessage = async",
  "const parts = toOrderedParts(message.content.text, attachments);",
  "content: asProviderGroup(items)",
  "const msg = await buildContentMessage(client, base, event.message, messageGuidStr",
];

function scriptDir() {
  return path.dirname(fileURLToPath(import.meta.url));
}

export function verifySpectrumNativeMixedContent(root = scriptDir()) {
  const packageRoot = path.join(root, "node_modules", "@spectrum-ts", "imessage");
  const packageJson = path.join(packageRoot, "package.json");
  const dist = path.join(packageRoot, "dist");
  if (!fs.existsSync(packageJson) || !fs.existsSync(dist)) {
    throw new Error(`@spectrum-ts/imessage installation not found under ${packageRoot}`);
  }

  const metadata = JSON.parse(fs.readFileSync(packageJson, "utf8"));
  if (metadata.version !== SUPPORTED_VERSION) {
    throw new Error(
      `expected @spectrum-ts/imessage ${SUPPORTED_VERSION}, found ${metadata.version || "unknown"}`
    );
  }

  const files = fs.readdirSync(dist)
    .filter((name) => name.endsWith(".js"))
    .map((name) => path.join(dist, name));
  const source = files.map((file) => fs.readFileSync(file, "utf8")).join("\n");
  const missing = REQUIRED_ANCHORS.filter((anchor) => !source.includes(anchor));
  if (missing.length) {
    throw new Error(
      `Spectrum ${SUPPORTED_VERSION} native mixed-content contract changed; missing: ${missing.join(", ")}`
    );
  }
  return { version: metadata.version, filesChecked: files.length };
}

const invokedDirectly =
  process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href;
if (invokedDirectly) {
  try {
    const root = process.argv[2] ? path.resolve(process.argv[2]) : scriptDir();
    const result = verifySpectrumNativeMixedContent(root);
    console.error(
      `photon-sidecar: Spectrum ${result.version} native mixed-content contract verified`
    );
  } catch (error) {
    console.error(
      `photon-sidecar: native mixed-content verification failed: ${error?.stack || error}`
    );
    process.exit(1);
  }
}