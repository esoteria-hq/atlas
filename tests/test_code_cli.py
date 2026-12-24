"""Tests for the interactive terminal CLI (`atlas code`): target resolution, slash commands,
live streaming events, inline approvals, and headless `-p` / `--json` mode."""

from __future__ import annotations

import argparse
import asyncio
import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from atlas.code_cli.client import JsonObject, SessionEvent, resolve_target, ws_url
from atlas.code_cli.command import add_command
from atlas.code_cli.render import TerminalRenderer
from atlas.code_cli.runner import (
    CliOptions,
    TurnIO,
    open_or_resume_session,
    run_repl,
    run_turn,
)
from atlas.code_cli.slash import (
    SHIP_WORKFLOW_PROMPT,
    SlashContext,
    SubmitPrompt,
    handle_slash,
)
from atlas.connect_command import code as encode_code

pytestmark = pytest.mark.anyio


class _FakeWsClient:
    """In-memory stub implementing the exact `AtlasWsClient` contract."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, JsonObject]] = []
        self.events: asyncio.Queue[SessionEvent | None] = asyncio.Queue()
        self.responses: dict[str, JsonObject | Callable[[JsonObject], JsonObject]] = {}

    async def call(
        self,
        method: str,
        params: JsonObject | None = None,
        *,
        keyed: bool = False,
        wait_seconds: float = 120.0,
    ) -> JsonObject:
        del keyed, wait_seconds
        body = dict(params or {})
        self.calls.append((method, body))
        handler = self.responses.get(method)
        if callable(handler):
            return handler(body)
        if isinstance(handler, dict):
            return handler
        return {}

    async def next_event(self) -> SessionEvent | None:
        return await self.events.get()


def test_resolve_target_priority_and_ws_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_CONNECT_CODE", raising=False)
    monkeypatch.delenv("ATLAS_SERVER", raising=False)
    monkeypatch.delenv("ATLAS_TOKEN", raising=False)

    # 1) client.json discovery
    client_file = tmp_path / "client.json"
    client_file.write_text(
        json.dumps({"server_url": "http://127.0.0.1:8700/", "token": "tok-local"}),
        encoding="utf-8",
    )
    resolved = resolve_target(client_json_path=client_file)
    assert resolved.server_url == "http://127.0.0.1:8700"
    assert resolved.token == "tok-local"
    assert ws_url(resolved.server_url) == "ws://127.0.0.1:8700/ws"
    assert ws_url("https://atlas.example.com") == "wss://atlas.example.com/ws"

    # 2) connect code overrides client.json
    code = encode_code("https://remote.example.com:9443", "tok-remote")
    from_code = resolve_target(connect_code=code, client_json_path=client_file)
    assert from_code.server_url == "https://remote.example.com:9443"
    assert from_code.token == "tok-remote"


def test_atlas_code_cli_parser_accepts_interactive_and_headless_flags() -> None:
    parser = argparse.ArgumentParser(prog="atlas")
    sub = parser.add_subparsers(dest="command", required=True)
    add_command(sub)
    args = parser.parse_args(
        [
            "code",
            "-p",
            "Fix bug",
            "--model",
            "gpt-5.4",
            "--advisor",
            "claude-opus-5-5",
            "--approval",
            "auto",
            "--json",
        ]
    )
    assert args.command == "code"
    assert args.print_mode is True
    assert args.prompt == "Fix bug"
    assert args.model == "gpt-5.4"
    assert args.advisor == "claude-opus-5-5"
    assert args.approval_mode == "auto"
    assert args.output_json is True


async def test_slash_commands_switch_model_reviewer_device_and_show_diff() -> None:
    fake: Any = _FakeWsClient()
    session: JsonObject = {
        "session_id": "s-cli-1",
        "workspace_root": "/repo/app",
        "branch": "main",
        "repo": "acme/app",
        "approval_mode": "ask",
        "model_override": None,
        "advisor_model": "auto",
    }
    fake.responses["code_session.models"] = {
        "default_model": "gpt-5.4",
        "default_label": "GPT-5.4",
        "default_source_label": "ChatGPT plan",
        "suggested_advisor_model": "claude-opus-5-5",
        "models": [
            {
                "id": "gpt-5.4",
                "label": "GPT-5.4",
                "family": "openai",
                "source": "subscription_chatgpt",
                "source_label": "ChatGPT plan",
                "is_default": True,
            },
            {
                "id": "claude-opus-5-5",
                "label": "Claude Opus 5.5",
                "family": "claude",
                "source": "subscription_claude",
                "source_label": "Claude plan",
                "is_default": False,
            },
        ],
    }

    def _update(params: JsonObject) -> JsonObject:
        updated = dict(session)
        for key in ("model_override", "advisor_model", "approval_mode", "device_id"):
            if key in params:
                updated[key] = params[key]
        if params.get("clear_advisor_model"):
            updated["advisor_model"] = None
        if params.get("clear_device_id"):
            updated["device_id"] = None
        return {"session": updated}

    fake.responses["code_session.update"] = _update
    fake.responses["code_device.list"] = {
        "devices": [
            {"device_id": None, "name": "This computer", "kind": "local", "online": True},
            {"device_id": "ssh-gpu", "name": "gpu-box", "kind": "ssh", "online": True},
        ],
        "ssh_hosts": [{"alias": "staging-vm", "hostname": "10.0.0.5", "connected": False}],
    }
    fake.responses["code_git.diff"] = {"diff": "@@ -1 +1 @@\n-old\n+new\n"}

    buf = io.StringIO()
    answers = iter(["2", "1"])

    async def _read(_prompt: str) -> str | None:
        return next(answers, "")

    ctx = SlashContext(
        client=fake,
        session=session,
        ui=TerminalRenderer(out=buf, color=False),
        read_line=_read,
    )

    # /model interactive selection (#2 = claude-opus-5-5)
    assert await handle_slash("/model", ctx) == "continue"
    assert ctx.session["model_override"] == "claude-opus-5-5"

    # /reviewer interactive selection sorts cross-family (GPT-5.4) first as #1!
    assert await handle_slash("/reviewer", ctx) == "continue"
    assert ctx.session["advisor_model"] == "gpt-5.4"

    # /device direct switch by name
    assert await handle_slash("/device gpu-box", ctx) == "continue"
    assert ctx.session["device_id"] == "ssh-gpu"

    # /diff renders diff output
    assert await handle_slash("/diff", ctx) == "continue"
    output = buf.getvalue()
    assert "Auto (Fusion) · Claude Opus 5.5" in output
    assert "Fusion · ChatGPT plan" in output
    assert "+new" in output

    # /quit returns quit
    assert await handle_slash("/quit", ctx) == "quit"


def _enqueue_sample_turn(fake: _FakeWsClient, sid: str) -> None:
    events = (
        SessionEvent(
            "tool.start",
            sid,
            1,
            {"tool_call_id": "t1", "name": "CodeEdit", "arguments": {"path": "app.py"}},
        ),
        SessionEvent(
            "tool.complete",
            sid,
            2,
            {
                "tool_call_id": "t1",
                "name": "CodeEdit",
                "ok": True,
                "summary": "Edited app.py",
                "detail": {"kind": "edit", "path": "app.py", "added": 2, "removed": 1},
            },
        ),
        SessionEvent(
            "tool.complete",
            sid,
            3,
            {
                "tool_call_id": "t2",
                "name": "CodeAdvisor",
                "ok": True,
                "summary": "Verified",
                "detail": {
                    "kind": "advisor",
                    "model": "claude-opus-5-5",
                    "effort": "max",
                    "phase": "verify",
                    "advice": "Looks solid.",
                },
            },
        ),
        SessionEvent(
            "approval.request",
            sid,
            4,
            {
                "card": {
                    "approval_id": "apr-1",
                    "revision": 1,
                    "status": "pending",
                    "title": "Run pytest",
                    "body": {"command": "pytest tests/"},
                }
            },
        ),
        SessionEvent("message.delta", sid, 5, {"text": "Fixed and tested."}),
        SessionEvent(
            "message.complete",
            sid,
            6,
            {
                "status": "complete",
                "text": "Fixed and tested.",
                "usage": {"input_tokens": 1200, "cached_tokens": 800, "output_tokens": 150},
            },
        ),
    )
    for event in events:
        fake.events.put_nowait(event)


async def test_run_turn_streams_tools_advisor_and_inline_session_approval() -> None:
    fake: Any = _FakeWsClient()
    sid = "s-cli-turn"

    def _on_submit(_params: JsonObject) -> JsonObject:
        _enqueue_sample_turn(fake, sid)
        return {"status": "streaming", "message_id": 1}

    fake.responses["prompt.submit"] = _on_submit
    buf = io.StringIO()

    async def _approve_for_session(_prompt: str) -> str | None:
        return "s"

    io_hooks = TurnIO(
        ui=TerminalRenderer(out=buf, color=False),
        interactive=True,
        read_line=_approve_for_session,
    )
    outcome = await run_turn(fake, sid, "Fix bug", io_hooks)

    assert outcome.status == "complete"
    assert outcome.text == "Fixed and tested."
    output = buf.getvalue()
    assert "CodeEdit" in output
    assert "CodeAdvisor" in output
    assert "CodeAdvisor (Claude Opus 5.5 · verify · max)" in output
    assert "Looks solid." in output
    assert "Allowed for session" in output

    methods = [m for m, _ in fake.calls]
    assert "code_session.grant" in methods
    assert "approval.decide" in methods
    grant_params = dict(fake.calls)["code_session.grant"]
    assert grant_params == {"session_id": sid, "scope": "shell_prefix", "pattern": "pytest"}
    decide_params = dict(fake.calls)["approval.decide"]
    assert decide_params["decision"] == "approve"


async def test_open_or_resume_session_create_and_resume(tmp_path: Path) -> None:
    fake: Any = _FakeWsClient()
    workspace_path = Path(str(tmp_path))
    ws_str = str(workspace_path)

    def _create_reply(params: JsonObject) -> JsonObject:
        return {
            "session": {
                "session_id": "created-1",
                "workspace_root": params["workspace_root"],
                "approval_mode": params["approval_mode"],
                "model_override": params.get("model_override"),
            }
        }

    fake.responses["code_session.create"] = _create_reply
    opts = CliOptions(workspace=workspace_path, print_mode=True, model="gpt-5.4")
    created = await open_or_resume_session(fake, opts)
    assert created["session_id"] == "created-1"
    assert created["approval_mode"] == "auto"
    assert created["model_override"] == "gpt-5.4"

    fake.responses["code_session.list"] = {
        "sessions": [{"session_id": "resumed-9", "workspace_root": ws_str}]
    }
    fake.responses["code_session.get"] = {
        "session": {"session_id": "resumed-9", "workspace_root": ws_str}
    }
    resumed = await open_or_resume_session(
        fake, CliOptions(workspace=workspace_path, resume_latest=True)
    )
    assert resumed["session_id"] == "resumed-9"
    assert any(m == "session.resume" and p["session_id"] == "resumed-9" for m, p in fake.calls)


@pytest.mark.parametrize("goes_on_at", [1_798_416_000.0, None])
async def test_a_turn_at_its_plans_limit_says_so_and_what_happens_next(
    goes_on_at: float | None,
) -> None:
    fake: Any = _FakeWsClient()
    limit = {"plan": "Claude Code", "resets_at": goes_on_at, "goes_on_at": goes_on_at}
    fake.responses["task.list"] = {"tasks": [{"id": "t", "plan_limit": limit}]}
    ended = {"status": "yielded", "text": "", "held": True}
    fake.events.put_nowait(SessionEvent("message.complete", "s", 1, ended))
    buf = io.StringIO()

    async def nobody(_prompt: str) -> str | None:
        return None

    ui = TerminalRenderer(out=buf, color=False)
    hooks = TurnIO(ui=ui, interactive=False, read_line=nobody)
    outcome = await run_turn(fake, "s", "Fix bug", hooks)

    assert outcome.status == "yielded"
    assert outcome.error is not None and outcome.error.startswith("Claude Code is at its limit")
    goes_on = "carries on by itself" if goes_on_at else "choose how to go on"
    assert goes_on in outcome.error and outcome.error in buf.getvalue()


def test_cli_parser_accepts_worktree_and_antigravity_import_flags() -> None:
    parser = argparse.ArgumentParser(prog="atlas")
    sub = parser.add_subparsers(dest="command", required=True)
    add_command(sub)

    wt_args = parser.parse_args(["code", "--worktree", "--worktree-name", "feat/cli-parity"])
    assert wt_args.create_worktree is True
    assert wt_args.worktree_name == "feat/cli-parity"

    imp_args = parser.parse_args(
        ["code", "--import", "--import-source", "antigravity", "--dry-run"]
    )
    assert imp_args.run_import is True
    assert imp_args.import_source == "antigravity"
    assert imp_args.dry_run is True


async def test_open_or_resume_session_passes_worktree_flags_and_harness_alias(
    tmp_path: Path,
) -> None:
    fake: Any = _FakeWsClient()

    def _create_reply(params: JsonObject) -> JsonObject:
        return {
            "session": {
                "session_id": "wt-1",
                "workspace_root": params["workspace_root"],
                "approval_mode": params["approval_mode"],
                "harness": params["harness"],
            }
        }

    fake.responses["code_session.create"] = _create_reply
    await open_or_resume_session(
        fake,
        CliOptions(
            workspace=tmp_path,
            create_worktree=True,
            worktree_name="feat/cli-parity",
            harness="claude",
        ),
    )
    await open_or_resume_session(
        fake,
        CliOptions(workspace=tmp_path, create_worktree=True, harness="agy"),
    )

    first = fake.calls[0][1]
    assert first["create_worktree"] is True
    assert first["worktree_name"] == "feat/cli-parity"
    assert first["harness"] == "claude_code"

    second = fake.calls[1][1]
    assert second["create_worktree"] is True
    assert "worktree_name" not in second
    assert second["harness"] == "antigravity"


async def test_slash_harness_lists_switches_with_aliases_and_rejects_invalid() -> None:
    fake: Any = _FakeWsClient()
    session: JsonObject = {
        "session_id": "s-harness",
        "workspace_root": "/repo/app",
        "harness": "atlas",
    }
    fake.responses["code_session.harnesses"] = {
        "harnesses": [
            {"id": "atlas", "name": "Atlas Code", "kind": "atlas", "installed": True},
            {
                "id": "claude_code",
                "name": "Claude Code",
                "kind": "claude_code",
                "command": "claude",
                "installed": True,
            },
            {
                "id": "codex",
                "name": "Codex",
                "kind": "codex",
                "command": "codex",
                "installed": False,
            },
            {
                "id": "antigravity",
                "name": "Antigravity",
                "kind": "acp",
                "command": "agy",
                "installed": True,
            },
            {
                "id": "acp:opencode",
                "name": "OpenCode",
                "kind": "acp",
                "command": "opencode",
                "installed": True,
            },
            {
                "id": "acp:goose",
                "name": "Goose",
                "kind": "acp",
                "command": "goose",
                "installed": False,
            },
        ]
    }

    def _update_harness(params: JsonObject) -> JsonObject:
        return {"session": {**session, "harness": params["harness"]}}

    fake.responses["code_session.update"] = _update_harness
    buf = io.StringIO()

    async def _nobody(_prompt: str) -> str | None:
        return None

    ctx = SlashContext(
        client=fake,
        session=session,
        ui=TerminalRenderer(out=buf, color=False),
        read_line=_nobody,
    )

    assert await handle_slash("/harness", ctx) == "continue"
    listed = buf.getvalue()
    assert "* atlas" in listed
    assert "claude_code" in listed and "[ready]" in listed
    assert "codex" in listed and "[not installed]" in listed
    assert "antigravity" in listed
    assert "acp:opencode" in listed
    assert "acp:goose" not in listed

    assert await handle_slash("/harness claude", ctx) == "continue"
    assert ctx.session["harness"] == "claude_code"
    assert "hands over automatically" in buf.getvalue()

    assert await handle_slash("/harness agy", ctx) == "continue"
    assert ctx.session["harness"] == "antigravity"

    assert await handle_slash("/harness acp:opencode", ctx) == "continue"
    assert ctx.session["harness"] == "acp:opencode"

    assert await handle_slash("/harness atlas", ctx) == "continue"
    assert ctx.session["harness"] == "atlas"

    update_count = sum(1 for method, _ in fake.calls if method == "code_session.update")
    assert update_count == 4

    assert await handle_slash("/harness codex", ctx) == "continue"
    assert "not installed locally" in buf.getvalue()
    assert await handle_slash("/harness unknown_agent", ctx) == "continue"
    assert "Unknown harness" in buf.getvalue()
    assert sum(1 for method, _ in fake.calls if method == "code_session.update") == 4


async def test_slash_pr_renders_summary_ci_failures_and_threads() -> None:
    fake: Any = _FakeWsClient()
    long_line = "AssertionError: " + "x" * 140
    fake.responses["code_pr.status"] = {
        "status": "ok",
        "branch": "p1w2/cli-parity",
        "default_base_branch": "main",
        "repo": "acme/atlas",
        "pr": {
            "number": 42,
            "title": "Add CLI parity",
            "body": "",
            "state": "draft",
            "is_draft": True,
            "url": "https://github.com/acme/atlas/pull/42",
            "head_branch": "p1w2/cli-parity",
            "base_branch": "main",
        },
        "checks": [
            {"name": "ruff", "state": "pass", "conclusion": "success"},
            {
                "name": "pytest",
                "state": "fail",
                "conclusion": "failure",
                "failed_log": f"...(truncated)\nline1\nFAILED tests/test_code_cli.py\n{long_line}",
            },
            {"name": "build", "state": "pending", "conclusion": ""},
        ],
        "threads": [
            {"id": "t1", "path": "a.py", "is_resolved": False, "comments": []},
            {"id": "t2", "path": "b.py", "is_resolved": True, "comments": []},
        ],
    }
    buf = io.StringIO()

    async def _nobody(_prompt: str) -> str | None:
        return None

    ctx = SlashContext(
        client=fake,
        session={"session_id": "s-pr", "branch": "p1w2/cli-parity"},
        ui=TerminalRenderer(out=buf, color=False),
        read_line=_nobody,
    )

    assert await handle_slash("/pr", ctx) == "continue"
    output = buf.getvalue()
    assert "PR #42 [DRAFT] Add CLI parity" in output
    assert "p1w2/cli-parity -> main" in output
    assert "https://github.com/acme/atlas/pull/42" in output
    assert "1 passed · 1 failed · 1 pending" in output
    assert "✗ pytest (failure)" in output
    assert "FAILED tests/test_code_cli.py" in output
    assert "AssertionError: " in output and "…" in output
    assert "1 unresolved thread (2 total)" in output


@pytest.mark.parametrize(
    ("status_kind", "detail", "expected"),
    [
        ("no_pr", None, "No pull request open for branch feat/demo"),
        ("gh_missing", None, "GitHub CLI (`gh`) is not installed"),
        ("gh_auth_required", None, "gh auth login"),
        ("not_git_repo", None, "not a git repository"),
        ("unavailable", "Remote workspace unsupported.", "Remote workspace unsupported."),
    ],
)
async def test_slash_pr_handles_unavailable_states_cleanly(
    status_kind: str,
    detail: str | None,
    expected: str,
) -> None:
    fake: Any = _FakeWsClient()
    fake.responses["code_pr.status"] = {
        "status": status_kind,
        "branch": "feat/demo",
        "default_base_branch": "main",
        "repo": "",
        "checks": [],
        "threads": [],
        "detail": detail,
        "pr": None,
    }
    buf = io.StringIO()

    async def _nobody(_prompt: str) -> str | None:
        return None

    ctx = SlashContext(
        client=fake,
        session={"session_id": "s-pr", "branch": "feat/demo"},
        ui=TerminalRenderer(out=buf, color=False),
        read_line=_nobody,
    )
    assert await handle_slash("/pr", ctx) == "continue"
    assert expected in buf.getvalue()


async def test_slash_ship_returns_workflow_prompt_and_runs_turn_in_repl(tmp_path: Path) -> None:
    fake: Any = _FakeWsClient()
    sid = "s-ship"
    session: JsonObject = {
        "session_id": sid,
        "workspace_root": str(tmp_path),
        "branch": "feat/ship",
        "repo": "acme/atlas",
        "approval_mode": "ask",
        "advisor_model": "auto",
    }
    fake.responses["code_session.models"] = {
        "default_model": "gpt-5.4",
        "default_label": "GPT-5.4",
        "default_source_label": "ChatGPT plan",
        "suggested_advisor_model": "claude-opus-5-5",
        "models": [],
    }

    def _on_submit(_params: JsonObject) -> JsonObject:
        fake.events.put_nowait(
            SessionEvent(
                "message.complete",
                sid,
                1,
                {"status": "complete", "text": "Draft PR opened."},
            )
        )
        return {"status": "streaming", "message_id": 1}

    fake.responses["prompt.submit"] = _on_submit
    buf = io.StringIO()

    async def _nobody(_prompt: str) -> str | None:
        return None

    ctx = SlashContext(
        client=fake,
        session=session,
        ui=TerminalRenderer(out=buf, color=False),
        read_line=_nobody,
    )
    direct = await handle_slash("/ship focus on unit tests", ctx)
    assert isinstance(direct, SubmitPrompt)
    assert SHIP_WORKFLOW_PROMPT in direct.prompt
    assert "focus on unit tests" in direct.prompt

    inputs = iter(["/ship", "/quit"])

    async def _repl_read(_prompt: str) -> str | None:
        return next(inputs, None)

    io_hooks = TurnIO(
        ui=TerminalRenderer(out=buf, color=False),
        interactive=True,
        read_line=_repl_read,
    )
    rc = await run_repl(fake, session, CliOptions(workspace=tmp_path), io_hooks)
    assert rc == 0
    submits = [params for method, params in fake.calls if method == "prompt.submit"]
    assert len(submits) == 1
    assert submits[0]["text"] == SHIP_WORKFLOW_PROMPT
    assert "Reviewer: Auto Fusion (Claude Opus 5.5)" in buf.getvalue()
    assert "Draft PR opened." in buf.getvalue()


async def test_slash_import_antigravity_and_help_parity() -> None:
    fake: Any = _FakeWsClient()
    fake.responses["code_import.scan"] = {
        "mcp_servers": [],
        "skills": [],
        "chats": [
            {
                "id": "antigravity:chat:1",
                "source": "antigravity",
                "title": "Refactor CLI",
                "already_imported": False,
            }
        ],
    }
    buf = io.StringIO()

    async def _nobody(_prompt: str) -> str | None:
        return None

    ctx = SlashContext(
        client=fake,
        session={"session_id": "s-imp", "workspace_root": "/repo/app"},
        ui=TerminalRenderer(out=buf, color=False),
        read_line=_nobody,
    )
    assert await handle_slash("/import antigravity --dry-run", ctx) == "continue"
    assert ("code_import.scan", {"source": "antigravity", "workspace_root": "/repo/app"}) in (
        fake.calls
    )
    assert "Refactor CLI (antigravity)" in buf.getvalue()

    assert await handle_slash("/help", ctx) == "continue"
    help_text = buf.getvalue()
    assert "/harness" in help_text
    assert "/pr" in help_text
    assert "/ship" in help_text
    assert "all|claude|codex|antigravity" in help_text


def test_render_subagent_and_symbol_tool_events() -> None:
    buf = io.StringIO()
    ui = TerminalRenderer(out=buf, color=False)

    ui.tool_start(
        {
            "name": "CodeSymbols",
            "arguments": {"action": "find", "query": "handle_slash", "kind": "function"},
        }
    )
    ui.tool_complete(
        {
            "name": "CodeSymbols",
            "ok": True,
            "summary": "Found symbol handle_slash",
            "detail": {"kind": "search", "match_count": 2},
        }
    )
    ui.tool_start(
        {
            "name": "Delegate",
            "arguments": {
                "subagent_type": "codeExplorer",
                "description": "Map auth handlers",
                "isolated_worktree": True,
            },
        }
    )
    ui.tool_complete(
        {
            "name": "Delegate",
            "ok": True,
            "summary": "Finished exploring",
            "detail": {
                "kind": "task",
                "description": "Map auth handlers",
                "worktree_branch": "atlas/abc123",
                "worktree_summary": "Read 4 files.",
            },
        }
    )
    ui.tool_start({"name": "CheckSubagent", "arguments": {"subagent_id": "sub-7"}})
    ui.tool_start({"name": "CheckSubagent", "arguments": {}})
    ui.tool_start(
        {
            "name": "MessageSubagent",
            "arguments": {"subagent_id": "sub-7", "message": "Focus on tests"},
        }
    )
    ui.tool_start({"name": "StopSubagent", "arguments": {"all": True}})
    ui.tool_complete({"name": "StopSubagent", "ok": True, "summary": "Stopped 1 subagent"})

    out = buf.getvalue()
    assert "CodeSymbols find handle_slash (function)" in out
    assert "Found symbol handle_slash (2 symbols)" in out
    assert "Delegate [codeExplorer] Map auth handlers [worktree]" in out
    assert "Map auth handlers [branch=atlas/abc123]" in out
    assert "Read 4 files." in out
    assert "CheckSubagent id=sub-7" in out
    assert "CheckSubagent all subagents" in out
    assert "MessageSubagent -> sub-7: Focus on tests" in out
    assert "StopSubagent all subagents" in out
    assert "Stopped 1 subagent" in out
