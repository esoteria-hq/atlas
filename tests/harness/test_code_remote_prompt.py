"""Tests for auto-fetching remote AGENTS.md and hierarchical skills in Atlas Code prompts."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.devices.devices import ENGINE_DEVICE_ID
from atlas.harness.agent import Agent
from atlas.harness.code_prompt import format_remote_skill_index
from atlas.harness.code_remote_prompt import fetch_remote_code_context
from atlas.harness.prompt import build_system_prompt
from atlas.store import code_sessions, run_kind
from atlas.store.code_sessions import CodeSession
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_system_prompt
from atlas.store.sessions import create_session
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent

NOW = datetime(2026, 12, 19, 8, 0, tzinfo=UTC)


@dataclass(frozen=True)
class _FakeAnswered:
    result: dict[str, Any]


class _FakeDeviceLine:
    def __init__(
        self,
        responses: Mapping[str, dict[str, Any] | Exception],
    ) -> None:
        self._responses = dict(responses)
        self.calls: list[tuple[str, str, dict[str, Any], str | None, float]] = []

    async def ask(
        self,
        connector: str,
        method: str,
        params: dict[str, Any],
        *,
        within_s: float = 30.0,
        device_id: str | None = None,
        changes: bool = False,
    ) -> _FakeAnswered:
        _ = changes
        self.calls.append((connector, method, dict(params), device_id, within_s))
        outcome = self._responses.get(method)
        if isinstance(outcome, Exception):
            raise outcome
        if outcome is None:
            raise RuntimeError(f"unexpected method {method}")
        return _FakeAnswered(outcome)


@pytest.mark.anyio
async def test_fetch_remote_code_context_returns_instructions_and_skills() -> None:
    session = CodeSession(
        session_id="s-remote-1",
        workspace_root="/Users/dev/app",
        device_id="mac-studio",
        repo="acme/app",
        branch="main",
        approval_mode="ask",
    )
    devices = _FakeDeviceLine(
        {
            "code.git_context": {
                "root": "/Users/dev/app",
                "branch": "feature/remote",
                "status_summary": " M app.py",
                "instruction_files": {
                    "CLAUDE.md": "Use bun for desktop.",
                    "AGENTS.md": "Run pytest before finishing.",
                },
            },
            "code.skills": {
                "categories": [
                    {"name": "formal", "count": 2, "summary": "formal-a, formal-b"},
                    {"name": "engineering", "count": 1, "summary": "poteto-mode"},
                ],
                "total_skills": 3,
            },
        }
    )

    remote = await fetch_remote_code_context(
        devices,  # pyright: ignore[reportArgumentType] - test double implements ask()
        session,
    )

    assert remote is not None
    assert remote.branch == "feature/remote"
    assert remote.status_summary == "M app.py"
    assert remote.instructions == (
        ("AGENTS.md", "Run pytest before finishing."),
        ("CLAUDE.md", "Use bun for desktop."),
    )
    assert "- `formal/` (2 skills): formal-a, formal-b" in remote.skill_index
    assert "- `engineering/` (1 skill): poteto-mode" in remote.skill_index
    assert {call[1] for call in devices.calls} == {"code.git_context", "code.skills"}
    assert all(call[3] == "mac-studio" and call[4] == 5.0 for call in devices.calls)


@pytest.mark.anyio
async def test_fetch_remote_code_context_graceful_fallback_on_device_error() -> None:
    session = CodeSession(
        session_id="s-remote-err",
        workspace_root="/Users/dev/app",
        device_id="mac-offline",
        approval_mode="ask",
    )
    failing = _FakeDeviceLine(
        {
            "code.git_context": TimeoutError("device offline"),
            "code.skills": RuntimeError("disconnected"),
        }
    )

    remote = await fetch_remote_code_context(
        failing,  # pyright: ignore[reportArgumentType] - test double implements ask()
        session,
    )
    assert remote is None

    local_session = CodeSession(
        session_id="s-local",
        workspace_root="/tmp/local",
        device_id=None,
    )
    engine_session = CodeSession(
        session_id="s-engine",
        workspace_root="/tmp/local",
        device_id=ENGINE_DEVICE_ID,
    )
    assert (
        await fetch_remote_code_context(
            failing,  # pyright: ignore[reportArgumentType] - test double implements ask()
            local_session,
        )
        is None
    )
    assert (
        await fetch_remote_code_context(
            failing,  # pyright: ignore[reportArgumentType] - test double implements ask()
            engine_session,
        )
        is None
    )


def test_build_system_prompt_forwards_remote_instructions_and_skill_index() -> None:
    session = CodeSession(
        session_id="s-prompt",
        workspace_root="/Users/dev/app",
        device_id="mac-1",
        repo="acme/app",
        branch="main",
    )
    skill_index = format_remote_skill_index(
        [{"name": "formal", "count": 1, "summary": "formal-money"}]
    )

    built = build_system_prompt(
        kind=run_kind.kind_of("code"),
        trigger="chat",
        model="gpt-6-luna",
        started_at=NOW,
        zone=ZoneInfo("UTC"),
        tool_names=("CodeRead", "CodeSkill"),
        surface="code",
        code_session=session,
        git_status=" M src/main.py",
        remote_instructions=(("AGENTS.md", "Keep diffs minimal."),),
        remote_skill_index=skill_index,
    )

    assert "## Repository instructions (`AGENTS.md`)" in built
    assert "Keep diffs minimal." in built
    assert "## Workspace skills (hierarchical)" in built
    assert "- `formal/` (1 skill): formal-money" in built
    assert "M src/main.py" in built


def _model_config(model: str = "gpt-6-luna") -> LanguageModelConfig:
    return LanguageModelConfig(
        model=model,
        effort=Efforts(
            run="medium",
            compression_summary="low",
            memory_upkeep="low",
            title="none",
            rolodex="low",
            vision="low",
        ),
        compress_at_tokens=100_000,
    )


@pytest.mark.anyio
async def test_agent_hydrates_remote_code_prompt_once(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("Checked remote workspace.")
    fake_openai.reply("Second turn reply.")

    devices = _FakeDeviceLine(
        {
            "code.git_context": {
                "root": "/Users/dev/atlas",
                "branch": "feat/pairing",
                "status_summary": "?? notes.md",
                "instruction_files": {"AGENTS.md": "Always run scripts/check changed."},
            },
            "code.skills": {
                "categories": [{"name": "review", "count": 2, "summary": "pr-review, security"}],
                "total_skills": 2,
            },
        }
    )

    with closing(connect()) as db:
        session_id = "s-agent-remote"
        create_session(
            db, session_id, source="chat", model="gpt-6-luna", now=NOW.timestamp(), surface="code"
        )
        code_sessions.upsert(
            db,
            CodeSession(
                session_id=session_id,
                workspace_root="/Users/dev/atlas",
                device_id="mac-7",
                repo="acme/atlas",
                branch="main",
                approval_mode="ask",
            ),
        )
        agent = Agent(
            db,
            fake_openai.client(),
            language_model=_model_config("gpt-6-luna"),
            profile="test",
            clock=lambda: NOW,
            devices=devices,  # pyright: ignore[reportArgumentType] - test double implements ask()
        )
        run1 = agent.run(
            session_id, "Inspect the remote repo", trigger="chat", toolset="code", surface="code"
        )
        _ = [event async for event in run1.events]

        sent1 = prompt_sent(fake_openai.requests[0])
        assert "## Repository instructions (`AGENTS.md`)" in sent1
        assert "Always run scripts/check changed." in sent1
        assert "## Workspace skills (hierarchical)" in sent1
        assert "- `review/` (2 skills): pr-review, security" in sent1
        assert "- Branch: `feat/pairing`" in sent1
        assert frozen_system_prompt(db, session_id) == sent1

        call_count = len(devices.calls)
        run2 = agent.run(session_id, "Follow up", trigger="chat", toolset="code", surface="code")
        _ = [event async for event in run2.events]
        prompt_hydrations = [
            call
            for call in devices.calls[call_count:]
            if call[1] in ("code.git_context", "code.skills")
        ]
        assert prompt_hydrations == []
        await agent.aclose()


@pytest.mark.anyio
async def test_agent_falls_back_when_remote_device_offline(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("Fallback turn reply.")
    with closing(connect()) as db:
        offline_session = "s-agent-remote-offline"
        create_session(
            db,
            offline_session,
            source="chat",
            model="gpt-6-luna",
            now=NOW.timestamp(),
            surface="code",
        )
        code_sessions.upsert(
            db,
            CodeSession(
                session_id=offline_session,
                workspace_root="/Users/dev/offline",
                device_id="mac-offline",
                repo="acme/offline",
                branch="main",
                approval_mode="ask",
            ),
        )
        offline_agent = Agent(
            db,
            fake_openai.client(),
            language_model=_model_config("gpt-6-luna"),
            profile="test",
            clock=lambda: NOW,
            devices=_FakeDeviceLine(
                {
                    "code.git_context": RuntimeError("offline"),
                    "code.skills": RuntimeError("offline"),
                }
            ),  # pyright: ignore[reportArgumentType] - test double implements ask()
        )
        run3 = offline_agent.run(
            offline_session,
            "Still answer even if device is offline",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        _ = [event async for event in run3.events]
        sent3 = prompt_sent(fake_openai.requests[0])
        assert "## Workspace" in sent3
        assert "## Repository instructions" not in sent3
        await offline_agent.aclose()
