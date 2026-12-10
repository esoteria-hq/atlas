"""Regression tests for Python engine Compose bugs (Unit 1)."""

import asyncio
import base64
from collections.abc import AsyncIterator, Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from atlas.api.live_sessions import LiveSessions
from atlas.config import Efforts, LanguageModelConfig
from atlas.harness import claude_turns, codex_app_server, loop
from atlas.harness.agent import Agent, Run
from atlas.harness.chat_instructions import ChatFacts
from atlas.harness.control import RunControl
from atlas.harness.events import MessageComplete, MessageDelta, RunEvent, ToolStart
from atlas.harness.prompt import build_system_prompt
from atlas.store import model_keys
from atlas.store.db import connect
from atlas.store.event_numbers import StoredEventNumbers
from atlas.store.run_kind import RunKind
from atlas.store.sessions import create_session
from atlas.tools.registry import defined_tools, tools_in
from tests.fakes.fake_claude import FakeClaude, Use
from tests.fakes.fake_claude import Step as ClaudeStep
from tests.fakes.fake_codex import Call, FakeCodex
from tests.fakes.fake_codex import Step as CodexStep
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.holds import Hold

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)
REFUSAL = "Dan Ortiz is left out of every draft. Atlas won't draft to them."
ASK_WHICH = {
    "questions": [
        {
            "question": "Which date works best?",
            "options": ["Thursday", "Friday"],
        }
    ]
}


def _model() -> LanguageModelConfig:
    return LanguageModelConfig(
        model="gpt-6-luna",
        effort=Efforts(
            run="high",
            compression_summary="high",
            memory_upkeep="low",
            title="none",
            rolodex="low",
            vision="medium",
        ),
        compress_at_tokens=250_000,
    )


def _refuse_dan(text: str) -> str:
    return REFUSAL if "Dan" in text else text


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeClaude]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    folder = tmp_path / "bin"
    folder.mkdir(exist_ok=True)
    program = folder / "claude"
    program.write_text("#!/bin/sh\n", encoding="utf-8")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    fake = FakeClaude()
    claude_turns.use_client(fake.connect)
    yield fake
    claude_turns.use_client(None)


@pytest.fixture
def fake_codex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeCodex]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    folder = tmp_path / "bin"
    folder.mkdir(exist_ok=True)
    program = folder / "codex"
    program.write_text("#!/bin/sh\n", encoding="utf-8")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")
    fake = FakeCodex()
    codex_app_server.use_server(fake.start)
    yield fake
    codex_app_server.use_server(None)


async def test_multi_step_run_computes_skill_context_prompt_only_before_noted(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0
    real_skill_context = loop.skill_context_prompt

    async def counting_skill_context(*args: Any, **kwargs: Any) -> str:
        nonlocal calls
        calls += 1
        return await real_skill_context(*args, **kwargs)

    monkeypatch.setattr(loop, "skill_context_prompt", counting_skill_context)
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}, call_id="c1"))
    fake_openai.reply("[to read]\nAcme renews in March.")

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run(
            "compose-steps", "When does Acme renew?", trigger="compose", toolset="compose"
        )
        events = [event async for event in run.events]
        await agent.aclose()

    complete = [event for event in events if isinstance(event, MessageComplete)][-1]
    assert complete.text == "Acme renews in March."
    assert calls == 1, f"expected skill_context_prompt once before run.noted, got {calls}"


async def test_refused_compose_draft_clears_to_type_in_loop(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("[to type]\nHi Dan, Thursday works for me.")

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run(
            "compose-refuse-loop",
            "reply to Dan saying Thursday works",
            trigger="compose",
            toolset="compose",
            answer_filter=_refuse_dan,
        )
        events = [event async for event in run.events]
        await agent.aclose()

    complete = [event for event in events if isinstance(event, MessageComplete)][-1]
    assert complete.text == REFUSAL
    assert complete.to_type is False


async def test_refused_compose_draft_clears_to_type_on_claude_subscription(
    fake_openai: FakeOpenAI, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(ClaudeStep("[to type]\nHi Dan, Thursday works for me."))

    with closing(connect()) as connection:
        model_keys.choose_subscription(connection, "claude", now=NOW.timestamp())
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run(
            "compose-refuse-claude",
            "reply to Dan saying Thursday works",
            trigger="compose",
            toolset="compose",
            answer_filter=_refuse_dan,
        )
        events = [event async for event in run.events]
        await agent.aclose()

    complete = [event for event in events if isinstance(event, MessageComplete)][-1]
    assert complete.text == REFUSAL
    assert complete.to_type is False


async def test_refused_compose_draft_clears_to_type_on_codex_subscription(
    fake_openai: FakeOpenAI, fake_codex: FakeCodex
) -> None:
    fake_codex.turn(CodexStep("[to type]\nHi Dan, Thursday works for me."))

    with closing(connect()) as connection:
        model_keys.choose_subscription(connection, "chatgpt", now=NOW.timestamp())
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run(
            "compose-refuse-codex",
            "reply to Dan saying Thursday works",
            trigger="compose",
            toolset="compose",
            answer_filter=_refuse_dan,
        )
        events = [event async for event in run.events]
        await agent.aclose()

    complete = [event for event in events if isinstance(event, MessageComplete)][-1]
    assert complete.text == REFUSAL
    assert complete.to_type is False


async def test_claude_tool_ended_compose_run_strips_marker_and_filters_draft(
    fake_openai: FakeOpenAI, fake_claude: FakeClaude
) -> None:
    fake_claude.turn(
        ClaudeStep(
            "[to read]\nOne quick question first.",
            Use("mcp__atlas__AskUserQuestion", ASK_WHICH),
        )
    )
    fake_claude.turn(
        ClaudeStep(
            "[to type]\nHi Dan, Thursday works for me.",
            Use("mcp__atlas__AskUserQuestion", ASK_WHICH),
        )
    )

    with closing(connect()) as connection:
        model_keys.choose_subscription(connection, "claude", now=NOW.timestamp())
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run_read = agent.run(
            "compose-claude-end-read",
            "reply to Priya",
            trigger="compose",
            toolset="compose",
            answer_filter=_refuse_dan,
        )
        read_complete = [
            event
            for event in [ev async for ev in run_read.events]
            if isinstance(event, MessageComplete)
        ][-1]
        run_refused = agent.run(
            "compose-claude-end-refused",
            "reply to Dan",
            trigger="compose",
            toolset="compose",
            answer_filter=_refuse_dan,
        )
        refused_complete = [
            event
            for event in [ev async for ev in run_refused.events]
            if isinstance(event, MessageComplete)
        ][-1]
        await agent.aclose()

    assert read_complete.text == "One quick question first."
    assert read_complete.to_type is False
    assert refused_complete.text == REFUSAL
    assert refused_complete.to_type is False


async def test_codex_tool_ended_compose_run_strips_marker_and_filters_draft(
    fake_openai: FakeOpenAI, fake_codex: FakeCodex
) -> None:
    fake_codex.turn(
        CodexStep(
            "[to read]\nOne quick question first.",
            Call("AskUserQuestion", ASK_WHICH),
        )
    )
    fake_codex.turn(
        CodexStep(
            "[to type]\nHi Dan, Thursday works for me.",
            Call("AskUserQuestion", ASK_WHICH),
        )
    )

    with closing(connect()) as connection:
        model_keys.choose_subscription(connection, "chatgpt", now=NOW.timestamp())
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run_read = agent.run(
            "compose-codex-end-read",
            "reply to Priya",
            trigger="compose",
            toolset="compose",
            answer_filter=_refuse_dan,
        )
        read_complete = [
            event
            for event in [ev async for ev in run_read.events]
            if isinstance(event, MessageComplete)
        ][-1]
        run_refused = agent.run(
            "compose-codex-end-refused",
            "reply to Dan",
            trigger="compose",
            toolset="compose",
            answer_filter=_refuse_dan,
        )
        refused_complete = [
            event
            for event in [ev async for ev in run_refused.events]
            if isinstance(event, MessageComplete)
        ][-1]
        await agent.aclose()

    assert read_complete.text == "One quick question first."
    assert read_complete.to_type is False
    assert refused_complete.text == REFUSAL
    assert refused_complete.to_type is False


async def test_claude_stopped_compose_run_strips_marker_and_filters_draft(
    fake_openai: FakeOpenAI, fake_claude: FakeClaude
) -> None:
    hold = Hold()
    fake_claude.turn(
        ClaudeStep("[to type]\nHi Dan, Thursday works for me."),
        ClaudeStep(hold, "never reached"),
    )

    with closing(connect()) as connection:
        model_keys.choose_subscription(connection, "claude", now=NOW.timestamp())
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run(
            "compose-claude-stop",
            "reply to Dan",
            trigger="compose",
            toolset="compose",
            answer_filter=_refuse_dan,
        )

        async def stop_when_held() -> None:
            try:
                await asyncio.to_thread(hold.wait_reached)
                run.control.stop()
            finally:
                hold.release()

        stopper = asyncio.create_task(stop_when_held())
        events = [event async for event in run.events]
        await stopper
        await agent.aclose()

    complete = [event for event in events if isinstance(event, MessageComplete)][-1]
    assert complete.status == "interrupted"
    assert complete.text == REFUSAL


async def test_codex_stopped_compose_run_strips_marker_and_filters_draft(
    fake_openai: FakeOpenAI, fake_codex: FakeCodex
) -> None:
    hold = Hold()
    fake_codex.turn(
        CodexStep("[to type]\nHi Dan, Thursday works for me."),
        CodexStep(hold, "never reached"),
    )

    with closing(connect()) as connection:
        model_keys.choose_subscription(connection, "chatgpt", now=NOW.timestamp())
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run(
            "compose-codex-stop",
            "reply to Dan",
            trigger="compose",
            toolset="compose",
            answer_filter=_refuse_dan,
        )

        async def stop_when_held() -> None:
            try:
                await asyncio.to_thread(hold.wait_reached)
                run.control.stop()
            finally:
                hold.release()

        stopper = asyncio.create_task(stop_when_held())
        events = [event async for event in run.events]
        await stopper
        await agent.aclose()

    complete = [event for event in events if isinstance(event, MessageComplete)][-1]
    assert complete.status == "interrupted"
    assert complete.text == REFUSAL


def test_slim_compose_prompt_lists_omitted_core_tools_in_dynamic_catalog() -> None:
    names = frozenset(tools_in("compose"))
    omitted_in_slim = (defined_tools("compose", "full") - defined_tools("compose", "slim")) & names
    assert omitted_in_slim, "compose slim should omit some full core tools"

    prompt = build_system_prompt(
        kind=RunKind("compose", "compose"),
        trigger="compose",
        model="gpt-6-luna",
        started_at=NOW,
        zone=ZoneInfo("UTC"),
        tool_names=names,
        size="slim",
        chat_facts=ChatFacts(),
    )

    catalog = prompt.split("<dynamic_tool_catalog>", 1)[1].split("</dynamic_tool_catalog>", 1)[0]
    missing = sorted(tool for tool in omitted_in_slim if tool not in catalog)
    assert not missing, f"slim Compose dynamic_tool_catalog omitted core tools: {missing}"


async def test_quiet_compose_inflight_skips_suppressed_message_deltas() -> None:
    gate = asyncio.Event()
    reached = asyncio.Event()

    async def quiet_events() -> AsyncIterator[RunEvent]:
        yield MessageDelta("Checking your email first.")
        yield ToolStart("call-1", "SearchPastChats", {"query": "Acme"}, at=NOW.timestamp())
        reached.set()
        await gate.wait()
        yield MessageComplete("complete", "Acme renews in March.")

    async def loud_events() -> AsyncIterator[RunEvent]:
        yield MessageDelta("Visible stream.")
        reached.set()
        await gate.wait()
        yield MessageComplete("complete", "Visible stream.")

    with closing(connect()) as database:
        create_session(database, "compose-quiet", source="compose", model="gpt-6-luna", now=1.0)
        create_session(database, "chat-loud", source="chat", model="gpt-6-luna", now=1.0)
        live_sessions = LiveSessions(numbers=StoredEventNumbers(database))

        quiet_session = live_sessions.open("compose-quiet")
        quiet_session.start_run(
            "when does Acme renew?",
            Run(1, quiet_events(), RunControl(), quiet=True),
        )
        await reached.wait()
        quiet_snapshot = quiet_session.inflight
        gate.set()
        await quiet_session.wait_run()

        assert quiet_snapshot is not None
        assert quiet_snapshot.text == ""
        assert quiet_snapshot.parts == []
        assert quiet_snapshot.call_ids == ["call-1"]

        gate.clear()
        reached.clear()
        loud_session = live_sessions.open("chat-loud")
        loud_session.start_run(
            "say hello",
            Run(2, loud_events(), RunControl(), quiet=False),
        )
        await reached.wait()
        loud_snapshot = loud_session.inflight
        gate.set()
        await loud_session.wait_run()
        await live_sessions.aclose()

        assert loud_snapshot is not None
        assert loud_snapshot.text == "Visible stream."
