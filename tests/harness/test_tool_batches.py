"""Parallel read-only tool batching, catalog safety invariants, bounded concurrency, and
end-to-end harness execution."""

import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import aclosing, closing
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.harness.events import MessageComplete, ToolComplete, ToolStart
from atlas.harness.tool_batches import MAX_CONCURRENCY, batches, together
from atlas.store import tasks
from atlas.store.db import connect
from atlas.store.sessions import ToolCall as StoredToolCall
from atlas.store.sessions import active_messages
from atlas.tools import declarations
from atlas.tools.declarations import Handler, OnTheMac, holds
from atlas.tools.registry import (
    DRIVES_THE_USERS_COMPUTER,
    parallel_safe,
    registered_names,
)
from atlas.tools.tool_effects import changes_something
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 10, 7, 0, tzinfo=UTC)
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


def _call(call_id: str, name: str, args: dict[str, Any] | None = None) -> StoredToolCall:
    return StoredToolCall(call_id, name, json.dumps(args or {}))


def _dynamic(call_id: str, namespace: str, tool_name: str, args: dict[str, Any]) -> StoredToolCall:
    return _call(
        call_id,
        "CallDynamicTool",
        {"namespace": namespace, "toolName": tool_name, "arguments": args},
    )


def test_batches_group_read_only_tools_across_apps_and_dynamic_calls() -> None:
    calls = [
        _call("c1", "SearchEmailThreads", {"query": "acme"}),
        _call("c2", "ListCalendarEvents", {}),
        _dynamic("c3", "slack", "SearchSlack", {"query": "acme"}),
        _dynamic("c4", "linear", "SearchLinear", {"query": "acme"}),
        _dynamic("c5", "notion", "SearchNotion", {"query": "acme"}),
        _call("c6", "SearchRolodex", {"query": "acme"}),
        _call("c7", "Read", {"path": "notepad/notes.md"}),
        _call("c8", "SearchPastChats", {"query": "acme"}),
        _call("c9", "WebSearch", {"search_term": "acme"}),
        _call("c10", "WebFetch", {"url": "https://acme.example"}),
        _call("c11", "UpdateOpenItems", {"action": "read"}),
    ]

    grouped = batches(calls)

    assert len(grouped) == 1
    assert [call.call_id for call in grouped[0]] == [call.call_id for call in calls]


def test_batches_isolate_writes_between_read_runs() -> None:
    calls = [
        _call("r1", "SearchEmailThreads", {"query": "a"}),
        _call("r2", "SearchSlack", {"query": "b"}),
        _call("w1", "SendEmail", {"to": ["dana@acme.example"], "subject": "Hi", "body": "Hey"}),
        _call("r3", "ListCalendarEvents", {}),
        _call("r4", "SearchRolodex", {"query": "dana"}),
    ]

    grouped = batches(calls)

    assert [[c.call_id for c in batch] for batch in grouped] == [
        ["r1", "r2"],
        ["w1"],
        ["r3", "r4"],
    ]


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("Shell", {"command": "ls"}),
        ("AwaitShell", {"job_id": "1"}),
        ("OpenUrl", {"url": "https://example.com"}),
        ("ClickElement", {"ref": 1}),
        ("ReadPageElements", {}),
        ("ReadPageText", {}),
        ("Screenshot", {}),
        ("Computer", {"action": "screenshot"}),
        ("WaitForPage", {}),
        ("ManageBrowserTabs", {"action": "list"}),
        ("SendToUser", {"content": "hello", "end_turn": True}),
        ("ReactToMessage", {"emoji": "thumbsup"}),
        ("SetStatus", {"status": "checking"}),
        ("Task", {"subagent_type": "executor", "prompt": "check"}),
        ("CheckSubagent", {"task_id": "t1"}),
        ("AskUserQuestion", {"question": "Which?"}),
        ("AskToConnect", {"connector": "gmail"}),
        ("UpdateMemory", {"action": "write", "content": "likes tea"}),
        ("UpdateRolodex", {"changes": []}),
        ("LeaveRolodexNote", {"about": "Dana"}),
        ("WriteFile", {"path": "notepad/a.md", "content": "x"}),
        ("EditFile", {"path": "notepad/a.md", "old_string": "x", "new_string": "y"}),
        ("DeleteFile", {"path": "a.txt"}),
        ("WriteCanvas", {"title": "t"}),
        ("WriteDoc", {"title": "t"}),
        ("WriteDocument", {"name": "a.pdf"}),
        ("PublishFile", {"path": "a.pdf"}),
        ("SendEmail", {"to": ["a@b.com"]}),
        ("SendSlackMessage", {"channel": "general", "text": "hi"}),
        ("DraftExternalMessage", {"channel": "email"}),
        ("SaveEmailDraft", {"to": ["a@b.com"]}),
        ("CreateLinearIssue", {"title": "bug"}),
        ("EditCalendarEvent", {"event_id": "1"}),
        ("TodoWrite", {"todos": []}),
        ("CodingAgent", {"action": "launch"}),
        ("RunAppAction", {"app": "hubspot", "action": "get"}),
        ("RunGoogleMethod", {"service": "drive", "method": "list"}),
        ("RunMicrosoftMethod", {"service": "mail", "method": "list"}),
        ("RunComputerCommand", {"command": "ls"}),
        ("CheckComputerCommand", {"job_id": "1"}),
        ("StopComputerCommand", {"job_id": "1"}),
        ("ListComputerApps", {}),
        ("ClickInComputerApp", {"app": "Notes"}),
        ("HoverInComputerApp", {"app": "Notes"}),
        ("ScrollInComputerApp", {"app": "Notes"}),
        ("Skill", {"name": "slides"}),
        ("FetchConnectedActivity", {"source": "claude_code"}),
        ("CheckDocument", {"id": "doc-1"}),
        ("CheckGitHubWrite", {"checkout_id": "co-1"}),
        ("DownloadFigmaNode", {"file": "f", "node": "1:1"}),
        ("OpenIMessageAttachment", {"message_guid": "m", "attachment_id": "a"}),
        ("ShowInfoCards", {"cards": []}),
        ("ProposeMailboxRenewal", {}),
        ("StartWakeUp", {"open_item": "oi-1", "why": "due", "area": "none"}),
        ("SubmitUserFact", {"kind": "fact"}),
        ("UpdateRoutineProgress", {"action": "update"}),
        ("UpdateStandingChecks", {"action": "add", "check": "watch"}),
        ("UpdateOpenItems", {"action": "write", "block": "x"}),
        ("UpdateOpenItems", {"action": "close", "id": "oi-1", "why": "done"}),
        ("UpdateOpenItems", {"action": "read", "id": "oi-1"}),
        ("FindPartnerCompanies", {"query": "acme"}),
        ("FindProspects", {"query": "acme"}),
        ("CallDynamicTool", {"namespace": "slack", "toolName": "SearchSlack"}),
        ("UnknownTool", {}),
    ],
)
def test_mutating_stateful_browser_and_control_tools_are_never_parallel_safe(
    name: str, args: dict[str, Any]
) -> None:
    assert not parallel_safe(name, args), f"{name} with {args} must stay sequential"


def test_dynamic_calls_respect_target_safety_and_malformed_json_stays_sequential() -> None:
    calls = [
        _dynamic("ok1", "slack", "SearchSlack", {"query": "a"}),
        _dynamic("ok2", "linear", "SearchLinear", {"query": "b"}),
        _dynamic("mut", "slack", "SendSlackMessage", {"channel": "c", "text": "hi"}),
        _dynamic("mcp", "custom-conn-1", "search", {"q": "a"}),
        StoredToolCall("bad", "SearchEmailThreads", "{not json"),
        _dynamic("ok3", "notion", "SearchNotion", {"query": "c"}),
        _dynamic("ok4", "atlas", "UpdateOpenItems", {"action": "search_closed", "query": "acme"}),
    ]

    grouped = batches(calls)

    assert [[c.call_id for c in batch] for batch in grouped] == [
        ["ok1", "ok2"],
        ["mut"],
        ["mcp"],
        ["bad"],
        ["ok3", "ok4"],
    ]


def test_catalog_invariant_every_parallel_safe_tool_is_pure_read() -> None:
    safe_tools = [name for name in sorted(registered_names()) if parallel_safe(name, {})]

    assert len(safe_tools) >= 80, f"expected broad read-only coverage, got {len(safe_tools)}"
    for name in safe_tools:
        declared = declarations.declared_now(name)
        assert declared is not None, f"{name} must be registered"
        assert not changes_something(name), f"{name} changes something"
        assert declared.lifecycle.ends_run is False, f"{name} can end the run"
        assert declared.lifecycle.waits_on is None, f"{name} can wait on the user"
        assert declared.presentation.screen is None, (
            f"{name} touches a screen ({declared.presentation.screen})"
        )
        assert declared.governance.device != "cloud computer", f"{name} runs on cloud computer"
        assert declared.governance.effects.in_thread is None, f"{name} acts in a thread"
        assert not holds(declared.governance.effects.acts, {}), f"{name} acts"
        assert not holds(declared.lifecycle.in_a_run.progress, {}), f"{name} marks progress"
        assert not declared.lifecycle.in_a_run.speaks, f"{name} speaks"
        assert not declared.lifecycle.in_a_run.honest_waiting, f"{name} honestly waits"
        assert not holds(declared.lifecycle.in_a_run.keeps_records, {}), f"{name} keeps records"
        assert name not in DRIVES_THE_USERS_COMPUTER, f"{name} drives user's computer apps"
        if isinstance(declared.connector.needs, OnTheMac):
            assert declared.connector.needs.connector not in {"mac_apps", "mac_commands"}, (
                f"{name} uses sequential Mac connector {declared.connector.needs.connector}"
            )
        assert not declared.governance.makes_file or name == "WebFetch", f"{name} makes a file"
        assert declared.governance.effects.auto_review is None, f"{name} has auto_review"


async def test_together_caps_concurrency_and_cleans_up_queued_streams_on_cancel() -> None:
    assert MAX_CONCURRENCY >= 4
    active = 0
    peak = 0
    finished: list[int] = []

    async def work(index: int) -> AsyncGenerator[int]:
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(0.02)
            finished.append(index)
            yield index
        finally:
            active -= 1

    seen = [item async for item in together([work(i) for i in range(10)], limit=3)]
    assert peak == 3
    assert sorted(seen) == list(range(10))
    assert sorted(finished) == list(range(10))

    closed: list[int] = []
    started = asyncio.Event()

    async def hanging(index: int) -> AsyncGenerator[int]:
        try:
            started.set()
            yield index
            await asyncio.sleep(30)
        finally:
            closed.append(index)

    stream = together([hanging(i) for i in range(5)], limit=2)
    async with aclosing(stream):
        first = await anext(stream)
        assert first in {0, 1}
        await started.wait()

    assert set(closed).issuperset({0, 1})


async def test_together_propagates_error_after_other_streams_complete() -> None:
    done: list[str] = []

    async def failing() -> AsyncGenerator[str]:
        yield "fail-start"
        raise RuntimeError("boom")

    async def succeeding() -> AsyncGenerator[str]:
        await asyncio.sleep(0.02)
        done.append("ok")
        yield "ok-done"

    collected: list[str] = []
    with pytest.raises(RuntimeError, match="boom"):
        async for item in together([failing(), succeeding()]):
            collected.append(item)

    assert "fail-start" in collected
    assert "ok-done" in collected
    assert done == ["ok"]


async def _collect_run_events(
    agent: Agent, session_id: str, prompt: str
) -> tuple[list[ToolStart], list[ToolComplete], MessageComplete | None]:
    starts: list[ToolStart] = []
    completes: list[ToolComplete] = []
    final: MessageComplete | None = None
    run = agent.run(session_id, prompt, trigger="chat", toolset="chat")
    async for event in run.events:
        if isinstance(event, ToolStart):
            starts.append(event)
        elif isinstance(event, ToolComplete):
            completes.append(event)
        elif isinstance(event, MessageComplete):
            final = event
    return starts, completes, final


async def test_harness_runs_read_only_tools_concurrently_and_persists_steps_and_messages(
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    in_flight = 0
    max_in_flight = 0
    read_tools = [
        ("SearchEmailThreads", ToolCall("SearchEmailThreads", {"query": "acme"})),
        ("ListCalendarEvents", ToolCall("ListCalendarEvents", {})),
        (
            "SearchSlack",
            ToolCall(
                "CallDynamicTool",
                {"namespace": "slack", "toolName": "SearchSlack", "arguments": {"query": "acme"}},
            ),
        ),
        (
            "SearchLinear",
            ToolCall(
                "CallDynamicTool",
                {"namespace": "linear", "toolName": "SearchLinear", "arguments": {"query": "acme"}},
            ),
        ),
    ]

    for idx, (tool_name, _) in enumerate(read_tools):

        async def _handler(
            args: dict[str, Any], context: Any, *, _name: str = tool_name, _idx: int = idx
        ) -> str:
            nonlocal in_flight, max_in_flight
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            try:
                await asyncio.sleep(0.04)
                if _name == "SearchLinear":
                    raise ValueError("transient linear failure")
                return json.dumps({"tool": _name, "value": f"res-{_idx}"})
            finally:
                in_flight -= 1

        _replace_handler(monkeypatch, tool_name, _handler)

    fake_openai.reply(*(call for _, call in read_tools))
    fake_openai.reply(ToolCall("SendToUser", {"content": "Here is the summary.", "end_turn": True}))

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=MODEL,
            profile="dana",
            clock=lambda: NOW,
        )
        starts, completes, final = await _collect_run_events(
            agent, "chat-parallel", "Summarize Acme."
        )
        await agent.aclose()

        read_names = {name for name, _ in read_tools}
        read_completes = [e for e in completes if e.name in read_names]
        assert max_in_flight == 4
        assert final is not None and final.status == "complete"
        assert len([e for e in starts if e.name in read_names]) == 4
        assert {e.name for e in read_completes if e.ok} == {
            "SearchEmailThreads",
            "ListCalendarEvents",
            "SearchSlack",
        }
        assert [e.name for e in read_completes if not e.ok] == ["SearchLinear"]

        task = tasks.current(connection, "chat-parallel")
        assert task is not None
        step_rows = connection.execute(
            "SELECT name, status, output FROM task_steps WHERE task_id=?", (task.id,)
        ).fetchall()
        read_steps = {row[0]: (row[1], row[2]) for row in step_rows if row[0] in read_names}
        assert set(read_steps) == read_names
        assert all(status == "completed" for status, _ in read_steps.values())
        assert "res-0" in (read_steps["SearchEmailThreads"][1] or "")
        assert "res-1" in (read_steps["ListCalendarEvents"][1] or "")
        assert "res-2" in (read_steps["SearchSlack"][1] or "")
        assert "transient linear failure" in (read_steps["SearchLinear"][1] or "")

        tool_messages = [
            m
            for m in active_messages(connection, "chat-parallel")
            if m.role == "tool" and m.tool_name in read_names
        ]
        assert len(tool_messages) == 4
        sent = str(conversation(fake_openai.requests[1]))
        assert "res-0" in sent and "res-1" in sent and "res-2" in sent
        assert "transient linear failure" in sent


async def test_harness_preserves_barrier_around_mutating_tool_in_mixed_turn(
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events_log: list[str] = []
    in_flight = 0
    max_in_flight = 0

    for tool_name in ("SearchEmailThreads", "ListCalendarEvents", "SearchSlack", "SearchLinear"):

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

    def _todo_handler(args: dict[str, Any], context: Any) -> str:
        assert in_flight == 0, "mutating tool must never overlap with concurrent reads"
        events_log.append("run:TodoWrite")
        return json.dumps({"ok": True})

    _replace_handler(monkeypatch, "TodoWrite", _todo_handler, clear_check=False)

    fake_openai.reply(
        ToolCall("SearchEmailThreads", {"query": "a"}),
        ToolCall("ListCalendarEvents", {}),
        ToolCall("TodoWrite", {"todos": [{"content": "Barrier", "status": "pending"}]}),
        ToolCall(
            "CallDynamicTool",
            {"namespace": "slack", "toolName": "SearchSlack", "arguments": {"query": "b"}},
        ),
        ToolCall(
            "CallDynamicTool",
            {"namespace": "linear", "toolName": "SearchLinear", "arguments": {"query": "c"}},
        ),
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "All done.", "end_turn": True}))

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=MODEL,
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run(
            "chat-mixed", "Read, update todo, read more.", trigger="chat", toolset="chat"
        )
        async for _ in run.events:
            pass
        await agent.aclose()

    todo_pos = events_log.index("run:TodoWrite")
    assert max_in_flight == 2
    assert events_log.index("end:SearchEmailThreads") < todo_pos
    assert events_log.index("end:ListCalendarEvents") < todo_pos
    assert todo_pos < events_log.index("start:SearchSlack")
    assert todo_pos < events_log.index("start:SearchLinear")


def test_responses_body_explicitly_enables_parallel_tool_calls_when_tools_allowed() -> None:
    from openai import Omit

    from atlas.harness.openai_transport import ModelRequest, OpenAITransport

    transport = OpenAITransport(None, model=MODEL.model, profile="dana")
    tool: dict[str, Any] = {
        "type": "function",
        "name": "Read",
        "description": "Read a file.",
        "parameters": {"type": "object", "properties": {}},
    }
    allowed = transport.responses_body(
        ModelRequest(
            "Help.",
            [],
            "medium",
            1024,
            [tool],
            cache_scope="s-1",
            runs_own=True,
            calls_allowed=True,
        )
    )
    disallowed = transport.responses_body(
        ModelRequest(
            "Help.",
            [],
            "medium",
            1024,
            [tool],
            cache_scope="s-1",
            runs_own=True,
            calls_allowed=False,
        )
    )
    without_tools = transport.responses_body(
        ModelRequest(
            "Help.", [], "medium", 1024, [], cache_scope="s-1", runs_own=True, calls_allowed=True
        )
    )

    assert allowed["parallel_tool_calls"] is True
    assert isinstance(disallowed["parallel_tool_calls"], Omit)
    assert isinstance(without_tools["parallel_tool_calls"], Omit)


def test_subagent_prompt_enables_parallel_reads_except_screen_subagents() -> None:
    from atlas.harness import subagent_prompt, subagent_prompt_text

    executor = subagent_prompt.build(
        "executor",
        tool_names={"Read", "SearchFiles"},
        assignment="Find the files.",
        started_at=NOW,
        zone=None,
        user_name="Dana",
    )
    computer_use = subagent_prompt.build(
        "computerUse",
        tool_names={"ClickElement", "OpenUrl"},
        assignment="Click the button.",
        started_at=NOW,
        zone=None,
        user_name="Dana",
    )
    user_computer = subagent_prompt.build(
        "userComputerUse",
        tool_names={"ClickInComputerApp"},
        assignment="Click in app.",
        started_at=NOW,
        zone=None,
        user_name="Dana",
    )

    assert subagent_prompt_text.PARALLEL_TOOLS in executor
    assert subagent_prompt_text.PARALLEL_TOOLS not in computer_use
    assert subagent_prompt_text.PARALLEL_TOOLS not in user_computer
