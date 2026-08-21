"""Coverage contracts for the explicit OSV lockfile scan."""

from datetime import date
from pathlib import Path
import tomllib


REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "osv-scanner.yml"
VEX_CONFIG = REPO_ROOT / "osv-scanner.toml"
EXPECTED_LOCKFILES = {
    "uv.lock",
    "package-lock.json",
    "website/package-lock.json",
    "plugins/platforms/photon/sidecar/package-lock.json",
    "scripts/whatsapp-bridge/package-lock.json",
}
SCRIPT_LOCKFILES = tuple(sorted((REPO_ROOT / "website" / "scripts").glob("*.py.lock")))


def test_osv_workflow_covers_every_supported_repository_lockfile():
    workflow = WORKFLOW.read_text(encoding="utf-8")

    missing = sorted(
        lockfile
        for lockfile in EXPECTED_LOCKFILES
        if f"--lockfile={lockfile}" not in workflow
    )

    assert not missing, f"OSV workflow omits lockfiles: {missing}"


def test_pep723_script_locks_have_native_blocking_audit_and_root_lock_coverage():
    workflow = WORKFLOW.read_text(encoding="utf-8")
    root_packages = {
        (package["name"], package["version"])
        for package in tomllib.loads((REPO_ROOT / "uv.lock").read_text(encoding="utf-8"))[
            "package"
        ]
    }

    assert SCRIPT_LOCKFILES
    assert "version: \"0.11.29\"" in workflow
    assert "uv audit --locked --script \"$script\"" in workflow
    assert "-name '*.py.lock'" in workflow
    for lockfile in SCRIPT_LOCKFILES:
        relative_lock = lockfile.relative_to(REPO_ROOT).as_posix()
        assert f"--lockfile={relative_lock}" not in workflow
        packages = {
            (package["name"], package["version"])
            for package in tomllib.loads(lockfile.read_text(encoding="utf-8")).get(
                "package", []
            )
        }
        assert packages <= root_packages, (
            f"{relative_lock} contains packages absent from scanner-covered uv.lock: "
            f"{sorted(packages - root_packages)}"
        )


def test_source_remediated_osv_findings_have_expiring_evidence():
    config = tomllib.loads(VEX_CONFIG.read_text(encoding="utf-8"))
    ignored = {entry["id"]: entry for entry in config["IgnoredVulns"]}

    assert set(ignored) == {"GHSA-pmqc-57g8-c22c", "GHSA-xq8w-9jvx-gm3v"}
    assert "test_compression_rotation_state.py" in ignored["GHSA-pmqc-57g8-c22c"]["reason"]
    assert "test_feishu.py::TestWebhookSecurity" in ignored["GHSA-xq8w-9jvx-gm3v"]["reason"]
    for entry in ignored.values():
        assert entry["ignoreUntil"] >= date.today()

