"""Tests for Atlas Code `model_override` propagation to subagents, forks, and titling."""

from __future__ import annotations

import asyncio
import sqlite3
import subprocess
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.files_computer import ENGINE_MACHINE_ID
from atlas.harness import code_run
from atlas.harness.agent import Agent
from atlas.harness.events import MessageComplete
from atlas.store import code_sessions, tasks
from atlas.store.db import connect
from atlas.store.sessions import Message, StoredMessage, add_message, create_session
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
    assert sum(is_title_call(req) for req in fake_openai.side_requests) == 1
    assert all(req["model"] == "gpt-6-luna" for req in all_requests)


async def test_agent_code_model_override_propagates_to_status_lines(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    statuses: list[str] = []
    status_ready = asyncio.Event()

    def is_status_call(body: dict[str, Any]) -> bool:
        return 'Reply with JSON only: {"status":' in str(body.get("instructions", ""))

    def on_status(_session_id: str, update: Any) -> None:
        if update.text:
            statuses.append(update.text)
            status_ready.set()

    fake_openai.fail(
        402, "insufficient_balance", when=lambda body: body["model"] == "deepseek-flash"
    )
    fake_openai.reply(
        '{"status": "is checking module state"}',
        when=lambda body: is_status_call(body) and body["model"] == "gpt-6-luna",
    )

    with closing(connect()) as connection:
        _seed_code_session(
            connection,
            "code-status-1",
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
            on_status=on_status,
        )
        mid = add_message(
            connection, "code-status-1", Message("user", "Check module state"), now=NOW.timestamp()
        )
        task = tasks.begin(
            connection,
            session_id="code-status-1",
            message_id=mid,
            instruction="Check module state",
            trigger="chat",
            toolset="code",
            owner="owner",
            now=NOW.timestamp(),
        )
        agent.status_lines.start(task)
        await asyncio.wait_for(status_ready.wait(), timeout=HANG_GUARD)
        agent.status_lines.finish(task)
        await agent.aclose()

    assert statuses == ["is checking module state"]
    status_requests = [req for req in fake_openai.side_requests if is_status_call(req)]
    assert len(status_requests) == 1
    assert status_requests[0]["model"] == "gpt-6-luna"


def _init_repo(workspace: Path) -> None:
    workspace.mkdir()
    subprocess.run(["git", "init"], cwd=workspace, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "dev@example.com"],
        cwd=workspace,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Dev"], cwd=workspace, check=True, capture_output=True
    )
    (workspace / "app.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=workspace, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=workspace, check=True, capture_output=True)


async def test_engine_machine_id_session_archives_segments_and_captures_local_checkpoints(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "engine-repo"
    _init_repo(workspace)

    with closing(connect()) as connection:
        for sid, dev_id in (("code-engine-1", ENGINE_MACHINE_ID), ("code-remote-1", "mac-1")):
            create_session(
                connection,
                sid,
                source="chat",
                model="deepseek-flash",
                now=NOW.timestamp(),
                surface="code",
            )
            code_sessions.upsert(
                connection,
                code_sessions.CodeSession(
                    session_id=sid,
                    workspace_root=str(workspace),
                    branch="main",
                    repo="acme/app",
                    approval_mode="auto",
                    device_id=dev_id,
                    updated_at=NOW.timestamp(),
                ),
            )

        msg = StoredMessage(id=1, message=Message("user", "Earlier turn"))
        archived = await code_run.archive_compacted_segment_async(
            connection, "code-engine-1", [msg]
        )
        assert archived == ".atlas-code/transcripts/segment-001.jsonl"
        assert (workspace / archived).is_file()
        assert code_run.archive_compacted_segment(connection, "code-remote-1", [msg]) is None

        mid = add_message(
            connection, "code-engine-1", Message("user", "Refactor app"), now=NOW.timestamp()
        )
        engine_task = tasks.begin(
            connection,
            session_id="code-engine-1",
            message_id=mid,
            instruction="Refactor app",
            trigger="chat",
            toolset="code",
            owner="owner",
            now=NOW.timestamp(),
        )
        checkpoint = await code_run.capture_local_turn_checkpoint(connection, engine_task)
        assert checkpoint is not None and checkpoint.tree_sha

        rmid = add_message(
            connection, "code-remote-1", Message("user", "Remote edit"), now=NOW.timestamp()
        )
        remote_task = tasks.begin(
            connection,
            session_id="code-remote-1",
            message_id=rmid,
            instruction="Remote edit",
            trigger="chat",
            toolset="code",
            owner="owner",
            now=NOW.timestamp(),
        )
        assert await code_run.capture_local_turn_checkpoint(connection, remote_task) is None
