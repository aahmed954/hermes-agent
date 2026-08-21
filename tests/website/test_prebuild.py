"""Behavior tests for the website prebuild orchestrator."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


PREBUILD = (
    Path(__file__).resolve().parents[2] / "website" / "scripts" / "prebuild.mjs"
)


@pytest.mark.parametrize("strict", [True, False])
def test_prebuild_preserves_valid_blueprints_when_generator_writes_empty(
    tmp_path, strict
):
    repo = tmp_path / "repo"
    website = repo / "website"
    scripts = website / "scripts"
    api = website / "static" / "api"
    scripts.mkdir(parents=True)
    api.mkdir(parents=True)

    shutil.copy2(PREBUILD, scripts / "prebuild.mjs")
    for name in (
        "extract-skills.py",
        "generate-llms-txt.py",
        "extract-automation-blueprints.py",
    ):
        (scripts / name).touch()

    (api / "skills-index.json").write_text(
        json.dumps({"skills": [{"name": "fixture-skill"}]}), encoding="utf-8"
    )
    expected = [{"key": "existing-valid-blueprint"}]
    blueprints = api / "automation-blueprints-index.json"
    blueprints.write_text(json.dumps(expected), encoding="utf-8")

    fake_python = tmp_path / "fake-python"
    fake_python.write_text(
        f"""#!{sys.executable}
import json
import sys
from pathlib import Path

if sys.argv[1:2] == ["-c"]:
    raise SystemExit(0)

website = Path.cwd()
name = Path(sys.argv[1]).name
api = website / "static" / "api"
api.mkdir(parents=True, exist_ok=True)
if name == "extract-skills.py":
    (api / "skills.json").write_text('[{{"name":"fixture"}}]')
elif name == "extract-automation-blueprints.py":
    (api / "automation-blueprints-index.json").write_text('[]')
raise SystemExit(0)
""",
        encoding="utf-8",
    )
    fake_python.chmod(0o755)

    command = ["node", str(scripts / "prebuild.mjs")]
    if strict:
        command.append("--strict")
    result = subprocess.run(
        command,
        cwd=website,
        env={**os.environ, "PYTHON": str(fake_python)},
        text=True,
        capture_output=True,
        check=False,
    )

    if strict:
        assert result.returncode != 0
    else:
        assert result.returncode == 0
    assert "output is missing, invalid, or empty" in result.stderr
    assert json.loads(blueprints.read_text(encoding="utf-8")) == expected
