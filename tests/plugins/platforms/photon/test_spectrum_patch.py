"""Regression tests for Spectrum's native mixed text+attachment contract."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import textwrap
import time
import urllib.request
from pathlib import Path


_SIDECAR = Path("plugins/platforms/photon/sidecar")
_VERIFIER = _SIDECAR / "verify-spectrum-native-mixed-content.mjs"


def _sidecar_env(port: int) -> dict[str, str]:
    return {
        **os.environ,
        "PHOTON_PROJECT_ID": "test-project",
        "PHOTON_PROJECT_SECRET": "test-secret",
        "PHOTON_SIDECAR_PORT": str(port),
        "PHOTON_SIDECAR_TOKEN": "test-token",
    }


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _write_sidecar_fixture(tmp_path: Path) -> Path:
    sidecar = tmp_path / "sidecar"
    sidecar.mkdir()
    for source in _SIDECAR.glob("*.mjs"):
        if source.name == _VERIFIER.name:
            continue
        shutil.copyfile(source, sidecar / source.name)

    package = sidecar / "node_modules" / "spectrum-ts"
    (package / "providers").mkdir(parents=True)
    (package / "package.json").write_text(
        json.dumps(
            {
                "name": "spectrum-ts",
                "type": "module",
                "exports": {
                    ".": "./index.js",
                    "./providers/imessage": "./providers/imessage.js",
                },
            }
        ),
        encoding="utf-8",
    )
    (package / "index.js").write_text(
        textwrap.dedent(
            """
            export async function Spectrum() {
              return {
                messages: { [Symbol.asyncIterator]() { return { next: () => new Promise(() => {}) }; } },
                stop: async () => undefined,
              };
            }
            export const attachment = value => value;
            export const voice = value => value;
            export const text = value => value;
            export const markdown = value => value;
            export const richlink = value => value;
            export const typing = value => value;
            export const poll = value => value;
            """
        ).lstrip(),
        encoding="utf-8",
    )
    (package / "providers" / "imessage.js").write_text(
        "export function imessage() { return {}; }\n"
        "imessage.config = () => ({});\n"
        "imessage.effect = { message: {} };\n"
        "export const effect = () => ({});\n",
        encoding="utf-8",
    )
    return sidecar


def test_sidecar_reaches_health_without_runtime_dependency_patch(tmp_path: Path) -> None:
    sidecar = _write_sidecar_fixture(tmp_path)
    port = _free_port()
    proc = subprocess.Popen(
        ["node", "index.mjs"],
        cwd=sidecar,
        env=_sidecar_env(port),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/healthz",
        data=b"{}",
        headers={"X-Hermes-Sidecar-Token": "test-token"},
        method="POST",
    )
    try:
        deadline = time.monotonic() + 5
        while True:
            try:
                with urllib.request.urlopen(request, timeout=0.5) as response:
                    payload = json.load(response)
                break
            except OSError:
                if proc.poll() is not None or time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
        assert payload["ok"] is True
        assert proc.poll() is None
    finally:
        proc.terminate()
        _, stderr = proc.communicate(timeout=5)

    assert "mixed attachment patch" not in stderr.lower()


def _write_native_contract_fixture(tmp_path: Path, *, native: bool) -> Path:
    root = tmp_path / "sdk"
    package = root / "node_modules" / "@spectrum-ts" / "imessage"
    dist = package / "dist"
    dist.mkdir(parents=True)
    (package / "package.json").write_text(
        json.dumps({"name": "@spectrum-ts/imessage", "version": "12.6.0"}),
        encoding="utf-8",
    )
    if native:
        source = """
        const toOrderedParts = (text, attachments) => {
          return attachments;
        };
        const buildOrderedPartMessage = async () => undefined;
        const buildUnwrappedContentMessage = async (client, base, message) => {
          const attachments = message.content.attachments;
          const parts = toOrderedParts(message.content.text, attachments);
          const items = parts;
          return { content: asProviderGroup(items) };
        };
        const toInboundMessages = async (client, cache, event, messageGuidStr) => {
          const base = {};
          const msg = await buildContentMessage(client, base, event.message, messageGuidStr, {});
          return [msg];
        };
        """
    else:
        source = "const legacyAttachmentOnlyMapper = true;\n"
    (dist / "index.js").write_text(textwrap.dedent(source), encoding="utf-8")
    return root


def test_native_contract_verifier_accepts_the_pinned_mapper_read_only(
    tmp_path: Path,
) -> None:
    root = _write_native_contract_fixture(tmp_path, native=True)
    chunk = root / "node_modules" / "@spectrum-ts" / "imessage" / "dist" / "index.js"
    before = chunk.read_bytes()
    result = subprocess.run(
        ["node", str(_VERIFIER), str(root)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "native mixed-content contract verified" in result.stderr
    assert chunk.read_bytes() == before


def test_native_contract_verifier_rejects_a_legacy_mapper(tmp_path: Path) -> None:
    root = _write_native_contract_fixture(tmp_path, native=False)
    result = subprocess.run(
        ["node", str(_VERIFIER), str(root)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 1
    assert "contract changed" in result.stderr


def test_sidecar_metadata_pins_verified_spectrum_without_mutating_postinstall() -> None:
    package = json.loads((_SIDECAR / "package.json").read_text(encoding="utf-8"))
    assert package["dependencies"]["spectrum-ts"] == "12.6.0"
    assert (
        package["scripts"]["postinstall"]
        == "node verify-spectrum-native-mixed-content.mjs"
    )
    assert not (_SIDECAR / "patch-spectrum-mixed-attachments.mjs").exists()