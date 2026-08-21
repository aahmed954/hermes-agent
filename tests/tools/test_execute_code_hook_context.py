"""Regression tests for execute_code nested-tool hook identity propagation."""

from __future__ import annotations

import importlib.util
import inspect
import json
import socket
import sys
import threading
from pathlib import Path

import model_tools
from tools import code_execution_tool as cet


def _round_trip_rpc(monkeypatch, handler, *, session_id, turn_id, parent_call):
    monkeypatch.setattr(model_tools, "handle_function_call", handler)
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    stop_event = threading.Event()
    counter = [0]
    log = []
    token = "rpc-test-token"
    thread = threading.Thread(
        target=cet._rpc_server_loop,
        args=(
            server,
            "task-1",
            log,
            counter,
            5,
            frozenset({"read_file", "write_file"}),
            stop_event,
            token,
            session_id,
            turn_id,
            "request-1",
            parent_call,
        ),
        daemon=True,
    )
    thread.start()
    client = socket.create_connection(server.getsockname(), timeout=2)
    request = {
        "token": token,
        "tool": "read_file" if parent_call == "outer-call-1" else "write_file",
        "args": {"path": "/tmp/probe"},
    }
    client.sendall((json.dumps(request) + "\n").encode())
    response = b""
    while b"\n" not in response:
        response += client.recv(65536)
    client.close()
    stop_event.set()
    server.close()
    thread.join(timeout=2)
    return json.loads(response.decode()), counter


def test_rpc_server_propagates_parent_hook_identity(monkeypatch):
    captured = {}

    def fake_handle(function_name, function_args, **kwargs):
        captured.update(
            {
                "function_name": function_name,
                "function_args": function_args,
                **kwargs,
            }
        )
        return json.dumps({"ok": True})

    response, counter = _round_trip_rpc(
        monkeypatch,
        fake_handle,
        session_id="session-1",
        turn_id="turn-1",
        parent_call="outer-call-1",
    )
    assert response == {"ok": True}
    assert captured["task_id"] == "task-1"
    assert captured["session_id"] == "session-1"
    assert captured["turn_id"] == "turn-1"
    assert captured["api_request_id"] == "request-1"
    assert captured["tool_call_id"] == "outer-call-1:nested:1"
    assert counter == [1]


def test_nested_write_reuses_parent_exact_turn_soul_gate(monkeypatch):
    plugin_path = Path.home() / ".hermes/plugins/soul-gates/__init__.py"
    spec = importlib.util.spec_from_file_location("soul_gates_nested_rpc_test", plugin_path)
    assert spec is not None and spec.loader is not None
    gates = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = gates
    spec.loader.exec_module(gates)
    gates._reset_state_for_tests()

    gates.pre_llm_call(
        session_id="session-1",
        task_id="task-1",
        turn_id="turn-1",
        user_message="Research then write the verified artifact.",
        platform="cli",
    )
    gates.post_tool_call(
        tool_name="read_file",
        args={"path": "/tmp/source"},
        result='{"content": "source"}',
        status="ok",
        session_id="session-1",
        task_id="task-1",
        turn_id="turn-1",
    )

    def gate_aware_handle(function_name, function_args, **kwargs):
        decision = gates.pre_tool_call(
            tool_name=function_name,
            args=function_args,
            session_id=kwargs.get("session_id", ""),
            task_id=kwargs.get("task_id", ""),
            turn_id=kwargs.get("turn_id", ""),
        )
        if decision:
            return json.dumps({"error": decision["message"]})
        return json.dumps({"ok": True})

    response, counter = _round_trip_rpc(
        monkeypatch,
        gate_aware_handle,
        session_id="session-1",
        turn_id="turn-1",
        parent_call="outer-write-call",
    )
    assert response == {"ok": True}
    assert counter == [1]
    gates._reset_state_for_tests()


def test_all_execute_code_dispatch_paths_accept_hook_identity():
    required = {
        "session_id",
        "turn_id",
        "api_request_id",
        "parent_tool_call_id",
    }
    for function in (
        cet._rpc_server_loop,
        cet._rpc_poll_loop,
        cet._execute_remote,
        cet.execute_code,
    ):
        assert required.issubset(inspect.signature(function).parameters)

    source = inspect.getsource(cet)
    assert 'session_id=kw.get("session_id")' in source
    assert 'turn_id=kw.get("turn_id")' in source
    assert 'api_request_id=kw.get("api_request_id")' in source
    assert 'parent_tool_call_id=kw.get("tool_call_id")' in source
