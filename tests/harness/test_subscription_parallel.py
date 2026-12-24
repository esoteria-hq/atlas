"""Parallel tool-call execution tests for Codex and Claude subscription turns."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas import config
from atlas.config import Efforts, LanguageModelConfig
from atlas.harness import claude_turns, codex_app_server, codex_wire
from atlas.harness.agent import Agent
from atlas.harness.events import MessageComplete, ToolComplete, ToolStart
from atlas.harness.subscription_parallel import collect_codex_burst
from atlas.store.db import connect
from atlas.store.sessions import JsonObject, active_messages
from atlas.tools import declarations
from atlas.tools.declarations import Handler
from tests.fakes.fake_claude import FakeClaude, claude_program
from tests.fakes.fake_claude import Step as ClaudeStep
from tests.fakes.fake_claude import Use as ClaudeUse
from tests.fakes.fake_claude import reviewing as claude_reviewing
from tests.fakes.fake_codex import Call, FakeCodex, Step, codex_program
from tests.fakes.fake_codex import reviewing as codex_reviewing
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.reviewer import allowed

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
MODEL = LanguageModelConfig(
    model="deepseek-flash",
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


@pytest.fixture
def fake_codex(
    isolated_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[FakeCodex]:
    del isolated_home
    monkeypatch.setenv("PATH", f"{codex_program(tmp_path / 'bin').parent}:/usr/bin:/bin")
    config.save_line("model", "chatgpt-subscription")
    fake = FakeCodex()
    fake.fallback(json.dumps(allowed().arguments), when=codex_reviewing)
    codex_app_server.use_server(fake.start)
    yield fake
    codex_app_server.use_server(None)


@pytest.fixture
def fake_claude(
    isolated_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[FakeClaude]:
    del isolated_home
    monkeypatch.setenv("PATH", f"{claude_program(tmp_path / 'bin').parent}:/usr/bin:/bin")
    config.save_line("model", "claude-subscription")
    fake = FakeClaude()
    fake.fallback(json.dumps(allowed().arguments), when=claude_reviewing)
    claude_turns.use_client(fake.connect)
    yield fake
    claude_turns.use_client(None)


def _replace_handler(
    monkeypatch: pytest.MonkeyPatch, name: str, handler: Handler, *, clear_check: bool = True
) -> None:
    tools = declarations._TOOLS  # pyright: ignore[reportPrivateUsage] - replaces a tool's handler in-place for the test
    original = tools[name]
    monkeypatch.setitem(
        tools,
        name,
        replace(original, handler=handler, check_fn=None if clear_check else original.check_fn),
    )


async def test_codex_parallel_reads_execute_concurrently_and_persist_one_assistant_message(
    fake_codex: FakeCodex,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    in_flight = 0
    max_in_flight = 0

    for tool_name in ("SearchEmailThreads", "ListCalendarEvents", "SearchRolodex"):

        async def _handler(args: dict[str, Any], context: Any, *, _name: str = tool_name) -> str:
            nonlocal in_flight, max_in_flight
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            try:
                await asyncio.sleep(0.04)
                return json.dumps({"ok": True, "tool": _name})
            finally:
                in_flight -= 1

        _replace_handler(monkeypatch, tool_name, _handler)

    fake_codex.turn(
        Step(
            Call("SearchEmailThreads", {"query": "acme"}, "c_mail"),
            Call("ListCalendarEvents", {}, "c_cal"),
            Call("SearchRolodex", {"words": "acme"}, "c_rolo"),
        ),
        Step(Call("SendToUser", {"content": "All three checked.", "end_turn": True}, "c_send")),
    )

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run(
            "codex-par-1", "Check mail, calendar, and rolodex.", trigger="chat", toolset="chat"
        )
        starts: list[ToolStart] = []
        completes: list[ToolComplete] = []
        final: MessageComplete | None = None
        async for event in run.events:
            if isinstance(event, ToolStart):
                starts.append(event)
            elif isinstance(event, ToolComplete):
                completes.append(event)
            elif isinstance(event, MessageComplete):
                final = event
        await agent.aclose()

        assert final is not None and final.status == "complete"
        assert max_in_flight == 3
        assert len(fake_codex.runs) == 1
        assert "Call one tool at a time." not in fake_codex.runs[0].prompt
        assert "in parallel" in fake_codex.runs[0].prompt
        assert fake_codex.runs[0].models is not None
        model_entry = fake_codex.runs[0].models["models"][0]
        assert model_entry["use_responses_lite"] is False
        assert model_entry["supports_parallel_tool_calls"] is True
        assert set(fake_codex.runs[0].answers) >= {"c_mail", "c_cal", "c_rolo"}
        assert len([s for s in starts if s.call_id in {"c_mail", "c_cal", "c_rolo"}]) == 3
        assert (
            len([c for c in completes if c.call_id in {"c_mail", "c_cal", "c_rolo"} and c.ok]) == 3
        )

        messages = active_messages(connection, "codex-par-1")
        assistant_batches = [m for m in messages if m.role == "assistant" and m.tool_calls]
        assert [call.call_id for call in assistant_batches[0].tool_calls] == [
            "c_mail",
            "c_cal",
            "c_rolo",
        ]


async def test_codex_parallel_preserves_write_barrier_and_provider_serialization(
    fake_codex: FakeCodex,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events_log: list[str] = []
    in_flight = 0
    max_in_flight = 0

    for tool_name in (
        "SearchEmailThreads",
        "ListCalendarEvents",
        "SearchRolodex",
        "ReadRolodexFile",
    ):

        async def _read_handler(
            args: dict[str, Any], context: Any, *, _name: str = tool_name
        ) -> str:
            nonlocal in_flight, max_in_flight
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            events_log.append(f"start:{_name}")
            try:
                await asyncio.sleep(0.03)
                events_log.append(f"end:{_name}")
                return json.dumps({"ok": True, "tool": _name})
            finally:
                in_flight -= 1

        _replace_handler(monkeypatch, tool_name, _read_handler)

    def _write_handler(args: dict[str, Any], context: Any) -> str:
        assert in_flight == 0, "mutating tool must never overlap with concurrent reads"
        events_log.append("run:UpdateRolodex")
        return json.dumps({"ok": True})

    _replace_handler(monkeypatch, "UpdateRolodex", _write_handler)

    fake_codex.turn(
        Step(
            Call("SearchEmailThreads", {"query": "a"}, "c1"),
            Call("ListCalendarEvents", {}, "c2"),
            Call("UpdateRolodex", {"action": "log", "heading": "Check", "body": "Barrier"}, "c3"),
            Call("SearchRolodex", {"words": "b"}, "c4"),
            Call("ReadRolodexFile", {"path": "index.md"}, "c5"),
        ),
        Step(Call("SendToUser", {"content": "Done.", "end_turn": True}, "c6")),
    )

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("codex-barrier-1", "Read, write, read.", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()

    write_pos = events_log.index("run:UpdateRolodex")
    assert max_in_flight == 2
    assert events_log.index("end:SearchEmailThreads") < write_pos
    assert events_log.index("end:ListCalendarEvents") < write_pos
    assert write_pos < events_log.index("start:SearchRolodex")
    assert write_pos < events_log.index("start:ReadRolodexFile")


async def test_codex_same_provider_reads_stay_serialized(
    fake_codex: FakeCodex,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    in_flight = 0
    max_in_flight = 0

    for tool_name in ("SearchEmailThreads", "ReadEmailThread"):

        async def _mail_handler(
            args: dict[str, Any], context: Any, *, _name: str = tool_name
        ) -> str:
            nonlocal in_flight, max_in_flight
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            try:
                await asyncio.sleep(0.03)
                return json.dumps({"ok": True, "tool": _name})
            finally:
                in_flight -= 1

        _replace_handler(monkeypatch, tool_name, _mail_handler)

    fake_codex.turn(
        Step(
            Call("SearchEmailThreads", {"query": "a"}, "c_m1"),
            Call("ReadEmailThread", {"thread_id": "t1"}, "c_m2"),
        ),
        Step(Call("SendToUser", {"content": "Mail checked.", "end_turn": True}, "c_m3")),
    )

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("codex-mail-1", "Check two mail calls.", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()

    assert max_in_flight == 1


async def test_codex_ends_run_mid_burst_skips_trailing_calls_cleanly(
    fake_codex: FakeCodex,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran: list[str] = []

    async def _rolo_handler(args: dict[str, Any], context: Any) -> str:
        ran.append("SearchRolodex")
        return json.dumps({"ok": True})

    _replace_handler(monkeypatch, "SearchRolodex", _rolo_handler)

    fake_codex.turn(
        Step(
            Call("SendToUser", {"content": "Final answer.", "end_turn": True}, "c_end"),
            Call("SearchRolodex", {"words": "never"}, "c_after"),
        ),
    )

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("codex-end-1", "Answer now.", trigger="chat", toolset="chat")
        final: MessageComplete | None = None
        async for event in run.events:
            if isinstance(event, MessageComplete):
                final = event
        await agent.aclose()

        assert final is not None and final.status == "complete"
        assert ran == []
        tool_msgs = {
            m.tool_call_id: m.content
            for m in active_messages(connection, "codex-end-1")
            if m.role == "tool"
        }
        assert "c_end" in tool_msgs and "c_after" in tool_msgs
        assert (
            "not run" in tool_msgs["c_after"].lower() or "skipped" in tool_msgs["c_after"].lower()
        )


def test_codex_opening_encourages_parallel_reads_by_default() -> None:
    assert "Call one tool at a time." not in codex_wire.opening()
    assert "in parallel" in codex_wire.opening()


async def test_claude_parallel_reads_have_readonly_annotations_and_execute_concurrently(
    fake_claude: FakeClaude,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    in_flight = 0
    max_in_flight = 0

    for tool_name in ("SearchEmailThreads", "ListCalendarEvents", "SearchRolodex"):

        async def _handler(args: dict[str, Any], context: Any, *, _name: str = tool_name) -> str:
            nonlocal in_flight, max_in_flight
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            try:
                await asyncio.sleep(0.04)
                return json.dumps({"ok": True, "tool": _name})
            finally:
                in_flight -= 1

        _replace_handler(monkeypatch, tool_name, _handler)

    fake_claude.turn(
        ClaudeStep(
            ClaudeUse("mcp__atlas__SearchEmailThreads", {"query": "acme"}, "toolu_mail"),
            ClaudeUse("mcp__atlas__ListCalendarEvents", {}, "toolu_cal"),
            ClaudeUse("mcp__atlas__SearchRolodex", {"words": "acme"}, "toolu_rolo"),
        ),
        ClaudeStep(
            ClaudeUse(
                "mcp__atlas__SendToUser",
                {"content": "All three checked.", "end_turn": True},
                "toolu_send",
            )
        ),
    )

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run(
            "claude-par-1", "Check mail, calendar, and rolodex.", trigger="chat", toolset="chat"
        )
        final: MessageComplete | None = None
        async for event in run.events:
            if isinstance(event, MessageComplete):
                final = event
        await agent.aclose()

        assert final is not None and final.status == "complete"
        assert max_in_flight == 3
        assert len(fake_claude.sessions) == 1
        session = fake_claude.sessions[0]
        assert "Call one tool at a time." not in session.prompt
        assert "in parallel" in session.prompt
        assert {"SearchEmailThreads", "ListCalendarEvents", "SearchRolodex"} <= set(
            session.read_only_tools
        )
        assert "SendToUser" not in session.read_only_tools
        assert "UpdateRolodex" not in session.read_only_tools
        assert "Skill" not in session.read_only_tools
        assert set(session.answers) >= {"toolu_mail", "toolu_cal", "toolu_rolo"}


async def test_claude_parallel_preserves_write_barrier(
    fake_claude: FakeClaude,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events_log: list[str] = []
    in_flight = 0
    max_in_flight = 0

    for tool_name in (
        "SearchEmailThreads",
        "ListCalendarEvents",
        "SearchRolodex",
        "ReadRolodexFile",
    ):

        async def _read_handler(
            args: dict[str, Any], context: Any, *, _name: str = tool_name
        ) -> str:
            nonlocal in_flight, max_in_flight
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            events_log.append(f"start:{_name}")
            try:
                await asyncio.sleep(0.03)
                events_log.append(f"end:{_name}")
                return json.dumps({"ok": True, "tool": _name})
            finally:
                in_flight -= 1

        _replace_handler(monkeypatch, tool_name, _read_handler)

    def _write_handler(args: dict[str, Any], context: Any) -> str:
        assert in_flight == 0, "mutating tool must never overlap with concurrent reads"
        events_log.append("run:UpdateRolodex")
        return json.dumps({"ok": True})

    _replace_handler(monkeypatch, "UpdateRolodex", _write_handler)

    fake_claude.turn(
        ClaudeStep(
            ClaudeUse("mcp__atlas__SearchEmailThreads", {"query": "a"}, "t1"),
            ClaudeUse("mcp__atlas__ListCalendarEvents", {}, "t2"),
            ClaudeUse(
                "mcp__atlas__UpdateRolodex",
                {"action": "log", "heading": "Check", "body": "Barrier"},
                "t3",
            ),
            ClaudeUse("mcp__atlas__SearchRolodex", {"words": "b"}, "t4"),
            ClaudeUse("mcp__atlas__ReadRolodexFile", {"path": "index.md"}, "t5"),
        ),
        ClaudeStep(
            ClaudeUse("mcp__atlas__SendToUser", {"content": "Done.", "end_turn": True}, "t6")
        ),
    )

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("claude-barrier-1", "Read, write, read.", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()

    write_pos = events_log.index("run:UpdateRolodex")
    assert max_in_flight == 2
    assert events_log.index("end:SearchEmailThreads") < write_pos
    assert events_log.index("end:ListCalendarEvents") < write_pos
    assert write_pos < events_log.index("start:SearchRolodex")
    assert write_pos < events_log.index("start:ReadRolodexFile")


async def test_claude_same_provider_reads_stay_serialized(
    fake_claude: FakeClaude,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    in_flight = 0
    max_in_flight = 0

    for tool_name in ("SearchEmailThreads", "ReadEmailThread"):

        async def _mail_handler(
            args: dict[str, Any], context: Any, *, _name: str = tool_name
        ) -> str:
            nonlocal in_flight, max_in_flight
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            try:
                await asyncio.sleep(0.03)
                return json.dumps({"ok": True, "tool": _name})
            finally:
                in_flight -= 1

        _replace_handler(monkeypatch, tool_name, _mail_handler)

    fake_claude.turn(
        ClaudeStep(
            ClaudeUse("mcp__atlas__SearchEmailThreads", {"query": "a"}, "tm1"),
            ClaudeUse("mcp__atlas__ReadEmailThread", {"thread_id": "t1"}, "tm2"),
        ),
        ClaudeStep(
            ClaudeUse(
                "mcp__atlas__SendToUser", {"content": "Mail checked.", "end_turn": True}, "tm3"
            )
        ),
    )

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("claude-mail-1", "Check two mail calls.", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()

    assert max_in_flight == 1


class _TimedServer:
    """Scripted AppServer yielding `(delay_seconds, message)` pairs in order."""

    def __init__(self, items: list[tuple[float, JsonObject | None]]) -> None:
        self._items = iter(items)

    async def send(self, message: JsonObject) -> None:
        del message

    async def receive(self) -> JsonObject | None:
        try:
            delay, message = next(self._items)
        except StopIteration:
            return None
        if delay > 0:
            await asyncio.sleep(delay)
        return message

    async def close(self) -> None:
        return None


async def test_collect_codex_burst_coalesces_streamed_calls_within_idle_window() -> None:
    moderation: JsonObject = {
        "jsonrpc": "2.0",
        "method": "turn/moderationMetadata",
        "params": {"turnId": "t1"},
    }
    server = _TimedServer(
        [
            (
                0.025,
                {
                    "jsonrpc": "2.0",
                    "method": "item/started",
                    "params": {"turnId": "t1", "item": {"type": "dynamicToolCall"}},
                },
            ),
            (
                0.005,
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "item/tool/call",
                    "params": {"callId": "c2", "tool": "ReadRolodexFile", "arguments": {}},
                },
            ),
            (
                0.035,
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "item/tool/call",
                    "params": {"callId": "c3", "tool": "ReadRolodexFile", "arguments": {}},
                },
            ),
            (
                0.03,
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "item/tool/call",
                    "params": {"callId": "c4", "tool": "ReadRolodexFile", "arguments": {}},
                },
            ),
            (0.01, moderation),
        ]
    )
    connection = codex_app_server.Connection(server)
    first: tuple[object, JsonObject] = (
        1,
        {"callId": "c1", "tool": "ReadRolodexFile", "arguments": {}},
    )

    burst = await collect_codex_burst(
        connection,
        first,
        matches_turn=lambda msg: msg.get("params", {}).get("turnId") == "t1",
    )

    assert [req_id for req_id, _ in burst] == [1, 2, 3, 4]
    assert [params["callId"] for _, params in burst] == ["c1", "c2", "c3", "c4"]
    assert await connection.next() == moderation
    await connection.cancel_pending()


def test_pre_step_abort_yields_for_restart_when_lease_expires() -> None:
    from atlas.harness.call_so_far import SoFar
    from atlas.harness.compression import Compressor
    from atlas.harness.control import RunControl
    from atlas.harness.loop import RunContext
    from atlas.harness.openai_transport import OpenAITransport
    from atlas.harness.subscription_turn_common import pre_step_abort
    from atlas.memory.store import MemoryStore
    from atlas.store import tasks
    from atlas.store.sessions import Message, ToolCall, add_message, create_session
    from atlas.store.usage import Usage
    from atlas.tools.registry import ToolContext
    from atlas.tools.tool_context import RunContext as ToolRunContext

    with closing(connect()) as connection:
        session_id = "sub-lease-expire"
        started_at = NOW.timestamp()
        create_session(
            connection, session_id, source="chat", model="deepseek-flash", now=started_at
        )
        msg_id = add_message(connection, session_id, Message("user", "Check"), now=started_at)
        task = tasks.begin(
            connection,
            session_id=session_id,
            message_id=msg_id,
            instruction="Check",
            trigger="chat",
            toolset="chat",
            owner="owner-1",
            now=started_at,
        )
        expired_at = datetime.fromtimestamp(task.lease_until + 60.0, tz=UTC)
        transport = OpenAITransport(None, model="deepseek-flash", profile="dana")
        run = RunContext(
            connection=connection,
            transport=transport,
            session_id=session_id,
            instructions="Base",
            tools=[],
            effort="high",
            clock=lambda: expired_at,
            zone=None,
            tool_context=ToolContext(
                database=connection,
                memory=MemoryStore(),
                session_id=session_id,
                clock=lambda: expired_at,
                run_state=ToolRunContext(task=task),
            ),
            control=RunControl(),
            compressor=Compressor(
                connection,
                transport,
                threshold_tokens=200_000,
                effort="high",
                clock=lambda: expired_at,
                rebuild_prompt=lambda _sid: "Base",
            ),
        )
        pending = ToolCall("call-1", "SearchEmailThreads", '{"query":"acme"}')

        events = pre_step_abort(run, pending, SoFar("deepseek-flash"), Usage())

        assert events is not None
        assert run.control.restart_requested and not run.control.stop_requested
        complete = next(e for e in events if isinstance(e, MessageComplete))
        assert complete.status == "yielded"
        assert complete.restarting is True
        tool_done = next(e for e in events if isinstance(e, ToolComplete))
        assert "restarted" in tool_done.summary.lower()
