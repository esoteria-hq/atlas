"""DeepSeek's tool-call markup (DSML) left in a call's arguments never reaches the user."""

from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.harness.events import MessageSent
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 11, 6, 5, 0, tzinfo=UTC)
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


async def _sent(fake_openai: FakeOpenAI, content: str) -> list[str]:
    fake_openai.reply(ToolCall("SendToUser", {"content": content}))
    fake_openai.reply("")
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=MODEL,
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("chat-1", "Where do I start?", trigger="chat", toolset="chat")
        events = [event async for event in run.events]
        await agent.aclose()
    return [event.message.content for event in events if isinstance(event, MessageSent)]


# Live 2026-11-06: an answer ended "to them.</｜｜DSML｜｜ parameter>".
async def test_a_message_ending_in_deepseeks_closing_tag_is_sent_without_it(
    fake_openai: FakeOpenAI,
) -> None:
    sent = await _sent(fake_openai, "Start with the email to them.</｜｜DSML｜｜ parameter>")

    assert sent == ["Start with the email to them."]


async def test_every_form_of_the_tag_goes_and_the_words_around_it_stay(
    fake_openai: FakeOpenAI,
) -> None:
    sent = await _sent(
        fake_openai,
        'Two roles fit.<｜DSML｜parameter name="content" string="true">'
        " Both remote.</｜DSML｜parameter",
    )

    assert sent == ["Two roles fit. Both remote."]


async def test_words_about_markup_that_isnt_deepseeks_stay_as_written(
    fake_openai: FakeOpenAI,
) -> None:
    sent = await _sent(fake_openai, "Wrap it in <parameter> | DSML is a format name.")

    assert sent == ["Wrap it in <parameter> | DSML is a format name."]


async def test_a_reply_that_ends_on_words_is_sent_without_the_tag(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("Start with the email.</｜DSML｜parameter>")
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=MODEL,
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("chat-1", "Where do I start?", trigger="chat", toolset="chat")
        events = [event async for event in run.events]
        await agent.aclose()

    sent = [event.message.content for event in events if isinstance(event, MessageSent)]
    assert sent == ["Start with the email."]


# Live 2026-11-06: a Canvas's code came with a raw tab inside its text, which strict JSON forbids,
# so the call was refused as "Tool arguments must be a valid JSON object" and the Canvas never made.
async def test_a_call_with_a_raw_tab_or_line_break_in_its_words_still_runs(
    fake_openai: FakeOpenAI,
) -> None:
    raw = '{"content": "Two gyms fit:\n- Fuel Factory\t4.8"}'
    fake_openai.reply(ToolCall("SendToUser", raw))
    fake_openai.reply("")
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=MODEL,
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("chat-1", "Which gyms?", trigger="chat", toolset="chat")
        events = [event async for event in run.events]
        await agent.aclose()

    sent = [event.message.content for event in events if isinstance(event, MessageSent)]
    assert sent == ["Two gyms fit:\n- Fuel Factory\t4.8"]
