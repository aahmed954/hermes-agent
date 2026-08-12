"""R68-P4A completion-integrity gate — fail-closed artifact enforcement.

Acceptance matrix from phase-b design
``r68-p4-completion-integrity-gate-design-20260811.md`` §6–§7.

Every failure path must leave ``status != done``. Success paths must store
hash/size/newline manifests on the completion event / run metadata.
"""

from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

import pytest

from hermes_cli import kanban_db as kb


@pytest.fixture
def kanban_home(tmp_path, monkeypatch):
    home = tmp_path / ".hermes"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    kb.init_db()
    return home


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _status(conn, tid: str) -> str:
    return kb.get_task(conn, tid).status


def _blocked_events(conn, tid: str):
    return [e for e in kb.list_events(conn, tid) if e.kind == "completion_blocked_artifact"]


def _completed_events(conn, tid: str):
    return [e for e in kb.list_events(conn, tid) if e.kind == "completed"]


def test_complete_with_existing_canonical_file_stores_manifest(kanban_home, tmp_path):
    """PASS: one existing non-empty canonical file → done + hash manifest."""
    art = tmp_path / "deliverable.md"
    art.write_text("# report\nline2\n", encoding="utf-8")
    expected_sha = _sha(art)

    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="write report",
            body="DELIVERABLE: /data/projects/example/report.md",
        )
        assert kb.complete_task(
            conn,
            tid,
            summary="landed",
            metadata={"artifacts": [str(art)]},
        )
        task = kb.get_task(conn, tid)
        assert task.status == "done"
        run = kb.latest_run(conn, tid)
        manifests = run.metadata["artifact_manifests"]
        assert len(manifests) == 1
        m = manifests[0]
        assert m["sha256"] == expected_sha
        assert m["bytes"] == art.stat().st_size
        assert m["newline_count"] == 2
        assert m["stored_path"] == str(art)
        assert m["source"] == "kanban_complete"
        completed = _completed_events(conn, tid)[-1]
        assert completed.payload["artifact_manifests"][0]["sha256"] == expected_sha


def test_complete_scratch_file_only_after_durable_copy(kanban_home):
    """PASS only after durable attachment copy succeeds."""
    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="scratch deliverable",
            body="DELIVERABLE: scratch-out.md",
        )
        task = kb.get_task(conn, tid)
        ws = kb.resolve_workspace(task)
        kb.set_workspace_path(conn, tid, ws)
        artifact = ws / "out.md"
        artifact.write_text("durable-content\n", encoding="utf-8")
        assert kb.complete_task(
            conn,
            tid,
            summary="ok",
            metadata={"artifacts": [str(artifact)]},
        )
        assert not ws.exists()
        run = kb.latest_run(conn, tid)
        stored = Path(run.metadata["artifacts"][0])
        assert stored.exists()
        assert stored.read_text(encoding="utf-8") == "durable-content\n"
        assert stored.parent == kb.task_attachments_dir(tid)
        m = run.metadata["artifact_manifests"][0]
        assert m["sha256"] == _sha(stored)
        assert m["bytes"] > 0
        atts = kb.list_attachments(conn, tid)
        assert len(atts) == 1
        assert atts[0].stored_path == str(stored.resolve())


def test_complete_missing_path_fails_closed(kanban_home, tmp_path):
    missing = tmp_path / "nope.md"
    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="missing art",
            body="DELIVERABLE: /data/projects/x/missing.md",
        )
        with pytest.raises(kb.CompletionIntegrityError) as ei:
            kb.complete_task(
                conn,
                tid,
                summary="claimed done",
                metadata={"artifacts": [str(missing)]},
            )
        assert ei.value.code == "COMPLETE_ARTIFACT_MISSING"
        assert _status(conn, tid) != "done"
        assert _status(conn, tid) in {"running", "ready", "todo", "blocked"}
        assert _completed_events(conn, tid) == []
        blocked = _blocked_events(conn, tid)
        assert blocked
        assert blocked[-1].payload["code"] == "COMPLETE_ARTIFACT_MISSING"


def test_complete_zero_byte_file_fails(kanban_home, tmp_path):
    empty = tmp_path / "empty.md"
    empty.write_bytes(b"")
    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="empty art",
            body="ARTIFACT required",
        )
        with pytest.raises(kb.CompletionIntegrityError) as ei:
            kb.complete_task(
                conn,
                tid,
                summary="empty",
                metadata={"artifacts": [str(empty)]},
            )
        assert ei.value.code == "COMPLETE_ARTIFACT_EMPTY"
        assert _status(conn, tid) != "done"
        assert _completed_events(conn, tid) == []


def test_complete_directory_glob_and_variable_fail(kanban_home, tmp_path):
    d = tmp_path / "adir"
    d.mkdir()
    cases = [
        (str(d), "COMPLETE_ARTIFACT_INVALID"),
        (str(tmp_path / "*.md"), "COMPLETE_ARTIFACT_INVALID"),
        (str(tmp_path / "${HOME}/x.md"), "COMPLETE_ARTIFACT_INVALID"),
        ("relative/path.md", "COMPLETE_ARTIFACT_INVALID"),
    ]
    with kb.connect() as conn:
        for path, code in cases:
            tid = kb.create_task(
                conn,
                title=f"bad-{code}-{path[-12:]}",
                body="DELIVERABLE path needed",
            )
            with pytest.raises(kb.CompletionIntegrityError) as ei:
                kb.complete_task(
                    conn,
                    tid,
                    summary="bad path",
                    metadata={"artifacts": [path]},
                )
            assert ei.value.code == code
            assert _status(conn, tid) != "done"


def test_seed_body_missing_event_artifact_different_name_name_drift(kanban_home, tmp_path):
    """PASS with NAME_DRIFT warning when seed basename differs."""
    actual = tmp_path / "actual-name-drift.md"
    actual.write_text("content bound to task\n", encoding="utf-8")
    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="drift",
            body="DELIVERABLE: /data/projects/phase-b/recon/seed-expected-name.md",
        )
        assert kb.complete_task(
            conn,
            tid,
            summary="done under different stem",
            metadata={"artifacts": [str(actual)]},
        )
        assert _status(conn, tid) == "done"
        run = kb.latest_run(conn, tid)
        warnings = run.metadata.get("completion_warnings") or []
        assert any("NAME_DRIFT" in w for w in warnings)
        drift_ev = [
            e for e in kb.list_events(conn, tid) if e.kind == "completion_name_drift"
        ]
        assert drift_ev


def test_durable_attachment_outside_data_projects_passes(kanban_home, tmp_path):
    """Attachment foreign key is authoritative even outside /data/projects."""
    blob = tmp_path / "outside-attachment.md"
    blob.write_text("attachment body\n", encoding="utf-8")
    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="attach first",
            body="DELIVERABLE: /data/projects/phase-b/recon/seed.md",
        )
        att_id = kb.store_attachment_bytes(
            conn,
            tid,
            filename="outside-attachment.md",
            data=blob.read_bytes(),
            uploaded_by="kanban_attach",
        )
        assert att_id
        # No artifacts=[] — prior attachment alone must satisfy the gate.
        assert kb.complete_task(conn, tid, summary="attachment-only complete")
        assert _status(conn, tid) == "done"
        run = kb.latest_run(conn, tid)
        manifests = run.metadata["artifact_manifests"]
        assert len(manifests) >= 1
        assert manifests[0]["artifact_id"] == att_id
        assert manifests[0]["bytes"] > 0
        assert manifests[0]["sha256"]


def test_summary_names_file_without_manifest_or_attachment_fails(kanban_home, tmp_path):
    """Summary prose alone is not proof when body requires an artifact."""
    real = tmp_path / "ghost.md"
    real.write_text("exists but undeclared\n", encoding="utf-8")
    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="prose only",
            body="DELIVERABLE: /data/projects/phase-b/recon/ghost.md",
        )
        with pytest.raises(kb.CompletionIntegrityError) as ei:
            kb.complete_task(
                conn,
                tid,
                summary=f"wrote {real} please accept",
            )
        assert ei.value.code == "COMPLETE_ARTIFACT_MISSING"
        assert _status(conn, tid) != "done"
        assert _completed_events(conn, tid) == []


def test_artifact_required_false_without_result_type_fails(kanban_home):
    with kb.connect() as conn:
        tid = kb.create_task(conn, title="routing")
        with pytest.raises(kb.CompletionIntegrityError) as ei:
            kb.complete_task(
                conn,
                tid,
                summary="no type",
                artifact_required=False,
            )
        assert ei.value.code == "COMPLETE_RESULT_TYPE_REQUIRED"
        assert _status(conn, tid) != "done"
        blocked = _blocked_events(conn, tid)
        assert blocked[-1].payload["code"] == "COMPLETE_RESULT_TYPE_REQUIRED"


def test_artifact_required_false_with_controlled_result_type_passes(kanban_home):
    with kb.connect() as conn:
        tid = kb.create_task(conn, title="decision card")
        assert kb.complete_task(
            conn,
            tid,
            summary="chose option A",
            artifact_required=False,
            result_type="decision",
        )
        assert _status(conn, tid) == "done"
        run = kb.latest_run(conn, tid)
        assert run.metadata["artifact_required"] is False
        assert run.metadata["result_type"] == "decision"


def test_artifact_changes_during_settle_fails(kanban_home, tmp_path, monkeypatch):
    art = tmp_path / "mutating.md"
    art.write_text("v1\n", encoding="utf-8")

    calls = {"n": 0}

    def flaky_settle(path: Path) -> bool:
        calls["n"] += 1
        # First call (validate) fails settle → reject.
        return False

    monkeypatch.setattr(kb, "_mtime_settle_ok", flaky_settle)
    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="settle",
            body="report required",
        )
        with pytest.raises(kb.CompletionIntegrityError) as ei:
            kb.complete_task(
                conn,
                tid,
                summary="settling",
                metadata={"artifacts": [str(art)]},
            )
        assert ei.value.code == "COMPLETE_ARTIFACT_UNSETTLED"
        assert _status(conn, tid) != "done"
        assert _completed_events(conn, tid) == []
        assert calls["n"] >= 1


def test_transaction_rollback_on_integrity_failure_after_scratch_stage(
    kanban_home, monkeypatch
):
    """Failure after scratch copy but before done must leave status non-done
    and must not leave a completed event (write txn rolls back)."""
    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="rollback",
            body="DELIVERABLE: out.md",
        )
        task = kb.get_task(conn, tid)
        ws = kb.resolve_workspace(task)
        kb.set_workspace_path(conn, tid, ws)
        artifact = ws / "out.md"
        artifact.write_text("stage-me\n", encoding="utf-8")

        real_build = kb._build_artifact_manifest

        def boom(*args, **kwargs):
            # Let scratch copy succeed, then fail during manifest build.
            raise kb.CompletionIntegrityError(
                "injected failure after stage",
                code="COMPLETE_ARTIFACT_INVALID",
            )

        monkeypatch.setattr(kb, "_build_artifact_manifest", boom)
        with pytest.raises(kb.CompletionIntegrityError):
            kb.complete_task(
                conn,
                tid,
                summary="should roll back",
                metadata={"artifacts": [str(artifact)]},
            )
        assert _status(conn, tid) != "done"
        assert _completed_events(conn, tid) == []
        # Attachment row inserted inside the same txn must roll back.
        assert kb.list_attachments(conn, tid) == []
        blocked = _blocked_events(conn, tid)
        assert blocked
        assert blocked[-1].payload["code"] == "COMPLETE_ARTIFACT_INVALID"


def test_re_audit_detects_manifest_hash_drift(kanban_home, tmp_path):
    """After completion, if bytes change, re-hash diverges from stored manifest."""
    art = tmp_path / "pin.md"
    art.write_text("original\n", encoding="utf-8")
    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="pin",
            body="ledger file",
        )
        assert kb.complete_task(
            conn,
            tid,
            summary="pinned",
            metadata={"artifacts": [str(art)]},
        )
        run = kb.latest_run(conn, tid)
        pinned = run.metadata["artifact_manifests"][0]["sha256"]
        assert pinned == _sha(art)

    # Mutate after the fact — historical manifest must not match live bytes.
    art.write_text("tampered\n", encoding="utf-8")
    assert _sha(art) != pinned
    # Integrity check helper: re-read stored manifest vs live file.
    with kb.connect() as conn:
        run = kb.latest_run(conn, tid)
        stored_sha = run.metadata["artifact_manifests"][0]["sha256"]
        live = Path(run.metadata["artifact_manifests"][0]["stored_path"])
        assert live.exists()
        assert _sha(live) != stored_sha
        # Card stays historically done — reopen/supersede is a policy action,
        # not silent rewrite.
        assert _status(conn, tid) == "done"


def test_inferred_body_requires_artifact_without_explicit_flag(kanban_home):
    """Body with DELIVERABLE defaults to required=true."""
    with kb.connect() as conn:
        tid = kb.create_task(
            conn,
            title="inferred",
            body="Please produce the DELIVERABLE report under phase-b.",
        )
        with pytest.raises(kb.CompletionIntegrityError) as ei:
            kb.complete_task(conn, tid, summary="forgot artifact")
        assert ei.value.code == "COMPLETE_ARTIFACT_MISSING"
        assert _status(conn, tid) != "done"


def test_legacy_summary_only_without_artifact_language_still_passes(kanban_home):
    """Non-artifact bodies keep working without result_type (legacy compat)."""
    with kb.connect() as conn:
        tid = kb.create_task(conn, title="lifecycle ping")
        assert kb.complete_task(conn, tid, summary="ok")
        assert _status(conn, tid) == "done"


def test_failure_injection_no_done_on_any_reject_code(kanban_home, tmp_path):
    """Battery: no rejected completion may leave status=done."""
    empty = tmp_path / "z.md"
    empty.write_bytes(b"")
    missing = tmp_path / "missing.md"
    good = tmp_path / "good.md"
    good.write_text("x\n", encoding="utf-8")

    injections = [
        {
            "body": "DELIVERABLE: x",
            "kwargs": {"summary": "s", "metadata": {"artifacts": [str(missing)]}},
            "code": "COMPLETE_ARTIFACT_MISSING",
        },
        {
            "body": "report",
            "kwargs": {"summary": "s", "metadata": {"artifacts": [str(empty)]}},
            "code": "COMPLETE_ARTIFACT_EMPTY",
        },
        {
            "body": None,
            "kwargs": {
                "summary": "s",
                "artifact_required": False,
            },
            "code": "COMPLETE_RESULT_TYPE_REQUIRED",
        },
        {
            "body": "ARTIFACT",
            "kwargs": {"summary": f"see {good}"},
            "code": "COMPLETE_ARTIFACT_MISSING",
        },
    ]
    with kb.connect() as conn:
        for i, case in enumerate(injections):
            tid = kb.create_task(
                conn,
                title=f"inject-{i}",
                body=case["body"],
            )
            with pytest.raises(kb.CompletionIntegrityError) as ei:
                kb.complete_task(conn, tid, **case["kwargs"])
            assert ei.value.code == case["code"], case
            assert _status(conn, tid) != "done"
            assert _completed_events(conn, tid) == []
