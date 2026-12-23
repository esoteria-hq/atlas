"""Unit and real-subprocess end-to-end tests for external Atlas Code harnesses."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas import config_coding_agents
from atlas.api.history import code_detail, history_messages
from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.harness.code_external_drivers import (
    AcpMcpServer,
    AcpPermissionOption,
    PermissionRequestEvent,
    TurnLaunchConfig,
    acp_mcp_servers_payload,
    acp_permission_response,
    build_driver,
    canonical_tool_name,
    normalize_tool_arguments,
)
from atlas.harness.code_external_harness import (
    build_child_environment,
    external_session_for,
    stream_external_turn,
)
from atlas.harness.code_step_detail import extract_code_detail
from atlas.harness.control import RunControl
from atlas.harness.events import (
    MessageComplete,
    MessageDelta,
    RunEvent,
    Thinking,
    ToolComplete,
    ToolOutputDelta,
    ToolStart,
)
from atlas.store import code_checkpoints, code_program_sessions, code_sessions, tasks
from atlas.store.code_sessions import CodeApprovalMode, CodeSession
from atlas.store.db import connect
from atlas.store.sessions import create_session, display_history

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 19, 14, 0, tzinfo=UTC)


def _model_config() -> LanguageModelConfig:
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


def _init_git_repo(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Atlas Dev"], cwd=root, check=True)
    (root / "app.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=root, check=True)


def _write_mock_cli(path: Path, body: str) -> Path:
    path.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _patch_binary(
    monkeypatch: pytest.MonkeyPatch, expected: str | None, binary: Path | None
) -> None:
    def _finder(cmd: str) -> Path | None:
        return binary if (expected is not None and cmd == expected) else None

    monkeypatch.setattr(config_coding_agents, "find_code_harness_binary", _finder)


async def _collect(agent: Agent, session_id: str, prompt: str) -> list[RunEvent]:
    run = agent.run(session_id, prompt, trigger="chat", toolset="code", surface="code")
    return [event async for event in run.events]


def _setup_session(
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


def _program_session(connection: Any, session_id: str) -> str | None:
    bound = code_sessions.get(connection, session_id)
    assert bound is not None
    kept = code_program_sessions.get(connection, session_id, bound.harness)
    return kept.program_session_id if kept is not None else None


def test_canonical_tool_names_and_arguments() -> None:
    assert canonical_tool_name("Read") == "CodeRead"
    assert canonical_tool_name("view_file") == "CodeRead"
    assert canonical_tool_name("MultiEdit") == "CodeEdit"
    assert canonical_tool_name("file_change") == "CodeEdit"
    assert canonical_tool_name("write_file") == "CodeWrite"
    assert canonical_tool_name("grep") == "CodeGrep"
    assert canonical_tool_name("find") == "CodeGlob"
    assert canonical_tool_name("Bash") == "CodeShell"
    assert canonical_tool_name("CustomTool", tool_kind="execute") == "CodeShell"
    assert canonical_tool_name("WebSearch") == "WebSearch"

    assert normalize_tool_arguments("CodeRead", {"file_path": "a.py"})["path"] == "a.py"
    assert normalize_tool_arguments("CodeGrep", {"query": "needle"})["pattern"] == "needle"
    assert normalize_tool_arguments("CodeShell", {"cmd": "pytest"})["command"] == "pytest"


@pytest.mark.parametrize(
    ("harness_id", "mode", "expected_flag"),
    [
        ("claude_code", "plan", ("--permission-mode", "plan")),
        ("claude_code", "ask", ("--permission-mode", "acceptEdits")),
        ("claude_code", "auto", ("--dangerously-skip-permissions",)),
        ("codex", "plan", ("-c", 'sandbox_mode="read-only"')),
        ("codex", "ask", ("-c", 'sandbox_mode="workspace-write"')),
        ("codex", "auto", ("-c", 'sandbox_mode="workspace-write"')),
        ("pi", "plan", ("--tools", "read,grep,find,ls")),
    ],
)
def test_launch_specs_approval_modes_and_model_override(
    harness_id: str, mode: CodeApprovalMode, expected_flag: tuple[str, ...]
) -> None:
    desc = config_coding_agents.resolve_code_harness(harness_id)
    assert desc is not None
    spec, _ = build_driver(
        TurnLaunchConfig(
            descriptor=desc,
            binary=f"/bin/{desc.command}",
            prompt="fix tests",
            workspace_root="/tmp/ws",
            approval_mode=mode,
            model_override="custom-model",
            external_session_id="ext-123",
        )
    )
    for token in expected_flag:
        assert token in spec.argv
    assert "custom-model" in spec.argv
    assert "ext-123" in spec.argv


def test_child_environment_scrubs_atlas_secrets_and_sets_home(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", "super-secret-vault-key")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-openai")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret-anthropic")

    env = build_child_environment({"DISABLE_AUTOUPDATER": "1"})

    assert "super-secret-vault-key" not in env.values()
    assert "sk-secret-openai" not in env.values()
    assert "sk-secret-anthropic" not in env.values()
    assert env["HOME"]
    assert env["DISABLE_AUTOUPDATER"] == "1"
    assert str(Path("~/.local/bin").expanduser()) in env["PATH"].split(os.pathsep)


def _claude_events(*, resumed: bool) -> list[dict[str, Any]]:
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


async def test_claude_code_e2e_streaming_tools_resume_and_history(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    argv_log = tmp_path / "claude_argv.jsonl"
    fresh_json = json.dumps(_claude_events(resumed=False))
    resumed_json = json.dumps(_claude_events(resumed=True))
    cli = _write_mock_cli(
        tmp_path / "mock-claude",
        "\n".join(
            [
                "import json, os, sys",
                f"log = {str(argv_log)!r}",
                'rec = {"argv": sys.argv[1:], "vault": os.environ.get("ATLAS_VAULT_KEY")}',
                'with open(log, "a", encoding="utf-8") as fh:',
                '    fh.write(json.dumps(rec) + "\\n")',
                f"fresh = json.loads({fresh_json!r})",
                f"resumed = json.loads({resumed_json!r})",
                'for ev in (resumed if "--resume" in sys.argv else fresh):',
                "    print(json.dumps(ev), flush=True)",
            ]
        ),
    )
    monkeypatch.setenv("ATLAS_VAULT_KEY", "never-leak-this")
    _patch_binary(monkeypatch, "claude", cli)

    with closing(connect()) as conn:
        _setup_session(
            conn,
            "s-claude",
            repo,
            harness="claude_code",
            approval_mode="auto",
            model_override="sonnet",
        )
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)

        turn1 = await _collect(agent, "s-claude", "Update greeting")

        thoughts = [e.text for e in turn1 if isinstance(e, Thinking)]
        starts = [e for e in turn1 if isinstance(e, ToolStart)]
        completes = [e for e in turn1 if isinstance(e, ToolComplete)]
        deltas = "".join(e.text for e in turn1 if isinstance(e, MessageDelta))
        final = next(e for e in turn1 if isinstance(e, MessageComplete))

        assert thoughts == ["Checking app.py"]
        assert [s.name for s in starts] == ["CodeRead", "CodeEdit", "CodeShell"]
        assert [c.name for c in completes] == ["CodeRead", "CodeEdit", "CodeShell"]
        assert all(c.ok for c in completes)
        for comp in completes:
            assert code_detail(comp.detail) is not None, f"Invalid detail: {comp.detail}"
        assert deltas == "Fixed app.py."
        assert final.status == "complete"
        assert final.text == "Fixed app.py."

        assert _program_session(conn, "s-claude") == "claude-sess-42"
        assert len(code_checkpoints.list_for_session(conn, "s-claude")) == 1

        stored = display_history(conn, "s-claude")
        reloaded = history_messages(stored)
        assert len(reloaded) == 2
        assert reloaded[1].text == "Fixed app.py."
        tool_parts = [p for p in reloaded[1].parts if p.kind == "tool"]
        assert [p.name for p in tool_parts] == ["CodeRead", "CodeEdit", "CodeShell"]
        assert all(p.detail is not None for p in tool_parts)

        turn2 = await _collect(agent, "s-claude", "Follow up")
        assert next(e for e in turn2 if isinstance(e, MessageComplete)).text == "Resumed app.py."
        await agent.aclose()

    logged = [json.loads(line) for line in argv_log.read_text(encoding="utf-8").splitlines()]
    assert len(logged) == 2
    assert logged[0]["vault"] is None
    assert "--dangerously-skip-permissions" in logged[0]["argv"]
    assert "--model" in logged[0]["argv"] and "sonnet" in logged[0]["argv"]
    assert "--resume" not in logged[0]["argv"]
    assert "--resume" in logged[1]["argv"] and "claude-sess-42" in logged[1]["argv"]


def _codex_events() -> list[dict[str, Any]]:
    diff = "--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-old\n+new"
    return [
        {"type": "thread.started", "thread_id": "thr-99"},
        {"type": "item.completed", "item": {"id": "r1", "type": "reasoning", "text": "Inspect"}},
        {
            "type": "item.started",
            "item": {
                "id": "c1",
                "type": "command_execution",
                "command": "pytest",
                "aggregated_output": "collecting\n",
            },
        },
        {
            "type": "item.updated",
            "item": {
                "id": "c1",
                "type": "command_execution",
                "command": "pytest",
                "aggregated_output": "collecting\n2 passed\n",
            },
        },
        {
            "type": "item.completed",
            "item": {
                "id": "c1",
                "type": "command_execution",
                "command": "pytest",
                "aggregated_output": "collecting\n2 passed\n",
                "exit_code": 0,
                "status": "completed",
            },
        },
        {
            "type": "item.completed",
            "item": {
                "id": "f1",
                "type": "file_change",
                "changes": [{"path": "app.py", "kind": "update"}],
                "diff": diff,
                "status": "completed",
            },
        },
        {
            "type": "item.completed",
            "item": {"id": "m1", "type": "agent_message", "text": "Codex done."},
        },
        {"type": "turn.completed"},
    ]


async def test_codex_e2e_shell_streaming_file_change_and_resume(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    argv_log = tmp_path / "codex_argv.jsonl"
    payload = json.dumps(_codex_events())
    cli = _write_mock_cli(
        tmp_path / "mock-codex",
        "\n".join(
            [
                "import json, sys",
                f'with open({str(argv_log)!r}, "a", encoding="utf-8") as fh:',
                '    fh.write(json.dumps(sys.argv[1:]) + "\\n")',
                f"for ln in json.loads({payload!r}):",
                "    print(json.dumps(ln), flush=True)",
            ]
        ),
    )
    _patch_binary(monkeypatch, "codex", cli)

    with closing(connect()) as conn:
        _setup_session(
            conn, "s-codex", repo, harness="codex", approval_mode="ask", model_override="o3"
        )
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)

        events = await _collect(agent, "s-codex", "Run tests")
        output_deltas = [e.chunk for e in events if isinstance(e, ToolOutputDelta)]
        completes = [e for e in events if isinstance(e, ToolComplete)]
        final = next(e for e in events if isinstance(e, MessageComplete))

        assert output_deltas == ["collecting\n", "2 passed\n"]
        assert [c.name for c in completes] == ["CodeShell", "CodeEdit"]
        assert code_detail(completes[0].detail) is not None
        assert code_detail(completes[1].detail) is not None
        assert completes[1].detail is not None and completes[1].detail["added"] == 1
        assert final.status == "complete" and final.text == "Codex done."
        assert _program_session(conn, "s-codex") == "thr-99"

        await _collect(agent, "s-codex", "Second turn")
        await agent.aclose()

    logged = [json.loads(ln) for ln in argv_log.read_text(encoding="utf-8").splitlines()]
    assert logged[0][:3] == ["exec", "--json", "-C"]
    assert logged[1][:4] == ["exec", "resume", "thr-99", "--json"]
    assert "-m" in logged[0] and "o3" in logged[0]


async def test_pi_e2e_streaming_and_plan_mode(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    argv_log = tmp_path / "pi_argv.jsonl"
    payload = json.dumps(
        [
            {"type": "session", "id": "pi-sess-7"},
            {
                "type": "message_update",
                "assistantMessageEvent": {"type": "thinking_delta", "delta": "Searching repo"},
            },
            {
                "type": "tool_execution_start",
                "toolCallId": "p1",
                "toolName": "grep",
                "args": {"query": "print"},
            },
            {
                "type": "tool_execution_update",
                "toolCallId": "p1",
                "partialResult": "app.py:1:print('hi')",
            },
            {
                "type": "tool_execution_end",
                "toolCallId": "p1",
                "toolName": "grep",
                "isError": False,
                "result": "app.py:1:print('hi')\napp.py:2:print('ok')",
            },
            {
                "type": "tool_execution_start",
                "toolCallId": "p2",
                "toolName": "write",
                "args": {"path": "notes.txt", "content": "hello\nworld"},
            },
            {
                "type": "tool_execution_end",
                "toolCallId": "p2",
                "toolName": "write",
                "isError": False,
                "result": "ok",
            },
            {
                "type": "message_update",
                "assistantMessageEvent": {"type": "text_delta", "delta": "Pi finished."},
            },
            {"type": "agent_end"},
        ]
    )
    cli = _write_mock_cli(
        tmp_path / "mock-pi",
        "\n".join(
            [
                "import json, sys",
                "first = json.loads(sys.stdin.readline())",
                f'with open({str(argv_log)!r}, "a", encoding="utf-8") as fh:',
                '    fh.write(json.dumps({"argv": sys.argv[1:], "stdin": first}) + "\\n")',
                f"for ln in json.loads({payload!r}):",
                "    print(json.dumps(ln), flush=True)",
            ]
        ),
    )
    _patch_binary(monkeypatch, "pi", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-pi", repo, harness="pi", approval_mode="plan")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)

        long_prompt = "Search for prints\n" + ("x" * 200_000)
        events = await _collect(agent, "s-pi", long_prompt)
        completes = [e for e in events if isinstance(e, ToolComplete)]
        deltas = [e for e in events if isinstance(e, ToolOutputDelta)]
        final = next(e for e in events if isinstance(e, MessageComplete))

        assert [c.name for c in completes] == ["CodeGrep", "CodeWrite"]
        assert completes[0].detail == {"kind": "search", "match_count": 2}
        assert code_detail(completes[0].detail) is not None
        assert code_detail(completes[1].detail) is not None
        assert len(deltas) == 1
        assert final.status == "complete" and final.text == "Pi finished."
        assert _program_session(conn, "s-pi") == "pi-sess-7"
        await agent.aclose()

    logged = json.loads(argv_log.read_text(encoding="utf-8").splitlines()[0])
    assert "--mode" in logged["argv"] and "rpc" in logged["argv"]
    assert "--tools" in logged["argv"] and "read,grep,find,ls" in logged["argv"]
    assert "-p" not in logged["argv"]
    assert not any(len(arg) > 1024 for arg in logged["argv"])
    assert logged["stdin"]["type"] == "prompt"
    assert logged["stdin"]["message"] == long_prompt


def _acp_mock_script(perm_log: Path) -> str:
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


async def test_acp_opencode_e2e_permissions_and_resume(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import asyncio

    from atlas.store import approvals

    repo = tmp_path / "repo"
    _init_git_repo(repo)
    perm_log = tmp_path / "acp_perms.jsonl"
    cli = _write_mock_cli(tmp_path / "mock-opencode", _acp_mock_script(perm_log))
    _patch_binary(monkeypatch, "opencode", cli)

    with closing(connect()) as conn:
        _setup_session(
            conn,
            "s-acp",
            repo,
            harness="acp:opencode",
            approval_mode="ask",
            model_override="openrouter/kimi",
        )
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)

        async def _deny_first_card() -> None:
            for _ in range(100):
                cards = [
                    c for c in approvals.cards_of_session(conn, "s-acp") if c.status == "pending"
                ]
                if cards:
                    approvals.dismiss(conn, cards[0].id, now=NOW.timestamp(), by="pressed")
                    return
                await asyncio.sleep(0.02)
            raise AssertionError("Expected pending ACP approval card in ask mode")

        decider = asyncio.create_task(_deny_first_card())
        turn1 = await _collect(agent, "s-acp", "Check repo")
        await decider
        assert [e.text for e in turn1 if isinstance(e, Thinking)] == ["Planning"]
        assert [e.chunk for e in turn1 if isinstance(e, ToolOutputDelta)] == ["hi\n"]
        completes = [e for e in turn1 if isinstance(e, ToolComplete)]
        assert len(completes) == 1 and completes[0].name == "CodeShell"
        assert code_detail(completes[0].detail) is not None
        assert next(e for e in turn1 if isinstance(e, MessageComplete)).text == "OpenCode reply."
        assert _program_session(conn, "s-acp") == "acp-sess-1"

        code_sessions.set_approval_mode(conn, "s-acp", "auto", now=NOW.timestamp())
        await _collect(agent, "s-acp", "Run automatically")

        code_sessions.set_approval_mode(conn, "s-acp", "plan", now=NOW.timestamp())
        await _collect(agent, "s-acp", "Plan only")
        await agent.aclose()

    records = [json.loads(ln) for ln in perm_log.read_text(encoding="utf-8").splitlines()]
    session_calls = [r for r in records if "session_method" in r]
    assert session_calls[0]["session_method"] == "session/new"
    assert session_calls[1]["session_method"] == "session/load"
    assert session_calls[1]["params"]["sessionId"] == "acp-sess-1"
    models = [r["model"] for r in records if "model" in r]
    assert models == ["openrouter/kimi", "openrouter/kimi", "openrouter/kimi"]
    perms = [r for r in records if "read_perm" in r]
    assert perms[0]["read_perm"]["optionId"] == "allow-1"
    assert perms[0]["exec_perm"]["optionId"] == "deny-2"
    assert perms[1]["read_perm"]["optionId"] == "allow-1"
    assert perms[1]["exec_perm"]["optionId"] == "allow-2"
    assert perms[2]["read_perm"]["optionId"] == "deny-1"
    assert perms[2]["exec_perm"]["optionId"] == "deny-2"


async def test_acp_interactive_approval_allow_once_always_and_cancel(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import asyncio

    from atlas.store import approvals, auto_review_blocks

    repo = tmp_path / "repo"
    _init_git_repo(repo)
    perm_log = tmp_path / "acp_interactive.jsonl"
    cli = _write_mock_cli(tmp_path / "mock-agy", _acp_mock_script(perm_log))
    _patch_binary(monkeypatch, "agy", cli)

    requested_cards: list[str] = []

    class _FakeCardDesk:
        async def apply(self, proposal: Any, output: str, context: Any) -> str:
            return output

        def request_card(self, card_id: str) -> None:
            requested_cards.append(card_id)

        def publish_card(self, card_id: str) -> None:
            pass

    desc = config_coding_agents.resolve_code_harness("antigravity")
    assert desc is not None
    _, parser = build_driver(
        TurnLaunchConfig(
            descriptor=desc,
            binary="/bin/agy",
            prompt="hi",
            workspace_root=str(repo),
            approval_mode="ask",
        )
    )
    req_line = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": "p9",
            "method": "session/request_permission",
            "params": {
                "toolCall": {
                    "toolCallId": "tc-9",
                    "kind": "execute",
                    "title": "Bash",
                    "rawInput": {"command": "pytest"},
                },
                "options": [
                    {"optionId": "allow-1", "kind": "allow_once", "name": "Allow once"},
                    {"optionId": "always-1", "kind": "allow_always", "name": "Always"},
                    {"optionId": "deny-1", "kind": "reject_once", "name": "Deny"},
                ],
            },
        }
    )
    parsed = parser.feed_line(req_line)
    assert parsed is not None and len(parsed) == 1
    assert isinstance(parsed[0], PermissionRequestEvent)
    assert parsed[0].tool_name == "CodeShell"
    assert parsed[0].arguments["command"] == "pytest"
    assert acp_permission_response(
        "p9",
        (
            AcpPermissionOption("allow-1", "allow_once"),
            AcpPermissionOption("always-1", "allow_always"),
            AcpPermissionOption("deny-1", "reject_once"),
        ),
        "allow_always",
    )["result"]["outcome"] == {"outcome": "selected", "optionId": "always-1"}
    assert acp_permission_response("p9", (), "cancelled")["result"]["outcome"] == {
        "outcome": "cancelled"
    }

    with closing(connect()) as conn:
        _setup_session(conn, "s-agy", repo, harness="antigravity", approval_mode="ask")
        agent = Agent(
            conn,
            None,
            language_model=_model_config(),
            profile="test",
            clock=lambda: NOW,
            card_desk=_FakeCardDesk(),
        )

        async def _approve_next(*, always: bool) -> str:
            from atlas.api.card_views import card_viewed

            for _ in range(100):
                pending = [
                    c for c in approvals.cards_of_session(conn, "s-agy") if c.status == "pending"
                ]
                if pending:
                    card = pending[0]
                    view = card_viewed(conn, card, now=NOW.timestamp())
                    assert view.id == card.id
                    if always:
                        auto_review_blocks.decided(
                            conn, card.id, "always_allowed", now=NOW.timestamp()
                        )
                    else:
                        auto_review_blocks.decided(
                            conn, card.id, "allowed_once", now=NOW.timestamp()
                        )
                    approvals.start_sending(conn, card.id, card.payload, now=NOW.timestamp())
                    return card.id
                await asyncio.sleep(0.02)
            raise AssertionError("Timed out waiting for pending ACP approval card")

        t1_decider = asyncio.create_task(_approve_next(always=False))
        turn1 = await _collect(agent, "s-agy", "Run command once")
        card1_id = await t1_decider
        assert next(e for e in turn1 if isinstance(e, MessageComplete)).status == "complete"
        assert card1_id in requested_cards

        t2_decider = asyncio.create_task(_approve_next(always=True))
        turn2 = await _collect(agent, "s-agy", "Always allow command")
        card2_id = await t2_decider
        assert next(e for e in turn2 if isinstance(e, MessageComplete)).status == "complete"
        assert card2_id in requested_cards

        # Third turn should reuse the session grant without creating another pending card.
        before_count = len(requested_cards)
        turn3 = await _collect(agent, "s-agy", "Run again with session grant")
        assert next(e for e in turn3 if isinstance(e, MessageComplete)).status == "complete"
        assert len(requested_cards) == before_count
        await agent.aclose()

    records = [json.loads(ln) for ln in perm_log.read_text(encoding="utf-8").splitlines()]
    perms = [r for r in records if "exec_perm" in r]
    assert perms[0]["exec_perm"]["optionId"] == "allow-2"
    assert perms[1]["exec_perm"]["optionId"] == "always-2"
    assert perms[2]["exec_perm"]["optionId"] == "always-2"


async def test_acp_approval_stop_and_timeout_cleanup(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import asyncio

    from atlas.store import approvals

    repo = tmp_path / "repo"
    _init_git_repo(repo)
    perm_log = tmp_path / "acp_timeout.jsonl"
    cli = _write_mock_cli(tmp_path / "mock-agy-wait", _acp_mock_script(perm_log))
    _patch_binary(monkeypatch, "agy", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-agy-stop", repo, harness="antigravity", approval_mode="ask")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        run = agent.run(
            "s-agy-stop", "Wait then stop", trigger="chat", toolset="code", surface="code"
        )

        async def _stop_once_card_appears() -> str:
            for _ in range(100):
                pending = [
                    c
                    for c in approvals.cards_of_session(conn, "s-agy-stop")
                    if c.status == "pending"
                ]
                if pending:
                    run.control.stop()
                    return pending[0].id
                await asyncio.sleep(0.02)
            raise AssertionError("Expected pending card before stop")

        stopper = asyncio.create_task(_stop_once_card_appears())
        events = [ev async for ev in run.events]
        card_id = await stopper
        final = next(e for e in events if isinstance(e, MessageComplete))
        assert final.status == "interrupted"
        card = approvals.find_card(conn, card_id)
        assert card is not None and card.status == "dismissed"

        _setup_session(conn, "s-agy-timeout", repo, harness="antigravity", approval_mode="ask")
        task = agent.admit(
            "s-agy-timeout",
            "Timeout check",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        bound = code_sessions.get(conn, "s-agy-timeout")
        assert bound is not None
        timeout_events = [
            ev
            async for ev in stream_external_turn(
                conn,
                bound,
                task,
                RunControl(),
                clock=lambda: NOW,
                approval_timeout_s=0.1,
            )
        ]
        assert isinstance(timeout_events[-1], MessageComplete)
        assert timeout_events[-1].status == "complete"
        cards = approvals.cards_of_session(conn, "s-agy-timeout")
        assert len(cards) == 1 and cards[0].status == "dismissed"
        await agent.aclose()

    records = [json.loads(ln) for ln in perm_log.read_text(encoding="utf-8").splitlines()]
    perms = [r for r in records if "exec_perm" in r]
    assert perms[-1]["exec_perm"] == {"outcome": "cancelled"}


async def test_stop_interrupts_acp_and_sends_session_cancel(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    cancel_flag = tmp_path / "cancelled.txt"
    cli = _write_mock_cli(
        tmp_path / "mock-opencode-slow",
        "\n".join(
            [
                "import json, sys",
                "def send(obj): print(json.dumps(obj), flush=True)",
                "def res(rid, val): send({'jsonrpc': '2.0', 'id': rid, 'result': val})",
                "for raw in sys.stdin:",
                "    msg = json.loads(raw)",
                '    method, req_id = msg.get("method"), msg.get("id")',
                '    if method == "initialize":',
                '        res(req_id, {"protocolVersion": 1, "agentCapabilities": {}})',
                '    elif method == "session/new":',
                '        res(req_id, {"sessionId": "acp-slow"})',
                '    elif method == "session/prompt":',
                '        u = {"sessionUpdate": "agent_message_chunk",',
                '             "content": {"type": "text", "text": "Partial"}}',
                '        send({"jsonrpc": "2.0", "method": "session/update",',
                '              "params": {"update": u}})',
                '    elif method == "session/cancel":',
                f'        with open({str(cancel_flag)!r}, "w", encoding="utf-8") as fh:',
                '            fh.write(msg["params"]["sessionId"])',
                "        break",
            ]
        ),
    )
    _patch_binary(monkeypatch, "opencode", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-stop", repo, harness="acp:opencode")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        run = agent.run("s-stop", "Do slow task", trigger="chat", toolset="code", surface="code")
        seen: list[RunEvent] = []
        async for event in run.events:
            seen.append(event)
            if isinstance(event, MessageDelta):
                run.control.stop()

        final = next(e for e in seen if isinstance(e, MessageComplete))
        assert final.status == "interrupted"
        assert final.text == "Partial"
        assert cancel_flag.read_text(encoding="utf-8") == "acp-slow"
        history = display_history(conn, "s-stop")
        assert history[-1].role == "assistant"
        assert history[-1].content == "Partial"
        assert history[-1].display_metadata.interrupted is True
        await agent.aclose()


async def test_missing_binary_remote_device_and_direct_stream_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    _patch_binary(monkeypatch, None, None)

    with closing(connect()) as conn:
        _setup_session(conn, "s-missing", repo, harness="claude_code")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        missing_events = await _collect(agent, "s-missing", "hello")
        missing_final = next(e for e in missing_events if isinstance(e, MessageComplete))
        assert missing_final.status == "error"
        assert missing_final.error is not None
        assert "Claude Code" in missing_final.error and "claude" in missing_final.error

        _setup_session(conn, "s-remote", repo, harness="codex", device_id="remote-mac-1")
        remote_events = await _collect(agent, "s-remote", "hello")
        remote_final = next(e for e in remote_events if isinstance(e, MessageComplete))
        assert remote_final.status == "error"
        assert remote_final.error is not None and "device" in remote_final.error.lower()

        task = tasks.latest_top_level(conn, "s-remote")
        assert task is not None
        bound = external_session_for(conn, task)
        assert bound is not None
        direct_events = [
            ev
            async for ev in stream_external_turn(conn, bound, task, RunControl(), clock=lambda: NOW)
        ]
        assert isinstance(direct_events[-1], MessageComplete)
        assert direct_events[-1].status == "error"
        await agent.aclose()


async def test_nonzero_exit_surfaces_stderr_and_stored_detail_roundtrips(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    cli = _write_mock_cli(
        tmp_path / "mock-fail",
        "\n".join(
            [
                "import sys",
                'print("Error: the config file is broken", file=sys.stderr, flush=True)',
                "sys.exit(2)",
            ]
        ),
    )
    _patch_binary(monkeypatch, "codex", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-fail", repo, harness="codex")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        events = await _collect(agent, "s-fail", "hello")
        final = next(e for e in events if isinstance(e, MessageComplete))
        assert final.status == "error"
        assert final.error is not None and "the config file is broken" in final.error
        await agent.aclose()

    extracted = extract_code_detail(
        "CodeShell", json.dumps({"output": "ok", "exit_code": 0, "sandboxed": False})
    )
    assert extracted is not None and code_detail(extracted) is not None


async def test_acp_forwards_connected_custom_mcp_servers_and_respects_capabilities(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from atlas import paths
    from atlas.integrations.tokens import Tokens, save_tokens, write_private
    from atlas.store import custom_mcp

    servers = (
        AcpMcpServer(
            name="Local FS",
            transport="stdio",
            command="/usr/bin/mcp-fs",
            args=("--stdio",),
            env=(("API_KEY", "secret-1"),),
        ),
        AcpMcpServer(
            name="Linear",
            transport="http",
            url="https://mcp.linear.app/mcp",
            headers=(("Authorization", "Bearer lin-tok"),),
        ),
        AcpMcpServer(
            name="Docs SSE",
            transport="sse",
            url="https://docs.example.com/sse",
            headers=(("Authorization", "Bearer sse-tok"),),
        ),
    )
    stdio_only = acp_mcp_servers_payload(servers, {})
    assert len(stdio_only) == 1
    assert stdio_only[0] == {
        "name": "Local FS",
        "command": "/usr/bin/mcp-fs",
        "args": ["--stdio"],
        "env": [{"name": "API_KEY", "value": "secret-1"}],
    }
    full = acp_mcp_servers_payload(servers, {"mcpCapabilities": {"http": True, "sse": True}})
    assert len(full) == 3
    assert full[1] == {
        "type": "http",
        "name": "Linear",
        "url": "https://mcp.linear.app/mcp",
        "headers": [{"name": "Authorization", "value": "Bearer lin-tok"}],
    }
    assert full[2]["type"] == "sse"

    repo = tmp_path / "repo"
    _init_git_repo(repo)
    perm_log = tmp_path / "acp_mcp.jsonl"
    cli = _write_mock_cli(tmp_path / "mock-agy-mcp", _acp_mock_script(perm_log))
    _patch_binary(monkeypatch, "agy", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-acp-mcp", repo, harness="antigravity", approval_mode="auto")
        stdio_saved = custom_mcp.save(
            conn,
            name="Chrome MCP",
            url="",
            auth="anonymous",
            tools=[],
            now=NOW.timestamp(),
            transport="stdio",
            command="/usr/local/bin/chrome-mcp",
            args=("--headless",),
            env_keys=("CHROME_TOKEN",),
        )
        write_private(
            paths.credentials_dir() / f"{stdio_saved.credential_id}.json",
            {"secrets": {"CHROME_TOKEN": "chrome-secret"}},
        )
        http_saved = custom_mcp.save(
            conn,
            name="Linear MCP",
            url="https://mcp.linear.app/mcp",
            auth="bearer",
            tools=[],
            now=NOW.timestamp(),
            transport="http",
        )
        save_tokens(
            http_saved.credential_id,
            Tokens(
                access_token="lin-bearer-99",
                refresh_token="",
                expires_at=None,
                scopes=(),
            ),
        )

        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        events = await _collect(agent, "s-acp-mcp", "Use MCP")
        assert next(e for e in events if isinstance(e, MessageComplete)).status == "complete"
        await agent.aclose()

    records = [json.loads(ln) for ln in perm_log.read_text(encoding="utf-8").splitlines()]
    sess_new = next(r for r in records if r.get("session_method") == "session/new")
    sent_servers = sess_new["params"]["mcpServers"]
    by_name = {srv["name"]: srv for srv in sent_servers}
    assert set(by_name) == {"Chrome MCP", "Linear MCP"}
    assert by_name["Chrome MCP"]["command"] == "/usr/local/bin/chrome-mcp"
    assert by_name["Chrome MCP"]["args"] == ["--headless"]
    assert by_name["Chrome MCP"]["env"] == [{"name": "CHROME_TOKEN", "value": "chrome-secret"}]
    assert by_name["Linear MCP"] == {
        "type": "http",
        "name": "Linear MCP",
        "url": "https://mcp.linear.app/mcp",
        "headers": [{"name": "Authorization", "value": "Bearer lin-bearer-99"}],
    }


async def test_pi_rpc_cancel_sends_abort(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    abort_flag = tmp_path / "pi_abort.txt"
    cli = _write_mock_cli(
        tmp_path / "mock-pi-slow",
        "\n".join(
            [
                "import json, sys",
                "for raw in sys.stdin:",
                "    msg = json.loads(raw)",
                '    if msg.get("type") == "prompt":',
                '        print(json.dumps({"type": "message_update", "assistantMessageEvent":',
                '              {"type": "text_delta", "delta": "Working..."}}), flush=True)',
                '    elif msg.get("type") == "abort":',
                f'        with open({str(abort_flag)!r}, "w", encoding="utf-8") as fh:',
                '            fh.write("aborted")',
                "        break",
            ]
        ),
    )
    _patch_binary(monkeypatch, "pi", cli)

    with closing(connect()) as conn:
        _setup_session(conn, "s-pi-stop", repo, harness="pi")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        run = agent.run("s-pi-stop", "Do long work", trigger="chat", toolset="code", surface="code")
        seen: list[RunEvent] = []
        async for event in run.events:
            seen.append(event)
            if isinstance(event, MessageDelta):
                run.control.stop()
        final = next(e for e in seen if isinstance(e, MessageComplete))
        assert final.status == "interrupted"
        assert abort_flag.read_text(encoding="utf-8") == "aborted"
        await agent.aclose()


async def test_remote_node_external_harness_streaming_resume_approval_and_stop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import asyncio

    from atlas.devices.devices import Devices
    from atlas.node.handlers import NodeDispatcher
    from atlas.store import approvals

    repo = tmp_path / "remote-repo"
    _init_git_repo(repo)
    claude_log = tmp_path / "remote_claude.jsonl"
    fresh_json = json.dumps(_claude_events(resumed=False))
    resumed_json = json.dumps(_claude_events(resumed=True))
    claude_cli = _write_mock_cli(
        tmp_path / "mock-remote-claude",
        "\n".join(
            [
                "import json, sys",
                f'with open({str(claude_log)!r}, "a", encoding="utf-8") as fh:',
                '    fh.write(json.dumps(sys.argv[1:]) + "\\n")',
                f"fresh = json.loads({fresh_json!r})",
                f"resumed = json.loads({resumed_json!r})",
                'for ev in (resumed if "--resume" in sys.argv else fresh):',
                "    print(json.dumps(ev), flush=True)",
            ]
        ),
    )
    acp_log = tmp_path / "remote_acp.jsonl"
    acp_cli = _write_mock_cli(tmp_path / "mock-remote-agy", _acp_mock_script(acp_log))
    bins = {"claude": claude_cli, "agy": acp_cli}

    def _find_remote(cmd: str) -> Path | None:
        return bins.get(cmd)

    monkeypatch.setattr(config_coding_agents, "find_code_harness_binary", _find_remote)

    dispatcher = NodeDispatcher(root=tmp_path)

    class _DirectNodeLine:
        async def ask(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
            return await dispatcher.dispatch(method, params)

    with closing(connect()) as conn:
        devices = Devices(conn, clock=lambda: NOW)
        devices.attach(
            "ssh-node-1",
            name="GPU Box",
            platform="linux",
            connectors=("mac_commands",),
            line=_DirectNodeLine(),
            kind="node",
        )
        _setup_session(
            conn,
            "s-remote-claude",
            repo,
            harness="claude_code",
            approval_mode="auto",
            device_id="ssh-node-1",
        )
        _setup_session(
            conn,
            "s-remote-agy",
            repo,
            harness="antigravity",
            approval_mode="ask",
            device_id="ssh-node-1",
        )
        agent = Agent(
            conn,
            None,
            language_model=_model_config(),
            profile="test",
            clock=lambda: NOW,
            devices=devices,
        )

        # 1. Remote Claude Code turn 1 + turn 2 (resumed session ID persisted across remote turns).
        turn1 = await _collect(agent, "s-remote-claude", "Fix app.py on remote")
        final1 = next(e for e in turn1 if isinstance(e, MessageComplete))
        assert final1.status == "complete"
        assert final1.text == "Fixed app.py."
        assert _program_session(conn, "s-remote-claude") == "claude-sess-42"

        turn2 = await _collect(agent, "s-remote-claude", "Follow up on remote")
        final2 = next(e for e in turn2 if isinstance(e, MessageComplete))
        assert final2.status == "complete"
        assert final2.text == "Resumed app.py."

        # 2. Remote Antigravity ACP with interactive approval bridged over code.external_stdin.
        async def _approve_remote_card() -> None:
            for _ in range(100):
                pending = [
                    c
                    for c in approvals.cards_of_session(conn, "s-remote-agy")
                    if c.status == "pending"
                ]
                if pending:
                    approvals.start_sending(
                        conn, pending[0].id, pending[0].payload, now=NOW.timestamp()
                    )
                    return
                await asyncio.sleep(0.02)
            raise AssertionError("Expected pending approval card for remote ACP session")

        decider = asyncio.create_task(_approve_remote_card())
        acp_events = await _collect(agent, "s-remote-agy", "Run command on remote")
        await decider
        acp_final = next(e for e in acp_events if isinstance(e, MessageComplete))
        assert acp_final.status == "complete"
        assert acp_final.text == "OpenCode reply."
        assert _program_session(conn, "s-remote-agy") == "acp-sess-1"
        await agent.aclose()
        await dispatcher.close_all()

    claude_argvs = [json.loads(ln) for ln in claude_log.read_text(encoding="utf-8").splitlines()]
    assert "--resume" not in claude_argvs[0]
    assert "--resume" in claude_argvs[1] and "claude-sess-42" in claude_argvs[1]
    acp_records = [json.loads(ln) for ln in acp_log.read_text(encoding="utf-8").splitlines()]
    acp_perms = [r for r in acp_records if "exec_perm" in r]
    assert acp_perms[0]["exec_perm"]["optionId"] == "allow-2"
