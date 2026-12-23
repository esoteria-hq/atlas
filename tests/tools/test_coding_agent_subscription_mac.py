"""CodingAgent on the user's computer (`where="mac"`) with a connected Claude or ChatGPT
subscription and local CLI: launches and replies via the subscription-backed agent without
demanding a paid API key, while keeping cloud_computer strictly isolated."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from atlas import config, paths
from atlas.coding_agent_kinds import ATLAS, NoModel
from atlas.harness.subscription_choice import CODING_NEEDS_A_KEY
from atlas.memory.store import MemoryStore
from atlas.store import (
    coding_agent_choices,
    coding_jobs,
    mac_execution,
    model_keys,
    sessions,
    tasks,
)
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message
from atlas.tools import coding_agent as coding_agent_tool
from atlas.tools.registry import JsonObject
from atlas.tools.services import DeviceLine
from atlas.tools.tool_context import RunContext, ServiceContext, ToolContext

NOW = datetime(2026, 12, 23, 14, 0, tzinfo=UTC)
pytestmark = pytest.mark.anyio


@dataclass(frozen=True)
class _FakeDevice:
    device_id: str = "mac-1"
    name: str = "Vivek's Mac"
    platform: str = "macos"
    connectors: frozenset[str] = frozenset({"mac_commands"})
    files_open: frozenset[str] | None = None


@dataclass(frozen=True)
class _FakeAnswer:
    device_id: str
    device_name: str
    result: dict[str, Any]


class _FakeDevices:
    def __init__(self, db: sqlite3.Connection) -> None:
        self.database = db
        self.calls: list[tuple[str, JsonObject]] = []
        self._device = _FakeDevice()

    def on_line(self) -> frozenset[str]:
        return frozenset({self._device.device_id})

    def switched_on(self, connector: str) -> list[_FakeDevice]:
        return [self._device] if connector == "mac_commands" else []

    def desktop_apps(self) -> list[_FakeDevice]:
        return [self._device]

    def files_open(self) -> list[_FakeDevice]:
        return []

    def called(self, named: str, connector: str) -> _FakeDevice | None:
        return self._device if connector == "mac_commands" and named == self._device.name else None

    def unreachable(self, connector: str, device_id: str | None = None) -> str:
        return f"No computer with {connector} ({device_id})."

    async def ask(
        self,
        connector: str,
        method: str,
        params: JsonObject,
        *,
        within_s: float = 30.0,
        stopped: asyncio.Event | None = None,
        device_id: str | None = None,
        changes: bool = False,
        any_switch: bool = False,
    ) -> _FakeAnswer:
        del connector, within_s, stopped, device_id, changes, any_switch
        self.calls.append((method, params))
        if method == "coding.start":
            job_id = str(params["job_id"])
            return _FakeAnswer(
                device_id=self._device.device_id,
                device_name=self._device.name,
                result={
                    "job_id": job_id,
                    "state": "working",
                    "folder": f"~/Atlas/coding-jobs/{job_id}",
                },
            )
        if method == "coding.reply":
            return _FakeAnswer(
                device_id=self._device.device_id,
                device_name=self._device.name,
                result={"restarted": False},
            )
        raise AssertionError(f"unexpected device method {method}")


def _install_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
    bin_dir = tmp_path / "cli-bin"
    bin_dir.mkdir(exist_ok=True)
    for name in names:
        program = bin_dir / name
        program.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")

    def _find_program(cmd: str, _places: tuple[str, ...] = ()) -> Path | None:
        candidate = bin_dir / cmd
        return candidate if candidate.is_file() else None

    monkeypatch.setattr(paths, "users_program", _find_program)


def _make_context(
    db: sqlite3.Connection,
    devices: _FakeDevices,
    *,
    plan: str = "claude",
) -> ToolContext:
    session_id = "sub-mac-session"
    sessions.create_session(db, session_id, source="chat", model="m", now=NOW.timestamp())
    msg_id = add_message(db, session_id, Message("user", "Fix tests"), now=NOW.timestamp())
    task = tasks.begin(
        db,
        session_id=session_id,
        message_id=msg_id,
        instruction="Fix tests",
        trigger="chat",
        toolset="chat",
        owner="owner",
        now=NOW.timestamp(),
    )
    mac_execution.set_mode(db, "mac-1", "always", now=NOW.timestamp())
    no_model_msg = CODING_NEEDS_A_KEY["chatgpt" if plan == "chatgpt" else "claude"]

    def _no_model_wire(*, messages: bool) -> NoModel:
        del messages
        return NoModel(no_model_msg)

    return ToolContext(
        database=db,
        memory=MemoryStore(),
        session_id=session_id,
        clock=lambda: NOW,
        run_state=RunContext(task=task, tool_call_id="call-sub-mac"),
        services=ServiceContext(
            devices=cast(DeviceLine, devices),
            coding_wire=_no_model_wire,
        ),
    )


@pytest.fixture(autouse=True)
def _clean_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path / "atlas-home"))
    yield


async def test_claude_subscription_allows_claude_code_launch_and_reply_on_mac(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_cli(tmp_path, monkeypatch, "claude")
    with closing(connect()) as db:
        devices = _FakeDevices(db)
        model_keys.choose_subscription(db, "claude", sign_in="program", now=NOW.timestamp())
        ctx = _make_context(db, devices, plan="claude")

        raw = await coding_agent_tool.coding_agent(
            {
                "action": "launch",
                "prompt": "Fix the broken test suite.",
                "new_repo": True,
                "where": "mac",
                "agent": "claude_code",
            },
            ctx,
        )
        parsed: dict[str, Any] = json.loads(raw)
        assert "error" not in parsed, parsed
        assert parsed["agent"] == "Claude Code"
        assert len(devices.calls) == 1
        method, params = devices.calls[0]
        assert method == "coding.start"
        assert params["agent"] == "claude_code"
        assert params["relay"] is None
        assert params["secrets"] == {}
        assert db.execute("SELECT count(*) FROM coding_job_tokens").fetchone()[0] == 0

        reply_raw = await coding_agent_tool.coding_agent(
            {
                "action": "reply",
                "job_id": parsed["job_id"],
                "prompt": "Also run ruff.",
            },
            ctx,
        )
        reply_parsed: dict[str, Any] = json.loads(reply_raw)
        assert "error" not in reply_parsed, reply_parsed
        assert devices.calls[-1][0] == "coding.reply"


async def test_chatgpt_subscription_allows_codex_launch_on_mac(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_cli(tmp_path, monkeypatch, "codex")
    with closing(connect()) as db:
        devices = _FakeDevices(db)
        model_keys.choose_subscription(db, "chatgpt", sign_in="program", now=NOW.timestamp())
        ctx = _make_context(db, devices, plan="chatgpt")

        raw = await coding_agent_tool.coding_agent(
            {
                "action": "launch",
                "prompt": "Add unit tests.",
                "new_repo": True,
                "where": "mac",
                "agent": "codex",
            },
            ctx,
        )
        parsed = json.loads(raw)
        assert "error" not in parsed, parsed
        assert parsed["agent"] == "Codex"
        assert devices.calls[0][1]["agent"] == "codex"
        assert devices.calls[0][1]["relay"] is None


async def test_saved_atlas_default_falls_back_to_local_subscription_agent_on_mac(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_cli(tmp_path, monkeypatch, "claude")
    with closing(connect()) as db:
        devices = _FakeDevices(db)
        model_keys.choose_subscription(db, "claude", sign_in="program", now=NOW.timestamp())
        coding_agent_choices.make_default(db, ATLAS, now=NOW.timestamp())
        ctx = _make_context(db, devices, plan="claude")

        raw = await coding_agent_tool.coding_agent(
            {
                "action": "launch",
                "prompt": "Build a photo renamer.",
                "new_repo": True,
                "where": "mac",
            },
            ctx,
        )
        parsed = json.loads(raw)
        assert "error" not in parsed, parsed
        assert parsed["agent"] == "Claude Code"
        assert devices.calls[0][1]["agent"] == "claude_code"
        assert devices.calls[0][1]["relay"] is None
        job = coding_jobs.find(db, parsed["job_id"])
        assert job is not None and job.agent == "claude_code"


async def test_cloud_computer_stays_blocked_for_local_subscription_agents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_cli(tmp_path, monkeypatch, "claude", "codex")
    with closing(connect()) as db:
        devices = _FakeDevices(db)
        model_keys.choose_subscription(db, "claude", sign_in="program", now=NOW.timestamp())
        ctx = _make_context(db, devices, plan="claude")

        refused = json.loads(
            await coding_agent_tool.coding_agent(
                {
                    "action": "launch",
                    "prompt": "Run in cloud.",
                    "new_repo": True,
                    "where": "cloud_computer",
                    "agent": "claude_code",
                },
                ctx,
            )
        )
        assert "error" in refused
        assert devices.calls == []

        refused_choose = json.loads(
            await coding_agent_tool.coding_agent(
                {
                    "action": "choose",
                    "agent": "claude_code",
                    "where": "cloud_computer",
                },
                ctx,
            )
        )
        assert "error" in refused_choose


async def test_missing_cli_does_not_enable_subscription_coding_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_cli(tmp_path, monkeypatch)
    with closing(connect()) as db:
        devices = _FakeDevices(db)
        model_keys.choose_subscription(db, "claude", sign_in="program", now=NOW.timestamp())
        ctx = _make_context(db, devices, plan="claude")

        refused = json.loads(
            await coding_agent_tool.coding_agent(
                {
                    "action": "launch",
                    "prompt": "Fix bug.",
                    "new_repo": True,
                    "where": "mac",
                    "agent": "claude_code",
                },
                ctx,
            )
        )
        assert "error" in refused
        assert devices.calls == []


async def test_explicit_atlas_refusal_hints_at_local_subscription_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_cli(tmp_path, monkeypatch, "claude")
    config.save_line("model", "claude-subscription")
    with closing(connect()) as db:
        devices = _FakeDevices(db)
        ctx = _make_context(db, devices, plan="claude")

        refused = json.loads(
            await coding_agent_tool.coding_agent(
                {
                    "action": "launch",
                    "prompt": "Fix bug.",
                    "new_repo": True,
                    "where": "mac",
                    "agent": "atlas",
                },
                ctx,
            )
        )
        assert CODING_NEEDS_A_KEY["claude"] in refused["error"]
        assert "claude_code" in refused["error"]
        assert devices.calls == []


async def test_choose_and_models_support_local_subscription_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_cli(tmp_path, monkeypatch, "claude")
    with closing(connect()) as db:
        devices = _FakeDevices(db)
        model_keys.choose_subscription(db, "claude", sign_in="program", now=NOW.timestamp())
        ctx = _make_context(db, devices, plan="claude")

        models_res = json.loads(
            await coding_agent_tool.coding_agent(
                {"action": "models", "agent": "claude_code"},
                ctx,
            )
        )
        assert models_res["agent"] == "Claude Code"
        assert "opus" in models_res["models"]

        choose_res = json.loads(
            await coding_agent_tool.coding_agent(
                {"action": "choose", "agent": "claude_code", "default": True, "where": "mac"},
                ctx,
            )
        )
        assert choose_res["default"] == "claude_code"

        launch_res = json.loads(
            await coding_agent_tool.coding_agent(
                {
                    "action": "launch",
                    "prompt": "Refactor helper.",
                    "new_repo": True,
                    "where": "mac",
                },
                ctx,
            )
        )
        assert "error" not in launch_res, launch_res
        assert launch_res["agent"] == "Claude Code"
        assert devices.calls[0][1]["agent"] == "claude_code"
