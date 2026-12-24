"""Unit and real-subprocess end-to-end tests for external Atlas Code harnesses."""

from __future__ import annotations

import json
import os
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas import config_coding_agents
from atlas.api.history import code_detail, history_messages
from atlas.harness.agent import Agent
from atlas.harness.code_external_drivers import (
    TurnLaunchConfig,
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
from atlas.store import code_checkpoints, code_sessions, tasks
from atlas.store.code_sessions import CodeApprovalMode
from atlas.store.db import connect
from atlas.store.sessions import display_history
from tests.harness.external_harness_helpers import (
    NOW,
)
from tests.harness.external_harness_helpers import (
    acp_mock_script as _acp_mock_script,
)
from tests.harness.external_harness_helpers import (
    claude_events as _claude_events,
)
from tests.harness.external_harness_helpers import (
    collect_events as _collect,
)
from tests.harness.external_harness_helpers import (
    init_git_repo as _init_git_repo,
)
from tests.harness.external_harness_helpers import (
    model_config as _model_config,
)
from tests.harness.external_harness_helpers import (
    patch_binary as _patch_binary,
)
from tests.harness.external_harness_helpers import (
    program_session as _program_session,
)
from tests.harness.external_harness_helpers import (
    setup_session as _setup_session,
)
from tests.harness.external_harness_helpers import (
    write_mock_cli as _write_mock_cli,
)

pytestmark = pytest.mark.anyio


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
    assert env["USER"]
    assert env["LOGNAME"]
    assert env["DISABLE_AUTOUPDATER"] == "1"
    assert str(Path("~/.local/bin").expanduser()) in env["PATH"].split(os.pathsep)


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
            from tests.waits import HANG_GUARD

            deadline = time.monotonic() + HANG_GUARD
            while time.monotonic() < deadline:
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
        direct = [
            e
            async for e in stream_external_turn(conn, bound, task, RunControl(), clock=lambda: NOW)
        ]
        assert isinstance(direct[-1], MessageComplete) and direct[-1].status == "error"
        await agent.aclose()


async def test_nonzero_exit_surfaces_stderr_and_stored_detail_roundtrips(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    script = (
        'import sys\nprint("Error: the config file is broken", file=sys.stderr, flush=True)\n'
        "sys.exit(2)"
    )
    _patch_binary(monkeypatch, "codex", _write_mock_cli(tmp_path / "mock-fail", script))

    with closing(connect()) as conn:
        _setup_session(conn, "s-fail", repo, harness="codex")
        agent = Agent(conn, None, language_model=_model_config(), profile="test", clock=lambda: NOW)
        final = next(
            e for e in await _collect(agent, "s-fail", "hello") if isinstance(e, MessageComplete)
        )
        assert final.status == "error"
        assert final.error is not None and "the config file is broken" in final.error
        await agent.aclose()

    extracted = extract_code_detail(
        "CodeShell", json.dumps({"output": "ok", "exit_code": 0, "sandboxed": False})
    )
    assert extracted is not None and code_detail(extracted) is not None
