"""Long authorized work across compression, scheduling quanta and process restarts."""

import asyncio
import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from atlas.config import language_model
from atlas.harness.agent import Agent
from atlas.harness.control import CorrectionRefused
from atlas.harness.events import MessageComplete, RunEvent
from atlas.harness.prompt import Trigger
from atlas.store import step_reconciliation, tasks
from atlas.store.db import connect
from atlas.store.sessions import display_history
from atlas.tools import declarations
from atlas.tools.registry import SEND_TO_USER, JsonObject, ToolContext
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, task_note
from tests.harness.test_agent import NOW

pytestmark = pytest.mark.anyio


@pytest.fixture
def short_quantum(isolated_home: Path) -> None:
    isolated_home.mkdir(parents=True, exist_ok=True)
    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 1\n")


@pytest.mark.parametrize(
    "trigger,toolset,instructions",
    [
        ("chat", "chat", None),
        ("compose", "compose", "Produce only the requested draft."),
        ("job", "chat", "Run the saved routine occurrence."),
        ("event", "chat", "Run this authenticated event routine."),
        ("chat", "chat", "Answer within meeting Page meeting-731."),
    ],
)
async def test_long_work_keeps_its_task_sources_and_receipts_across_quanta_and_restart(
    fake_openai: FakeOpenAI,
    short_quantum: None,
    trigger: Trigger,
    toolset: str,
    instructions: str | None,
) -> None:
    import re

    from tests.api.test_ws_compression import LONG_BRIEF, PAST_THE_THRESHOLD
    from tests.fakes.fake_openai import ToolCall
    from tests.fakes.side_calls import is_compression_call

    fake_openai.reply(
        LONG_BRIEF,
        ToolCall(
            "UpdateMemory",
            {
                "action": "write",
                "section": "Facts",
                "fact": "Acme receipt recorded.",
                "words": "Acme receipt recorded.",
            },
            call_id="recorded-once",
        ),
        usage=PAST_THE_THRESHOLD,
    )
    fake_openai.reply("Historical source summary.", when=is_compression_call)
    fake_openai.reply("Next: retrieve the middle evidence; do not send anything.")
    objective = "Research Acme; do not contact anyone."
    source = (
        json.dumps({"text": "Acme receipt recorded."})
        + "Beginning. " * 100_000
        + "MIDDLE-731"
        + " Ending." * 100_000
    )
    task_id = ""
    for quantum in range(3):
        task_id = await _quantum(
            fake_openai, task_id, quantum, objective, source, trigger, toolset, instructions
        )
        if quantum == 0:
            path = re.search(r"saved/[a-z0-9-]+\.txt", str(conversation(fake_openai.requests[0])))
            assert path is not None
            fake_openai.reply(
                LONG_BRIEF,
                ToolCall("SearchFiles", {"pattern": "MIDDLE-731", "path": path[0]}),
                usage=PAST_THE_THRESHOLD,
            )
            fake_openai.reply("Retain the source and recorded outcomes.", when=is_compression_call)
            fake_openai.reply("Next: finish the requested research.")
        elif quantum == 1:
            fake_openai.reply("Completed the requested research.")
    last = fake_openai.requests[-1]
    assert objective in task_note(last)
    assert "recorded-once" in task_note(last)
    # Work someone else's message started saves to Heard, not yet kept, never the files.
    saved = "Entry added" if trigger in ("chat", "compose") else "Saved to Heard, not yet kept"
    assert saved in task_note(last)
    assert "MIDDLE-731" in str(conversation(last))
    assert len([body for body in fake_openai.side_requests if is_compression_call(body)]) >= 2


async def _quantum(
    fake: FakeOpenAI,
    task_id: str,
    quantum: int,
    objective: str,
    source: str,
    trigger: Trigger,
    toolset: str,
    instructions: str | None,
) -> str:
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake.client(),
            language_model=language_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        if quantum == 0:
            run = agent.run(
                "long-work",
                objective,
                trigger=trigger,
                toolset=toolset,
                instructions=instructions,
                model_text=source,
            )
        else:
            current = tasks.find(connection, task_id)
            assert current is not None and current.status == "ready"
            claimed = tasks.claim(connection, current.id, agent.owner, now=NOW.timestamp())
            assert claimed is not None
            run = agent.run(
                "long-work", objective, trigger=trigger, toolset=toolset, resume_task=claimed
            )
        events = [event async for event in run.events]
        current = tasks.current(connection, "long-work")
        assert current is not None
        assert current.status == ("completed" if quantum == 2 else "ready")
        final = events[-1]
        assert isinstance(final, MessageComplete)
        assert final.status == ("complete" if quantum == 2 else "yielded")
        assert len(tasks.list_tasks(connection)) == 1
        assert (
            len(
                [
                    message
                    for message in display_history(connection, "long-work")
                    if message.role == "user"
                ]
            )
            == 1
        )
        await agent.aclose()
        return current.id


@pytest.mark.parametrize("period", [1, 5])
async def test_loop_counts_survive_checkpoint_yields_and_restarts(
    fake_openai: FakeOpenAI, short_quantum: None, period: int
) -> None:
    from tests.fakes.fake_openai import ToolCall

    task_id = ""
    # Each query is refused at its 6th repeat and the Task pauses at its 7th (Hermes's limits).
    last = period * 6
    for cycle in range(last + 1):
        fake_openai.reply(
            ToolCall(
                "SearchPastChats",
                {"query": f"unfindable-{cycle % period}"},
                call_id=f"operation-{cycle}",
            )
        )
        if cycle < last:
            fake_openai.reply("Continue the saved research.")
        with closing(connect()) as database:
            agent = Agent(
                database,
                fake_openai.client(),
                language_model=language_model(),
                profile="dana",
                clock=lambda: NOW,
            )
            claimed = (
                tasks.claim(database, task_id, agent.owner, now=NOW.timestamp())
                if task_id
                else None
            )
            run = agent.run(
                "stall-work",
                "Find the old research",
                trigger="chat",
                toolset="chat",
                resume_task=claimed,
            )
            events = [event async for event in run.events]
            task = tasks.current(database, "stall-work")
            assert task is not None
            task_id = task.id
            assert task.status == ("waiting" if cycle == last else "ready")
            if cycle == last:
                assert task.wait_reason == "stalled"
                assert "SearchPastChats" in task.result
            else:
                final = events[-1]
                assert isinstance(final, MessageComplete) and final.status == "yielded"
            assert len(tasks.list_tasks(database)) == 1
            await agent.aclose()


async def test_large_tool_results_send_only_the_retained_copy_and_remain_retrievable(
    fake_openai: FakeOpenAI,
) -> None:
    from atlas.store import sessions
    from atlas.store.sessions import Message
    from tests.fakes.fake_openai import ToolCall

    huge = "Beginning. " * 100_000 + "MIDDLE-RECEIPT-731" + " Ending." * 100_000
    with closing(connect()) as database:
        sessions.create_session(
            database, "past", source="chat", model="gpt-6-luna", now=NOW.timestamp()
        )
        anchor = sessions.add_message(
            database, "past", Message("assistant", huge), now=NOW.timestamp()
        )
        fake_openai.reply(
            ToolCall("ReadTranscript", {"session_id": "past", "around_message_id": anchor})
        )
        fake_openai.reply("Found the original research.")
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=language_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("recall", "Recall the original research", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()
        original = next(
            message
            for message in sessions.display_history(database, "recall")
            if message.role == "tool"
        )
        assert "MIDDLE-RECEIPT-731" in original.content
    result = next(
        item
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    )
    assert result["output"].startswith("[Saved result")
    assert len(result["output"].encode()) < 80_000
    assert "MIDDLE-RECEIPT-731" not in result["output"]


async def test_a_check_in_survives_a_restart_without_repeating_or_losing_it(
    fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    from tests.fakes.fake_openai import ToolCall

    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 1\n  check_in_calls: 2\n")
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "acme 1"}))
    fake_openai.reply("Checkpoint: one search on Acme.")
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "acme 2"}))
    fake_openai.reply("Two searches on Acme so far, nothing yet. Keep going?")
    task_id = ""
    events: list[RunEvent] = []
    for _quantum in range(2):
        with closing(connect()) as database:
            agent = Agent(
                database,
                fake_openai.client(),
                language_model=language_model(),
                profile="dana",
                clock=lambda: NOW,
            )
            claimed = (
                tasks.claim(database, task_id, agent.owner, now=NOW.timestamp())
                if task_id
                else None
            )
            run = agent.run(
                "checking-in", "Research Acme", trigger="chat", toolset="chat", resume_task=claimed
            )
            events = [event async for event in run.events]
            task = tasks.current(database, "checking-in")
            assert task is not None
            task_id = task.id
            await agent.aclose()
    final = events[-1]
    assert isinstance(final, MessageComplete) and final.status == "complete"

    with closing(connect()) as database:
        restarted = Agent(
            database,
            fake_openai.client(),
            language_model=language_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        task = tasks.find(database, task_id)
        assert task is not None
        assert (task.status, task.wait_reason) == ("waiting", "check-in")
        assert task.result == "Two searches on Acme so far, nothing yet. Keep going?"
        assert tasks.ready(database, now=NOW.timestamp()) == []
        assert tasks.claim(database, task_id, restarted.owner, now=NOW.timestamp()) is None
        shown = [m.content for m in display_history(database, "checking-in") if m.role != "user"]
        assert shown.count("Two searches on Acme so far, nothing yet. Keep going?") == 1
        await restarted.aclose()
    assert len(fake_openai.requests) == 4
    closing_note = task_note(fake_openai.requests[-1])
    assert "Continue resumes the task with currently available tools and accounts" in closing_note
    assert "only when earlier tool results establish it" in closing_note


async def test_a_restart_yield_finishes_the_model_call_runs_none_of_its_steps_and_requeues_the_task(
    fake_openai: FakeOpenAI,
) -> None:
    paused = Hold()
    fake_openai.reply("Saving Acme's renewal date.", paused, REMEMBER)
    fake_openai.reply("Saved Acme's renewal date.")
    with closing(connect()) as connection:
        agent = _agent(connection, fake_openai)
        run = agent.run("restarting", "Remember Acme renews", trigger="chat", toolset="chat")
        events = asyncio.ensure_future(_collect(run.events))
        await asyncio.to_thread(paused.wait_reached)
        agent.yield_for_restart()
        with pytest.raises(CorrectionRefused, match="restarting"):
            run.control.correct("Also note the price.")
        paused.release()
        final = (await events)[-1]
        await agent.aclose()

        assert isinstance(final, MessageComplete) and final.status == "yielded"
        requeued = tasks.current(connection, "restarting")
        assert requeued is not None
        assert (requeued.status, requeued.owner) == ("ready", None)
        assert not step_reconciliation.has_uncertain_steps(connection, requeued.id)

        restarted = _agent(connection, fake_openai)
        claimed = tasks.claim(connection, requeued.id, restarted.owner, now=NOW.timestamp())
        assert claimed is not None
        resumed = restarted.run(
            "restarting", "", trigger="chat", toolset="chat", resume_task=claimed
        )
        final = (await _collect(resumed.events))[-1]
        await restarted.aclose()
    assert isinstance(final, MessageComplete) and final.status == "complete"
    assert len(fake_openai.requests) == 2
    told = str(conversation(fake_openai.requests[1]))
    assert told.count("Saving Acme's renewal date.") == 1
    assert "Atlas restarted before this step ran" in told


async def test_an_answer_written_as_the_engine_stops_ends_the_task_with_no_reminder_after_it(
    fake_openai: FakeOpenAI,
) -> None:
    open_item = {"id": "read", "text": "Read accounts", "status": "pending"}
    fake_openai.reply(
        ToolCall("TodoWrite", {"action": "update", "expected_revision": 0, "items": [open_item]})
    )
    paused = Hold()
    fake_openai.reply("Acme renews in March.", paused)
    with closing(connect()) as connection:
        agent = _agent(connection, fake_openai)
        run = agent.run("restarting", "When does Acme renew?", trigger="chat", toolset="chat")
        events = asyncio.ensure_future(_collect(run.events))
        await asyncio.to_thread(paused.wait_reached)
        agent.yield_for_restart()
        paused.release()
        final = (await events)[-1]
        await agent.aclose()
        current = tasks.current(connection, "restarting")
    assert isinstance(final, MessageComplete)
    assert (final.status, final.text) == ("complete", "Acme renews in March.")
    assert current is not None and current.status == "completed"
    assert len(fake_openai.requests) == 2


async def test_a_question_asked_before_the_engine_stops_keeps_the_task_waiting_for_the_answer(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    question = {
        "type": "widget",
        "widget": {"prompt": "Which year?", "options": [{"label": "2026"}, {"label": "2027"}]},
    }
    fake_openai.reply(ToolCall("SendToUser", question), REMEMBER)
    with closing(connect()) as connection:
        agent = _agent(connection, fake_openai)
        _restart_after_asking(monkeypatch, agent)
        run = agent.run("restarting", "Analyze the renewal", trigger="chat", toolset="chat")
        final = (await _collect(run.events))[-1]
        await agent.aclose()
        current = tasks.current(connection, "restarting")
    assert isinstance(final, MessageComplete) and final.status == "yielded"
    assert current is not None
    assert (current.status, current.wait_reason) == ("waiting", "answer")


REMEMBER = ToolCall(
    "UpdateMemory", {"action": "write", "section": "Facts", "fact": "Acme renews in March."}
)


def _agent(connection: sqlite3.Connection, fake: FakeOpenAI) -> Agent:
    return Agent(
        connection,
        fake.client(),
        language_model=language_model(),
        profile="dana",
        clock=lambda: NOW,
    )


def _restart_after_asking(monkeypatch: pytest.MonkeyPatch, agent: Agent) -> None:
    """The engine starts stopping right after the question's step (a SendToUser widget), before
    the reply's next call."""
    asking = declarations._TOOLS[SEND_TO_USER]  # pyright: ignore[reportPrivateUsage] - the test wraps SendToUser's own handler

    async def asks_then_restarts(args: JsonObject, context: ToolContext) -> str:
        asked = await asking.handler(args, context)  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the registry types a handler as sync or async; SendToUser's is async
        agent.yield_for_restart()
        return asked  # pyright: ignore[reportUnknownVariableType] - the registry types a handler as sync or async; SendToUser's is async

    monkeypatch.setitem(
        declarations._TOOLS,  # pyright: ignore[reportPrivateUsage] - the test wraps SendToUser's own handler
        SEND_TO_USER,
        replace(asking, handler=asks_then_restarts),
    )


async def _collect(events: AsyncIterator[RunEvent]) -> list[RunEvent]:
    return [event async for event in events]
