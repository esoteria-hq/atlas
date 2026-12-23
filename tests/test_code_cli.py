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
from atlas.code_cli.runner import CliOptions, TurnIO, open_or_resume_session, run_turn
from atlas.code_cli.slash import SlashContext, handle_slash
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
    said = "Claude Code has reached its plan's usage limit for now."
    limit = {"plan": "Claude Code", "said": said, "resets_at": None, "goes_on_at": goes_on_at}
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
    assert outcome.error is not None and outcome.error.startswith(said)
    goes_on = "carries on by itself" if goes_on_at else "choose how to go on"
    assert goes_on in outcome.error and outcome.error in buf.getvalue()
