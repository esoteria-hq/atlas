"""Tests for Atlas Code `model_override` propagation to subagents, forks, and titling."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness import code_run, session_fork
from atlas.harness.agent import Agent
from atlas.harness.events import MessageComplete
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.harness.titles import Titler
from atlas.one_off_tasks import OneOffTasks
from atlas.store import code_sessions, tasks
from atlas.store.db import connect
from atlas.store.frozen_prompts import (
    freeze_system_prompt,
    freeze_tool_catalog,
    freeze_tools,
    set_prompt_version,
)
from atlas.store.sessions import Message, add_message, create_session, find_session
from atlas.tools.registry import assemble_tools
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 19, 19, 0, tzinfo=UTC)


def _model_config(name: str = "deepseek-flash") -> LanguageModelConfig:
    return LanguageModelConfig(
        model=name,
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


def _seed_code_session(
    connection: sqlite3.Connection,
    session_id: str,
    workspace: Path,
    *,
    session_model: str = "deepseek-flash",
    model_override: str | None = "gpt-6-luna",
) -> None:
    create_session(
        connection,
        session_id,
        source="chat",
        model=session_model,
        now=NOW.timestamp(),
        surface="code",
    )
    code_sessions.upsert(
        connection,
        code_sessions.CodeSession(
            session_id=session_id,
            workspace_root=str(workspace),
            branch="main",
            repo="acme/app",
            approval_mode="auto",
            model_override=model_override,
            updated_at=NOW.timestamp(),
        ),
    )


class _SpyTransport:
    def __init__(self, model: str, title: str) -> None:
        self.model = model
        self._title = title
        self.calls: list[ModelRequest] = []

    async def reply(self, request: ModelRequest) -> ModelReply:
        self.calls.append(request)
        return ModelReply(self.model, json.dumps({"title": self._title}))


def test_model_override_propagates_to_code_subagents_and_respects_child_and_media(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()

    with closing(connect()) as connection:
        _seed_code_session(connection, "code-parent", workspace, model_override="gpt-6-luna")
        pm = add_message(connection, "code-parent", Message("user", "Fix bug"), now=NOW.timestamp())
        parent = tasks.begin(
            connection,
            session_id="code-parent",
            message_id=pm,
            instruction="Fix bug",
            trigger="chat",
            toolset="code",
            owner="owner",
            now=NOW.timestamp(),
        )
        _seed_code_session(connection, "code-exec", workspace, model_override="gpt-6-luna")
        _seed_code_session(connection, "code-clone", workspace, model_override="gpt-6-luna")
        _seed_code_session(connection, "code-custom", workspace, model_override="gpt-5.6-luna")
        create_session(
            connection,
            "code-orphan-child",
            source="job",
            model="deepseek-flash",
            now=NOW.timestamp(),
        )
        cm = add_message(
            connection, "code-orphan-child", Message("user", "Inspect"), now=NOW.timestamp()
        )
        tasks.begin(
            connection,
            session_id="code-orphan-child",
            message_id=cm,
            instruction="Inspect",
            trigger="job",
            toolset="child",
            owner="owner",
            now=NOW.timestamp(),
            parent_id=parent.id,
            subagent_type="executor",
        )
        create_session(
            connection, "plain-chat", source="chat", model="deepseek-flash", now=NOW.timestamp()
        )

        assert (
            code_run.model_override_for(connection, "code-parent", None, "deepseek-flash")
            == "gpt-6-luna"
        )
        assert (
            code_run.model_override_for(connection, "code-exec", "executor", "deepseek-flash")
            == "gpt-6-luna"
        )
        assert (
            code_run.model_override_for(connection, "code-clone", "clone", "deepseek-flash")
            == "gpt-6-luna"
        )
        assert (
            code_run.model_override_for(
                connection, "code-custom", "executor", "deepseek-flash", parent_id=parent.id
            )
            == "gpt-5.6-luna"
        )
        assert (
            code_run.model_override_for(
                connection, "code-orphan-child", "executor", "deepseek-flash"
            )
            == "gpt-6-luna"
        )
        assert (
            code_run.model_override_for(
                connection, "code-research-new", "research", "deepseek-flash", parent_id=parent.id
            )
            == "gpt-6-luna"
        )
        assert (
            code_run.model_override_for(
                connection, "code-parent", "watchVideo", "gemini-2.5-flash", parent_id=parent.id
            )
            == "gemini-2.5-flash"
        )
        assert (
            code_run.model_override_for(
                connection, "code-parent", "listenAudio", "gemini-2.5-flash", parent_id=parent.id
            )
            == "gemini-2.5-flash"
        )
        assert (
            code_run.model_override_for(connection, "plain-chat", None, "deepseek-flash")
            == "deepseek-flash"
        )


def test_fork_session_pins_parent_code_model_override_for_clone_cache_parity(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()

    with closing(connect()) as connection:
        _seed_code_session(
            connection,
            "code-parent",
            workspace,
            session_model="deepseek-flash",
            model_override="gpt-6-luna",
        )
        tools, catalog = assemble_tools("code", users_own=True)
        freeze_system_prompt(connection, "code-parent", "FROZEN CODE PROMPT")
        freeze_tools(connection, "code-parent", tools)
        freeze_tool_catalog(connection, "code-parent", catalog)
        set_prompt_version(connection, "code-parent", "v-code-test")
        pm = add_message(
            connection, "code-parent", Message("user", "Check tests"), now=NOW.timestamp()
        )
        parent = tasks.begin(
            connection,
            session_id="code-parent",
            message_id=pm,
            instruction="Check tests",
            trigger="chat",
            toolset="code",
            owner="owner",
            now=NOW.timestamp(),
        )

        forked = session_fork.fork_session(
            connection,
            parent=parent,
            child_session_id="code-clone-child",
            now=NOW.timestamp() + 1,
        )
        assert forked is True
        child_session = find_session(connection, "code-clone-child")
        assert child_session is not None
        assert child_session.model == "gpt-6-luna"
        assert (
            session_fork.model_for_run(connection, "code-clone-child", "clone", "deepseek-flash")
            == "gpt-6-luna"
        )


async def test_titler_uses_code_session_model_override_when_transport_for_provided(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    landed: list[tuple[str, str]] = []
    done = asyncio.Event()

    def on_title(session_id: str, title: str) -> None:
        landed.append((session_id, title))
        if len(landed) >= 3:
            done.set()

    default_transport = _SpyTransport("deepseek-flash", "Default titled")
    override_transport = _SpyTransport("gpt-6-luna", "Override titled")
    requested_models: list[str] = []

    def transport_for(model: str) -> OpenAITransport:
        requested_models.append(model)
        assert model == "gpt-6-luna"
        return cast(OpenAITransport, override_transport)

    with closing(connect()) as connection:
        _seed_code_session(connection, "code-overridden", workspace, model_override="gpt-6-luna")
        add_message(
            connection, "code-overridden", Message("user", "Refactor parser"), now=NOW.timestamp()
        )
        _seed_code_session(connection, "code-default", workspace, model_override=None)
        add_message(
            connection, "code-default", Message("user", "Check linter"), now=NOW.timestamp()
        )
        create_session(
            connection, "plain-chat", source="chat", model="deepseek-flash", now=NOW.timestamp()
        )
        add_message(connection, "plain-chat", Message("user", "Draft update"), now=NOW.timestamp())

        one_offs = OneOffTasks()
        titler = Titler(
            connection,
            cast(OpenAITransport, default_transport),
            effort="none",
            clock=lambda: NOW,
            on_title=on_title,
            one_offs=one_offs,
            transport_for=transport_for,
        )
        titler.rep_message_saved("code-overridden")
        titler.rep_message_saved("code-default")
        titler.rep_message_saved("plain-chat")
        await asyncio.wait_for(done.wait(), timeout=HANG_GUARD)
        await one_offs.aclose()

        compat_one_offs = OneOffTasks()
        compat_done = asyncio.Event()
        compat_titler = Titler(
            connection,
            cast(OpenAITransport, default_transport),
            effort="none",
            clock=lambda: NOW,
            on_title=lambda _sid, _title: compat_done.set(),
            one_offs=compat_one_offs,
        )
        _seed_code_session(connection, "code-compat", workspace, model_override="gpt-6-luna")
        add_message(
            connection, "code-compat", Message("user", "Backwards compat"), now=NOW.timestamp()
        )
        compat_titler.rep_message_saved("code-compat")
        await asyncio.wait_for(compat_done.wait(), timeout=HANG_GUARD)
        await compat_one_offs.aclose()

    assert requested_models == ["gpt-6-luna"]
    assert len(override_transport.calls) == 1
    assert len(default_transport.calls) == 3
    assert dict(landed) == {
        "code-overridden": "Override titled",
        "code-default": "Default titled",
        "plain-chat": "Default titled",
    }


async def _run_child_task(connection: sqlite3.Connection, agent: Agent, child: tasks.Task) -> None:
    claimed = tasks.claim(connection, child.id, agent.owner, now=NOW.timestamp() + 1)
    assert claimed is not None
    child_run = agent.run(
        claimed.session_id,
        claimed.instruction,
        trigger="job",
        toolset="child",
        resume_task=claimed,
        parent_id=claimed.parent_id,
        subagent_type=claimed.subagent_type,
    )
    child_events = [event async for event in child_run.events]
    assert isinstance(child_events[-1], MessageComplete)
    assert child_events[-1].status == "complete"


async def test_agent_code_model_override_propagates_to_subagents_and_titler_end_to_end(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    landed_titles: list[tuple[str, str]] = []
    title_ready = asyncio.Event()

    def on_title(session_id: str, title: str) -> None:
        landed_titles.append((session_id, title))
        title_ready.set()

    def is_title_call(body: dict[str, Any]) -> bool:
        return "short title for a chat" in str(body.get("instructions", ""))

    fake_openai.fail(
        402, "insufficient_balance", when=lambda body: body["model"] == "deepseek-flash"
    )
    fake_openai.reply(
        '{"title": "Parallel code check"}',
        when=lambda body: is_title_call(body) and body["model"] == "gpt-6-luna",
    )
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Check module",
                "prompt": "Inspect module state",
                "run_in_background": True,
            },
        ),
        ToolCall(
            "Task",
            {
                "subagent_type": "clone",
                "description": "Audit tests",
                "prompt": "Inspect test coverage",
                "run_in_background": True,
            },
        ),
    )
    fake_openai.reply("Delegated executor and clone tasks.")
    fake_openai.reply("Executor done.")
    fake_openai.reply("Clone done.")

    with closing(connect()) as connection:
        _seed_code_session(
            connection,
            "code-dogfood-1",
            workspace,
            session_model="deepseek-flash",
            model_override="gpt-6-luna",
        )
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model_config("deepseek-flash"),
            profile="dev",
            clock=lambda: NOW,
            on_title=on_title,
        )
        run = agent.run(
            "code-dogfood-1",
            "Run an executor and a clone in parallel",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        parent_events = [event async for event in run.events]
        assert isinstance(parent_events[-1], MessageComplete)
        assert parent_events[-1].status == "complete"

        parent_task = tasks.current(connection, "code-dogfood-1")
        assert parent_task is not None
        children = tasks.children(connection, parent_task.id)
        assert {child.subagent_type for child in children} == {"executor", "clone"}
        for child in children:
            await _run_child_task(connection, agent, child)

        await asyncio.wait_for(title_ready.wait(), timeout=HANG_GUARD)
        await agent.aclose()

    assert landed_titles == [("code-dogfood-1", "Parallel code check")]
    all_requests = [*fake_openai.requests, *fake_openai.side_requests]
    assert len(fake_openai.requests) == 4
    assert len(fake_openai.side_requests) == 1
    assert all(req["model"] == "gpt-6-luna" for req in all_requests)
