import { existsSync, readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";

export function runRequiredGenerator(
  script,
  label,
  { cwd, spawn = spawnSync } = {},
) {
  if (!existsSync(script)) {
    throw new Error(`[prebuild] ${label} is required but missing: ${script}`);
  }

  const result = spawn("uv", ["run", "--locked", "--script", script], {
    cwd,
    stdio: "inherit",
  });
  if (result.error) {
    throw new Error(
      `[prebuild] ${label} failed to launch with uv: ${result.error.message}`,
      { cause: result.error },
    );
  }
  if (result.status !== 0) {
    const suffix = result.signal ? ` (signal ${result.signal})` : "";
    throw new Error(
      `[prebuild] ${label} exited with status ${result.status}${suffix}`,
    );
  }
}

export function validateNonEmptyJsonArray(file, label) {
  let value;
  try {
    value = JSON.parse(readFileSync(file, "utf8"));
  } catch (error) {
    throw new Error(`[prebuild] ${label} is not valid JSON: ${error.message}`, {
      cause: error,
    });
  }
  if (!Array.isArray(value)) {
    throw new Error(`[prebuild] ${label} must be a JSON array: ${file}`);
  }
  if (value.length === 0) {
    throw new Error(
      `[prebuild] ${label} must contain at least one item: ${file}`,
    );
  }
  return value.length;
}
