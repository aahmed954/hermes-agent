#!/usr/bin/env python3
"""Generate the Automation Blueprints catalog JSON for the docs site.

Mirrors ``extract-skills.py``: imports the single-source-of-truth blueprint
definitions from ``cron/blueprint_catalog.py`` and emits a flat JSON array the
docs page renders into cards (description, schedule, copy-paste slash command,
and a ``hermes://`` "Send to App" deep-link).

Output: ``website/static/api/automation-blueprints-index.json`` (served at
``/docs/api/automation-blueprints-index.json``). Run automatically by
``website/scripts/prebuild.mjs`` before ``npm start`` / ``npm run build``.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

# Repo root = two levels up from website/scripts/.
REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

OUTPUT = REPO_ROOT / "website" / "static" / "api" / "automation-blueprints-index.json"


def build_index() -> list:
    from cron.blueprint_catalog import CATALOG, blueprint_catalog_entry

    return [blueprint_catalog_entry(r) for r in CATALOG]


def main() -> int:
    try:
        index = build_index()
    except Exception as e:
        sys.stderr.write(f"extract-automation-blueprints: generation failed: {e}\n")
        return 1

    if not isinstance(index, list) or not index:
        sys.stderr.write("extract-automation-blueprints: generated index is empty\n")
        return 1

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary_output: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=OUTPUT.parent,
            prefix=f".{OUTPUT.name}.",
            suffix=".tmp",
            delete=False,
        ) as f:
            temporary_output = Path(f.name)
            json.dump(index, f, separators=(",", ":"))
        temporary_output.replace(OUTPUT)
        temporary_output = None
    except Exception as e:
        sys.stderr.write(f"extract-automation-blueprints: write failed: {e}\n")
        return 1
    finally:
        if temporary_output is not None:
            temporary_output.unlink(missing_ok=True)

    sys.stderr.write(f"extract-automation-blueprints: wrote {len(index)} blueprints -> {OUTPUT}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
