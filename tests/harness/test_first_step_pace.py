"""A visible user message in a chat turn carries an opening-step pacing note in its stored Task
note, without changing the frozen system prompt or breaking the monotonic request prefix."""

from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.harness.conversation_notes import FIRST_STEP_PACE
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, task_note

pytestmark = pytest.mark.anyio

MONDAY = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)


def _model() -> LanguageModelConfig:
    return LanguageModelConfig(
        model="gpt-6-luna",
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


async def test_a_chat_turn_carries_the_opening_pace_note_and_keeps_the_prefix_monotonic(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Checking now."}),
        ToolCall("SearchPastChats", {"query": "Acme"}, call_id="look"),
    )
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Acme renews in March.", "end_turn": True})
    )
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: MONDAY,
        )
        run = agent.run("chat", "When does Acme renew?", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()

    first, second = [
        body for body in fake_openai.requests if body.get("prompt_cache_key", "").endswith(":chat")
    ]
    assert FIRST_STEP_PACE in task_note(first)
    assert FIRST_STEP_PACE not in first["instructions"]
    assert second["instructions"] == first["instructions"]
    assert second["input"][: len(first["input"])] == first["input"]
    assert first["reasoning"]["effort"] == second["reasoning"]["effort"] == "high"
    assert not any(
        FIRST_STEP_PACE in str(item.get("content", ""))
        for item in second["input"][len(first["input"]) :]
    )


async def test_a_mid_run_followup_does_not_repeat_the_opening_pace_note(
    fake_openai: FakeOpenAI,
) -> None:
    hold = Hold()
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Checking now."}),
        ToolCall("SearchPastChats", {"query": "Acme"}, call_id="look"),
    )
    fake_openai.reply(hold, ToolCall("SendToUser", {"content": "Stale.", "end_turn": True}))
    fake_openai.reply(
        ToolCall(
            "SendToUser", {"content": "Acme renews in March with Q4 discount.", "end_turn": True}
        )
    )
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: MONDAY,
        )
        run = agent.run("chat-followup", "When does Acme renew?", trigger="chat", toolset="chat")

        async def drive() -> None:
            async for _ in run.events:
                pass

        import asyncio

        task = asyncio.create_task(drive())
        await asyncio.to_thread(hold.wait_reached)
        correction = run.control.correct("Also include the Q4 discount.", redirect=True)
        await correction.taken
        await task
        await agent.aclose()

    requests = [
        body
        for body in fake_openai.requests
        if body.get("prompt_cache_key", "").endswith(":chat-followup")
    ]
    assert len(requests) == 3
    assert FIRST_STEP_PACE in task_note(requests[0])
    assert FIRST_STEP_PACE not in task_note(requests[2])
    assert requests[2]["reasoning"]["effort"] == "high"
    assert requests[2]["input"][: len(requests[1]["input"])] == requests[1]["input"]


async def test_a_non_speaking_run_does_not_get_the_opening_pace_note(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Found it.")
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: MONDAY,
        )
        run = agent.run("bg", "Check Acme renewal", trigger="chat", toolset="tidy_up")
        async for _ in run.events:
            pass
        await agent.aclose()

    [request] = [
        body for body in fake_openai.requests if body.get("prompt_cache_key", "").endswith(":bg")
    ]
    assert FIRST_STEP_PACE not in task_note(request)


async def test_a_from_atlas_chat_wake_does_not_get_the_opening_pace_note(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(ToolCall("SendToUser", {"content": "All set.", "end_turn": True}))
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: MONDAY,
        )
        run = agent.run(
            "wake",
            "Routine check",
            trigger="chat",
            toolset="chat",
            from_atlas=True,
        )
        async for _ in run.events:
            pass
        await agent.aclose()

    [request] = [
        body for body in fake_openai.requests if body.get("prompt_cache_key", "").endswith(":wake")
    ]
    assert FIRST_STEP_PACE not in task_note(request)


async def test_a_later_chat_turn_omits_opening_pace_note_and_refreshes_after_compaction(
    fake_openai: FakeOpenAI,
) -> None:
    from datetime import timedelta

    from atlas.store.sessions import Message, active_history, compact

    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Acme renews in March.", "end_turn": True})
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "Globex in May.", "end_turn": True}))
    fake_openai.reply(ToolCall("SendToUser", {"content": "Fresh summary turn.", "end_turn": True}))

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: MONDAY,
        )
        run1 = agent.run("chat-multi-pace", "When does Acme renew?", trigger="chat", toolset="chat")
        async for _ in run1.events:
            pass

        run2 = agent.run("chat-multi-pace", "And Globex?", trigger="chat", toolset="chat")
        async for _ in run2.events:
            pass

        prior_ids = [stored.id for stored in active_history(connection, "chat-multi-pace")]
        compact(
            connection,
            "chat-multi-pace",
            prior_ids,
            Message("user", "Summary of Acme and Globex.", summary=True),
            now=(MONDAY + timedelta(minutes=10)).timestamp(),
        )

        run3 = agent.run("chat-multi-pace", "What about Initech?", trigger="chat", toolset="chat")
        async for _ in run3.events:
            pass
        await agent.aclose()

    requests = [
        body
        for body in fake_openai.requests
        if body.get("prompt_cache_key", "").endswith(":chat-multi-pace")
    ]
    assert len(requests) == 3
    assert FIRST_STEP_PACE in task_note(requests[0])
    assert FIRST_STEP_PACE not in task_note(requests[1])
    assert requests[1]["input"][: len(requests[0]["input"])] == requests[0]["input"]
    assert FIRST_STEP_PACE in task_note(requests[2])
