"""Function-level proof for todo snapshot handling at compression boundaries."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock, patch

from hermes_state import SessionDB
from tools.todo_tool import TODO_INJECTION_HEADER


def _agent_with_tail(db: SessionDB, session_id: str, tail: dict):
    db.create_session(session_id, source="cli")
    with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key"}):
        from run_agent import AIAgent

        agent = AIAgent(
            api_key="test-key",
            base_url="https://openrouter.ai/api/v1",
            model="test/model",
            platform="cli",
            quiet_mode=True,
            session_db=db,
            session_id=session_id,
            skip_context_files=True,
            skip_memory=True,
        )

    compressor = MagicMock()
    compressor.compress.return_value = [
        {"role": "user", "content": "[CONTEXT COMPACTION] summary"},
        {"role": "assistant", "content": "acknowledged"},
        tail,
    ]
    compressor.compression_count = 1
    compressor.last_prompt_tokens = 0
    compressor.last_completion_tokens = 0
    compressor._last_summary_error = None
    compressor._last_compress_aborted = False
    compressor._last_summary_auth_failure = False
    compressor._last_aux_model_failure_model = None
    compressor._last_aux_model_failure_error = None
    agent.context_compressor = compressor
    agent.compression_in_place = True
    agent._todo_store.write(
        [
            {
                "id": "security-proof",
                "content": "retain the active task without elevating its role",
                "status": "in_progress",
            }
        ]
    )
    return agent


def _compress(agent):
    return agent._compress_context(
        [
            {"role": "user", "content": "original request"},
            {"role": "assistant", "content": "working"},
        ],
        "system prompt",
        approx_tokens=120_000,
    )[0]


def test_todo_snapshot_merge_keeps_real_user_classification(tmp_path: Path) -> None:
    from agent.conversation_compression import _is_real_user_message

    db = SessionDB(db_path=tmp_path / "state.db")
    agent = _agent_with_tail(
        db,
        "TODO_SNAPSHOT_REAL_USER_MERGE",
        {"role": "user", "content": "continue the real user request"},
    )

    compressed = _compress(agent)

    todo_messages = [
        message
        for message in compressed
        if TODO_INJECTION_HEADER in str(message.get("content") or "")
    ]
    assert len(todo_messages) == 1
    merged = todo_messages[0]
    assert merged is compressed[-1]
    assert merged["content"].startswith("continue the real user request")
    assert merged["content"] != agent._todo_store.format_for_injection()
    assert "_todo_snapshot_synthetic" not in merged
    assert _is_real_user_message(merged) is True
    assert all(
        left.get("role") != right.get("role")
        for left, right in zip(compressed, compressed[1:])
    )


def test_standalone_todo_snapshot_is_flagged_synthetic(tmp_path: Path) -> None:
    from agent.context_compressor import COMPRESSION_CONTINUATION_USER_CONTENT
    from agent.conversation_compression import _is_real_user_message

    db = SessionDB(db_path=tmp_path / "state.db")
    agent = _agent_with_tail(
        db,
        "TODO_SNAPSHOT_STANDALONE",
        {"role": "user", "content": COMPRESSION_CONTINUATION_USER_CONTENT},
    )

    compressed = _compress(agent)

    snapshot = compressed[-1]
    assert snapshot["content"] == agent._todo_store.format_for_injection()
    assert snapshot.get("_todo_snapshot_synthetic") is True
    assert _is_real_user_message(snapshot) is False
    assert any(
        message.get("content") == COMPRESSION_CONTINUATION_USER_CONTENT
        for message in compressed
    )


def test_stale_snapshot_refresh_is_flagged_synthetic(tmp_path: Path) -> None:
    stale = f"{TODO_INJECTION_HEADER}\n- [ ] stale. old finished task (pending)"
    db = SessionDB(db_path=tmp_path / "state.db")
    agent = _agent_with_tail(
        db,
        "TODO_SNAPSHOT_STALE_REFRESH",
        {"role": "user", "content": stale},
    )

    compressed = _compress(agent)

    snapshot = compressed[-1]
    assert snapshot.get("_todo_snapshot_synthetic") is True
    assert "security-proof" in snapshot["content"]
    assert "old finished task" not in snapshot["content"]
    assert sum(
        str(message.get("content") or "").count(TODO_INJECTION_HEADER)
        for message in compressed
    ) == 1


def test_reinjected_stale_snapshot_is_stripped_before_merge(tmp_path: Path) -> None:
    from agent.conversation_compression import (
        _is_real_user_message,
        _strip_stale_todo_snapshot,
    )

    real_user_text = "please fix the login bug"
    previously_merged = (
        f"{real_user_text}\n\n"
        f"{TODO_INJECTION_HEADER}\n- [ ] stale. old finished task (pending)"
    )
    assert _strip_stale_todo_snapshot(previously_merged) == real_user_text

    db = SessionDB(db_path=tmp_path / "state.db")
    agent = _agent_with_tail(
        db,
        "TODO_SNAPSHOT_REINJECTION_HYGIENE",
        {"role": "user", "content": previously_merged},
    )

    compressed = _compress(agent)

    merged = compressed[-1]
    assert merged["content"].startswith(real_user_text)
    assert "security-proof" in merged["content"]
    assert "old finished task" not in merged["content"]
    assert merged["content"].count(TODO_INJECTION_HEADER) == 1
    assert "_todo_snapshot_synthetic" not in merged
    assert _is_real_user_message(merged) is True
