"""Tests for Atlas Code remote-device parity across Python harness modules:
remote turn checkpoints, remote CodeAdvisor live diff + instructions, remote pre-compaction
transcript archiving, remote isolated worktree subagents, and Agent device wiring."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness import code_remote_prompt, code_run
from atlas.harness.agent import Agent
from atlas.harness.code_advisor import AdvisorRuntime, ask_code_advisor
from atlas.harness.compression import Compressor
from atlas.harness.control import RunControl
from atlas.harness.delegation import Delegations
from atlas.harness.events import MessageComplete, RunEvent
from atlas.harness.loop import RunContext
from atlas.harness.openai_transport import OpenAITransport
from atlas.harness.prompt import Trigger
from atlas.memory.store import MemoryStore
from atlas.pictures import Picture
from atlas.store import code_checkpoints, code_sessions, tasks
from atlas.store.code_sessions import CodeSession
from atlas.store.db import connect
from atlas.store.sessions import Message, active_history, add_message, create_session
from atlas.tools.registry import (
    CatalogContext,
    DeviceLine,
    SubagentType,
    ToolContext,
    tools_in,
)
from atlas.tools.registry import (
    RunContext as ToolRunContext,
)
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)


@dataclass(frozen=True)
class _FakeAnswer:
    device_id: str
    device_name: str
    result: dict[str, Any]


class _FakeDevices:
    """Minimal DeviceLine double recording asks and returning handler outputs."""

    def __init__(
        self,
        handler: Callable[[str, dict[str, Any], str | None], dict[str, Any]],
    ) -> None:
        self._handler = handler
        self.calls: list[tuple[str, str, dict[str, Any], str | None, bool]] = []

    async def ask(
        self,
        connector: str,
        method: str,
        params: dict[str, Any],
        *,
        within_s: float,
        stopped: asyncio.Event | None = None,
        device_id: str | None = None,
        changes: bool = True,
        any_switch: bool = False,
    ) -> _FakeAnswer:
        del within_s, stopped, any_switch
        self.calls.append((connector, method, dict(params), device_id, changes))
        result = self._handler(method, params, device_id)
        return _FakeAnswer(device_id or "remote-1", "Linux Node", result)


def _seed_remote_session(
    connection: sqlite3.Connection,
    session_id: str,
    *,
    device_id: str = "node-linux-1",
    workspace_root: str = "/home/dev/app",
    approval_mode: str = "ask",
    advisor_model: str | None = "gpt-5.6-luna",
) -> tasks.Task:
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
            workspace_root=workspace_root,
            device_id=device_id,
            branch="main",
            repo="acme/app",
            approval_mode=cast(Any, approval_mode),
            advisor_model=advisor_model,
            updated_at=NOW.timestamp(),
        ),
    )
    msg_id = add_message(
        connection, session_id, Message("user", "Fix remote bug"), now=NOW.timestamp()
    )
    return tasks.begin(
        connection,
        session_id=session_id,
        message_id=msg_id,
        instruction="Fix remote bug",
        trigger="chat",
        toolset="code",
        owner="owner",
        now=NOW.timestamp(),
    )


def _model_config(name: str = "gpt-6-luna") -> LanguageModelConfig:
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


def _build_remote_turn_ctx(
    connection: sqlite3.Connection,
    fake_openai: FakeOpenAI,
    devices: _FakeDevices,
    session_id: str,
) -> RunContext:
    transport = OpenAITransport(
        fake_openai.client(),
        model="gpt-6-luna",
        profile="dev",
        database=connection,
        clock=lambda: NOW,
    )
    compressor = Compressor(
        connection,
        transport,
        threshold_tokens=100_000,
        effort="high",
        clock=lambda: NOW,
        rebuild_prompt=lambda _sid: "rebuilt",
        devices=cast(DeviceLine, devices),
    )
    return RunContext(
        connection,
        transport,
        session_id,
        "initial prompt",
        [],
        "high",
        lambda: NOW,
        None,
        ToolContext(session_id, MemoryStore(), connection),
        RunControl(),
        compressor,
    )


async def test_remote_turn_checkpoints_run_every_fresh_turn_while_hydration_runs_once(
    fake_openai: FakeOpenAI,
) -> None:
    sha_counter = 0

    def handler(method: str, params: dict[str, Any], device_id: str | None) -> dict[str, Any]:
        nonlocal sha_counter
        assert device_id == "node-linux-1"
        if method == "code.git_context":
            return {
                "root": params["workspace"],
                "branch": "feature/remote",
                "head": "abc1234",
                "dirty": True,
                "status_summary": " M app.py",
                "instruction_files": {"AGENTS.md": "Run pytest on Linux."},
            }
        if method == "code.skills":
            return {"categories": [], "skills": [], "total_skills": 0}
        if method == "code.checkpoint_snapshot":
            sha_counter += 1
            return {"tree_sha": f"{sha_counter:040x}"}
        raise AssertionError(f"unexpected method {method}")

    devices = _FakeDevices(handler)

    async def fake_run_turns(_ctx: RunContext) -> AsyncGenerator[RunEvent]:
        yield MessageComplete("complete", "done")

    with closing(connect()) as connection:
        task1 = _seed_remote_session(connection, "s-remote-ckpt")
        ctx = _build_remote_turn_ctx(connection, fake_openai, devices, "s-remote-ckpt")
        hydrated: set[str] = set()

        async def _run(task: tasks.Task) -> None:
            hyd = code_remote_prompt.RemoteHydration(
                cast(DeviceLine, devices), hydrated, task, ("CodeRead",), "gpt-6-luna"
            )
            evs = [
                ev
                async for ev in code_remote_prompt.stream_hydrated_turns(fake_run_turns, ctx, hyd)
            ]
            assert isinstance(evs[-1], MessageComplete)

        await _run(task1)
        assert "s-remote-ckpt" in hydrated

        msg2 = add_message(
            connection, "s-remote-ckpt", Message("user", "Second turn"), now=NOW.timestamp() + 10
        )
        task2 = tasks.begin(
            connection,
            session_id="s-remote-ckpt",
            message_id=msg2,
            instruction="Second turn",
            trigger="chat",
            toolset="code",
            owner="owner",
            now=NOW.timestamp() + 10,
        )
        await _run(task2)
        await _run(replace(task2, iterations=2))

        plan_task = _seed_remote_session(connection, "s-remote-plan", approval_mode="plan")
        assert (
            await code_run.capture_remote_turn_checkpoint(
                connection, cast(DeviceLine, devices), plan_task
            )
            is None
        )

        recorded = code_checkpoints.list_for_session(connection, "s-remote-ckpt")
        assert [c.turn_index for c in recorded] == [2, 1]
        assert recorded[0].tree_sha == f"{2:040x}" and recorded[0].label == "Second turn"
        assert recorded[1].tree_sha == f"{1:040x}" and recorded[1].label == "Fix remote bug"

    methods = [call[1] for call in devices.calls]
    assert methods.count("code.git_context") == 1
    assert methods.count("code.skills") == 1
    assert methods.count("code.checkpoint_snapshot") == 2


async def test_remote_code_advisor_fetches_live_diff_and_instructions_with_fallback(
    fake_openai: FakeOpenAI,
) -> None:
    def ok_handler(method: str, params: dict[str, Any], device_id: str | None) -> dict[str, Any]:
        assert device_id == "node-linux-1"
        assert params["workspace"] == "/home/dev/app"
        if method == "code.diff_snapshot":
            return {
                "branch": "fix/remote-diff",
                "status_short": " M solver.py",
                "diff": "diff --git a/solver.py b/solver.py\n-return 1\n+return 2\n",
                "truncated": False,
            }
        if method == "code.git_context":
            return {
                "root": "/home/dev/app",
                "branch": "fix/remote-diff",
                "instruction_files": {
                    "AGENTS.md": "Always test on remote Linux.",
                    "CLAUDE.md": "Prefer small pure functions.",
                },
            }
        raise AssertionError(f"unexpected method {method}")

    devices = _FakeDevices(ok_handler)
    fake_openai.reply("Looks solid on remote diff.")
    fake_openai.reply("Fallback review without diff.")

    with closing(connect()) as connection:
        _seed_remote_session(connection, "s-remote-adv")
        primary = OpenAITransport(
            fake_openai.client(),
            model="gpt-6-luna",
            profile="dev",
            database=connection,
            clock=lambda: NOW,
        )
        reviewer = OpenAITransport(
            fake_openai.client(),
            model="gpt-5.6-luna",
            profile="dev",
            database=connection,
            clock=lambda: NOW,
        )
        runtime = AdvisorRuntime(
            connection,
            lambda m: reviewer if m == "gpt-5.6-luna" else primary,
            primary,
            lambda: NOW,
            devices=cast(DeviceLine, devices),
        )
        reply = await ask_code_advisor(
            runtime, "s-remote-adv", "Audit the remote fix.", phase="verify"
        )
        assert "Looks solid" in reply.guidance

        # Graceful fallback when remote device raises RuntimeError.
        def failing_handler(
            _method: str, _params: dict[str, Any], _dev: str | None
        ) -> dict[str, Any]:
            raise RuntimeError("device offline")

        fallback_runtime = AdvisorRuntime(
            connection,
            lambda m: reviewer if m == "gpt-5.6-luna" else primary,
            primary,
            lambda: NOW,
            devices=cast(DeviceLine, _FakeDevices(failing_handler)),
        )
        fallback_reply = await ask_code_advisor(
            fallback_runtime, "s-remote-adv", "Review even while offline.", phase="working"
        )
        assert "Fallback review" in fallback_reply.guidance

    req = fake_openai.requests[0]
    prefix_text = json.dumps(req["input"][0])
    query_text = json.dumps(req["input"][2])
    assert "Always test on remote Linux." in prefix_text
    assert "Prefer small pure functions." in prefix_text
    assert "fix/remote-diff" in query_text
    assert "+return 2" in query_text
    assert {call[1] for call in devices.calls} == {"code.diff_snapshot", "code.git_context"}


async def test_remote_pre_compaction_transcript_archiving_end_to_end(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    archived_payloads: list[dict[str, Any]] = []

    def handler(method: str, params: dict[str, Any], device_id: str | None) -> dict[str, Any]:
        assert method == "code.archive_segment"
        assert device_id == "node-linux-1"
        archived_payloads.append(params)
        return {"path": ".atlas-code/transcripts/segment-001.jsonl"}

    devices = _FakeDevices(handler)
    fake_openai.reply(
        "## Summary\nFinished step 1 on remote node.",
        when=lambda _body: True,
    )

    with closing(connect()) as connection:
        _seed_remote_session(connection, "s-remote-compact")
        add_message(
            connection,
            "s-remote-compact",
            Message("assistant", "Checked remote files."),
            now=NOW.timestamp() + 1,
        )
        add_message(
            connection,
            "s-remote-compact",
            Message("user", "Now run tests."),
            now=NOW.timestamp() + 2,
        )
        transport = OpenAITransport(
            fake_openai.client(),
            model="gpt-6-luna",
            profile="dev",
            database=connection,
            clock=lambda: NOW,
        )
        compressor = Compressor(
            connection,
            transport,
            threshold_tokens=1_000,
            effort="high",
            clock=lambda: NOW,
            rebuild_prompt=lambda _sid: "rebuilt prompt",
            devices=cast(DeviceLine, devices),
        )
        plan = compressor.plan("s-remote-compact", overflowed=True)
        assert plan is not None

        compaction = await compressor.compress("s-remote-compact", plan)
        assert compaction is not None
        assert len(archived_payloads) == 1
        assert archived_payloads[0]["workspace"] == "/home/dev/app"
        assert len(archived_payloads[0]["lines"]) >= 1
        first_line = json.loads(archived_payloads[0]["lines"][0])
        assert first_line["role"] == "user"

        history = active_history(connection, "s-remote-compact")
        summary_msg = history[0].message
        assert summary_msg.summary is True
        assert ".atlas-code/transcripts/segment-001.jsonl" in summary_msg.content

        # Local workspace still works via archive_compacted_segment_async.
        local_ws = tmp_path / "local-repo"
        local_ws.mkdir()
        create_session(
            connection, "s-local-arch", source="chat", model="gpt-6-luna", now=NOW.timestamp()
        )
        code_sessions.upsert(
            connection,
            CodeSession(
                session_id="s-local-arch",
                workspace_root=str(local_ws),
                updated_at=NOW.timestamp(),
            ),
        )
        add_message(connection, "s-local-arch", Message("user", "Local turn"), now=NOW.timestamp())
        local_msgs = active_history(connection, "s-local-arch")
        local_path = await code_run.archive_compacted_segment_async(
            connection, "s-local-arch", local_msgs, devices=cast(DeviceLine, devices)
        )
        assert local_path == ".atlas-code/transcripts/segment-001.jsonl"
        assert (local_ws / local_path).is_file()


def _remote_worktree_handler() -> Callable[[str, dict[str, Any], str | None], dict[str, Any]]:
    wt_counter = 0

    def _handle(method: str, params: dict[str, Any], device_id: str | None) -> dict[str, Any]:
        nonlocal wt_counter
        assert device_id == "node-linux-1"
        if method == "code.worktree_create":
            wt_counter += 1
            return {
                "parent_workspace": params["workspace"],
                "worktree_path": f"/home/dev/.atlas-worktrees/app-task-{wt_counter}",
                "branch": f"atlas/task-remote-{wt_counter}",
                "base_head": "1" * 40,
            }
        if method == "code.worktree_finalize":
            changed = params["worktree_path"].endswith("-1")
            return {
                "worktree_path": params["worktree_path"],
                "branch": params["branch"],
                "changed": changed,
                "cleaned": not changed,
                "summary": (
                    "uncommitted changes in 1 file(s): api.py"
                    if changed
                    else "No changes made; removed temporary worktree."
                ),
            }
        raise AssertionError(f"unexpected method {method}")

    return _handle


def _start_child_task(connection: sqlite3.Connection) -> Any:
    def _start(
        session_id: str,
        text: str,
        *,
        trigger: Trigger,
        toolset: str,
        instructions: str,
        model_text: str | None = None,
        parent_id: str,
        delegation_key: str,
        allowed_tools: frozenset[str],
        subagent_type: SubagentType,
        description: str,
        readonly: bool,
        pictures: Sequence[Picture],
    ) -> object:
        del instructions, model_text, allowed_tools, pictures
        msg_id = add_message(connection, session_id, Message("user", text), now=NOW.timestamp())
        return tasks.begin(
            connection,
            session_id=session_id,
            message_id=msg_id,
            instruction=text,
            trigger=trigger,
            toolset=toolset,
            owner="owner",
            now=NOW.timestamp(),
            parent_id=parent_id,
            delegation_key=delegation_key,
            subagent_type=subagent_type,
            description=description,
            readonly=readonly,
        )

    return _start


async def test_remote_isolated_worktree_subagents_create_bind_and_finalize() -> None:
    devices = _FakeDevices(_remote_worktree_handler())
    offered = frozenset(tools_in("code"))

    with closing(connect()) as connection:
        parent = _seed_remote_session(connection, "s-remote-wt", approval_mode="auto")
        delegations = Delegations(
            connection,
            _start_child_task(connection),
            lambda: NOW.timestamp(),
            lambda _tid: None,
            lambda _tid, _txt: None,
        )
        delegations.devices = cast(DeviceLine, devices)

        def _ctx(call_id: str) -> ToolContext:
            return ToolContext(
                session_id=parent.session_id,
                memory=MemoryStore(),
                database=connection,
                clock=lambda: NOW,
                catalog=CatalogContext(offered=offered),
                run_state=ToolRunContext(task=parent, tool_call_id=call_id),
            )

        res1 = json.loads(
            await delegations.invoke(
                "Task",
                {
                    "subagent_type": "executor",
                    "description": "Modify api",
                    "prompt": "Edit api.py",
                    "isolated_worktree": True,
                },
                _ctx("call-1"),
            )
        )
        res2 = json.loads(
            await delegations.invoke(
                "Task",
                {
                    "subagent_type": "executor",
                    "description": "Inspect logs",
                    "prompt": "Check logs",
                    "isolated_worktree": True,
                },
                _ctx("call-2"),
            )
        )
        assert res1["worktree_path"] == "/home/dev/.atlas-worktrees/app-task-1"
        assert res2["worktree_path"] == "/home/dev/.atlas-worktrees/app-task-2"

        child1 = tasks.find(connection, str(res1["subagent_id"]))
        child2 = tasks.find(connection, str(res2["subagent_id"]))
        assert child1 is not None and child2 is not None
        bound1 = code_sessions.get(connection, child1.session_id)
        bound2 = code_sessions.get(connection, child2.session_id)
        assert bound1 is not None and bound1.device_id == "node-linux-1"
        assert bound2 is not None and bound2.device_id == "node-linux-1"

        for child, out in ((child1, "Edited api.py"), (child2, "Checked logs")):
            claimed = tasks.claim(connection, child.id, "owner", now=NOW.timestamp() + 1)
            assert claimed is not None
            assert tasks.finish(
                connection, claimed, "completed", result=out, now=NOW.timestamp() + 2
            )

        checked = json.loads(await delegations.invoke("CheckSubagent", {}, _ctx("call-check")))
        by_id = {item["subagent_id"]: item for item in checked["children"]}
        assert by_id[child1.id]["worktree_changed"] is True
        assert by_id[child1.id]["worktree_cleaned"] is False
        assert code_sessions.get(connection, child1.session_id) is not None
        assert by_id[child2.id]["worktree_changed"] is False
        assert by_id[child2.id]["worktree_cleaned"] is True
        assert code_sessions.get(connection, child2.session_id) is None


async def test_agent_wires_devices_into_delegations_advisor_and_compressor(
    fake_openai: FakeOpenAI,
) -> None:
    devices = _FakeDevices(lambda _m, _p, _d: {})
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model_config(),
            profile="dev",
            clock=lambda: NOW,
            devices=cast(DeviceLine, devices),
        )
        assert agent._delegations.devices is devices  # pyright: ignore[reportPrivateUsage] - test verifies agent constructor wiring
        assert agent._advisor.devices is devices  # pyright: ignore[reportPrivateUsage] - test verifies agent constructor wiring
        assert agent._compressor._devices is devices  # pyright: ignore[reportPrivateUsage] - test verifies agent constructor wiring
        await agent.aclose()
