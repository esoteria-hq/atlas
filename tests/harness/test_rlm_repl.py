"""Unit and security tests for the sandboxed RLM Python REPL (`atlas.harness.rlm_repl`)."""

import time

import pytest

from atlas.harness.rlm_repl import (
    RlmSecurityError,
    RlmWorkspace,
    clear_all_workspaces,
    clear_workspace,
    head_tail_truncate,
    validate_code,
    workspace_for,
)


def test_head_tail_truncate_preserves_head_and_tail_with_omission_marker() -> None:
    text = "HEAD_" + ("x" * 1000) + "_TAIL"
    out, truncated = head_tail_truncate(text, 200)
    assert truncated is True
    assert out.startswith("HEAD_")
    assert out.endswith("_TAIL")
    assert "chars omitted" in out
    assert len(out) <= 220

    short, was_truncated = head_tail_truncate("hello", 200)
    assert was_truncated is False
    assert short == "hello"


def test_workspace_persists_variables_and_auto_prints_trailing_expression() -> None:
    ws = RlmWorkspace(session_id="sess-persist")
    r1 = ws.execute("x = [10, 20, 30]\ny = sum(x)")
    assert r1.ok is True
    assert r1.error is None
    assert "x" in r1.variables
    assert "y" in r1.variables

    r2 = ws.execute("y * 2")
    assert r2.ok is True
    assert r2.stdout.strip() == "120"

    r3 = ws.execute("import json, re, statistics\nstatistics.mean(x)")
    assert r3.ok is True
    assert r3.stdout.strip() == "20"


@pytest.mark.parametrize(
    "malicious_code",
    [
        "import os\nos.listdir('.')",
        "import subprocess\nsubprocess.run(['id'])",
        "import socket",
        "import urllib.request",
        "from pathlib import Path",
        "open('/etc/passwd').read()",
        "eval('1+1')",
        "exec('x=1')",
        "__import__('os')",
        "().__class__.__bases__[0].__subclasses__()",
        "globals()",
        "locals()",
        "getattr(str, '__subclasses__')",
        "getattr([], '_secret')",
    ],
)
def test_sandbox_blocks_imports_builtins_and_dunder_escapes(malicious_code: str) -> None:
    ws = RlmWorkspace(session_id="sess-sec")
    result = ws.execute(malicious_code)
    assert result.ok is False
    assert result.error is not None
    assert "RlmSecurityError" in result.error


def test_validate_code_allows_urllib_parse_only() -> None:
    validate_code("from urllib.parse import urlparse\nurlparse('https://example.com')")
    with pytest.raises(RlmSecurityError):
        validate_code("from urllib.request import urlopen")


def test_infinite_loop_hits_compute_timeout_and_recovers() -> None:
    ws = RlmWorkspace(session_id="sess-timeout")
    result = ws.execute("while True:\n    pass", timeout_seconds=0.35)
    assert result.ok is False
    assert result.error is not None
    assert "TimeoutError" in result.error

    follow_up = ws.execute("print('recovered')")
    assert follow_up.ok is True
    assert "recovered" in follow_up.stdout


def test_host_io_wait_pauses_compute_timeout() -> None:
    ws = RlmWorkspace(session_id="sess-io")

    def slow_host_call() -> str:
        with ws.host_io_wait():
            time.sleep(0.45)
        return "host-ok"

    ws.bind_callbacks({"slow_host": slow_host_call})
    result = ws.execute("res = slow_host()\nprint(res)", timeout_seconds=0.25)
    assert result.ok is True
    assert "host-ok" in result.stdout


def test_context_tool_outputs_answer_and_workspace_eviction() -> None:
    clear_all_workspaces()
    ws = workspace_for("sess-evict")
    ws.put_context("user_0", "alpha\nbeta\ngamma")
    var_name, parsed = ws.put_tool_output(
        "call-1", "SearchEmailThreads", '{"threads":[{"id":"t1"}]}'
    )
    assert var_name == "_out_1"
    assert isinstance(parsed, dict)
    assert parsed["threads"][0]["id"] == "t1"

    res = ws.execute("set_answer(ctx.upper() + ':' + _out_1['threads'][0]['id'])")
    assert res.ok is True
    assert res.answer_set is True
    assert ws.read_var("_answer") == "ALPHA\nBETA\nGAMMA:t1"
    assert ws.read_var("nonexistent") is None

    clear_workspace("sess-evict")
    fresh = workspace_for("sess-evict")
    assert fresh is not ws
    assert fresh.read_var("_answer") is None
    clear_all_workspaces()
