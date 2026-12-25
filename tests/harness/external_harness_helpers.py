"""Shared test fixtures and mock CLI scripts for external Atlas Code harness tests."""

from __future__ import annotations

import stat
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas import config_coding_agents
from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.harness.events import RunEvent
from atlas.store import code_program_sessions, code_sessions
from atlas.store.code_sessions import CodeApprovalMode, CodeSession
from atlas.store.sessions import create_session

NOW = datetime(2026, 12, 19, 14, 0, tzinfo=UTC)


def model_config() -> LanguageModelConfig:
    return LanguageModelConfig(
        model="gpt-6-luna",
        effort=Efforts(
            run="high",
            compression_summary="high",
            memory_upkeep="high",
            title="none",
            rolodex="low",
            vision="medium",
        ),
        compress_at_tokens=250_000,
    )


def init_git_repo(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Atlas Dev"], cwd=root, check=True)
    (root / "app.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=root, check=True)


def write_mock_cli(path: Path, body: str) -> Path:
    path.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def patch_binary(
    monkeypatch: pytest.MonkeyPatch, expected: str | None, binary: Path | None
) -> None:
    def _finder(cmd: str) -> Path | None:
        return binary if (expected is not None and cmd == expected) else None

    monkeypatch.setattr(config_coding_agents, "find_code_harness_binary", _finder)


async def collect_events(agent: Agent, session_id: str, prompt: str) -> list[RunEvent]:
    run = agent.run(session_id, prompt, trigger="chat", toolset="code", surface="code")
    return [event async for event in run.events]


def setup_session(
    connection: Any,
    session_id: str,
    repo: Path,
    *,
    harness: str,
    approval_mode: CodeApprovalMode = "ask",
    model_override: str | None = None,
    device_id: str | None = None,
) -> None:
    create_session(
        connection,
        session_id,
        source="chat",
        model="gpt-6-luna",
        now=NOW.timestamp(),
        surface="code",
    )
    code_sessions.upsert(
        connection,
        CodeSession(
            session_id=session_id,
            workspace_root=str(repo),
            device_id=device_id,
            approval_mode=approval_mode,
            model_override=model_override,
            harness=harness,
            updated_at=NOW.timestamp(),
        ),
    )


def program_session(connection: Any, session_id: str) -> str | None:
    bound = code_sessions.get(connection, session_id)
    assert bound is not None
    kept = code_program_sessions.get(connection, session_id, bound.harness)
    return kept.program_session_id if kept is not None else None


def claude_events(*, resumed: bool) -> list[dict[str, Any]]:
    prefix = "Resumed " if resumed else "Fixed "
    full = f"{prefix}app.py."
    return [
        {"type": "system", "subtype": "init", "session_id": "claude-sess-42"},
        {"type": "stream_event", "event": {"type": "message_start"}},
        {
            "type": "stream_event",
            "event": {
                "type": "content_block_delta",
                "delta": {"type": "thinking_delta", "thinking": "Checking app.py"},
            },
        },
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "thinking", "thinking": "Checking app.py"},
                    {
                        "type": "tool_use",
                        "id": "tu-1",
                        "name": "Read",
                        "input": {"file_path": "app.py"},
                    },
                    {
                        "type": "tool_use",
                        "id": "tu-2",
                        "name": "Edit",
                        "input": {"file_path": "app.py", "old_string": "hi", "new_string": "hello"},
                    },
                    {
                        "type": "tool_use",
                        "id": "tu-3",
                        "name": "Bash",
                        "input": {"command": "pytest -q"},
                    },
                ]
            },
        },
        {
            "type": "user",
            "message": {
                "content": [
                    {"type": "tool_result", "tool_use_id": "tu-1", "content": "print('hi')"},
                    {"type": "tool_result", "tool_use_id": "tu-2", "content": "updated"},
                    {
                        "type": "tool_result",
                        "tool_use_id": "tu-3",
                        "content": "1 passed",
                        "is_error": False,
                    },
                ]
            },
        },
        {"type": "stream_event", "event": {"type": "message_start"}},
        {
            "type": "stream_event",
            "event": {
                "type": "content_block_delta",
                "delta": {"type": "text_delta", "text": prefix},
            },
        },
        {
            "type": "stream_event",
            "event": {
                "type": "content_block_delta",
                "delta": {"type": "text_delta", "text": "app.py."},
            },
        },
        {"type": "assistant", "message": {"content": [{"type": "text", "text": full}]}},
        {
            "type": "result",
            "subtype": "success",
            "session_id": "claude-sess-42",
            "is_error": False,
            "result": full,
        },
    ]


def acp_mock_script(perm_log: Path) -> str:
    return "\n".join(
        [
            "import json, sys",
            f"log_path = {str(perm_log)!r}",
            "def send(obj): print(json.dumps(obj), flush=True)",
            "def res(rid, val): send({'jsonrpc': '2.0', 'id': rid, 'result': val})",
            "def log(obj):",
            '    with open(log_path, "a", encoding="utf-8") as fh:',
            '        fh.write(json.dumps(obj) + "\\n")',
            "def upd(u):",
            '    send({"jsonrpc": "2.0", "method": "session/update", "params": {"update": u}})',
            "def ask_perm(pid, kind, title, allow_id, deny_id, always_id=None):",
            '    opts = [{"optionId": allow_id, "kind": "allow_once", "name": "Allow once"}]',
            "    if always_id:",
            '        opts.append({"optionId": always_id, "kind": "allow_always",',
            '                     "name": "Always"})',
            '    opts.append({"optionId": deny_id, "kind": "reject_once", "name": "Deny"})',
            '    tc = {"toolCallId": f"tc-{pid}", "kind": kind, "title": title,',
            '          "rawInput": {"command": "echo hi"}}',
            '    params = {"toolCall": tc, "options": opts}',
            '    send({"jsonrpc": "2.0", "id": pid, "method": "session/request_permission",',
            '          "params": params})',
            '    return json.loads(sys.stdin.readline())["result"]["outcome"]',
            "for raw in sys.stdin:",
            "    msg = json.loads(raw)",
            '    method, req_id = msg.get("method"), msg.get("id")',
            '    if method == "initialize":',
            '        caps = {"loadSession": True, "mcpCapabilities": {"http": True, "sse": True}}',
            '        res(req_id, {"protocolVersion": 1, "agentCapabilities": caps})',
            '    elif method in ("session/new", "session/load"):',
            '        log({"session_method": method, "params": msg.get("params")})',
            '        sid = msg["params"].get("sessionId") or "acp-sess-1"',
            '        res(req_id, {"sessionId": sid})',
            '    elif method == "session/set_model":',
            '        log({"model": msg["params"]["modelId"]})',
            "        res(req_id, {})",
            '    elif method == "session/prompt":',
            '        upd({"sessionUpdate": "agent_thought_chunk",',
            '             "content": {"type": "text", "text": "Planning"}})',
            '        r_perm = ask_perm("p1", "read", "Read app.py", "allow-1", "deny-1")',
            '        e_perm = ask_perm("p2", "execute", "Bash", "allow-2", "deny-2", "always-2")',
            '        log({"read_perm": r_perm, "exec_perm": e_perm})',
            '        upd({"sessionUpdate": "tool_call", "toolCallId": "tc-1", "kind": "execute",',
            '             "title": "Bash", "rawInput": {"command": "echo hi"},',
            '             "status": "in_progress"})',
            '        upd({"sessionUpdate": "tool_call_update", "toolCallId": "tc-1",',
            '             "rawOutput": "hi\\n", "status": "in_progress"})',
            '        upd({"sessionUpdate": "tool_call_update", "toolCallId": "tc-1",',
            '             "rawOutput": "hi\\n", "status": "completed"})',
            '        upd({"sessionUpdate": "agent_message_chunk",',
            '             "content": {"type": "text", "text": "OpenCode reply."}})',
            '        res(req_id, {"stopReason": "end_turn"})',
        ]
    )
