"""A message's model text (`api_content`) is stored only when it differs from its content: one the
model is sent as written keeps none, and the model is still sent those words."""

from contextlib import closing

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.store.db import connect
from atlas.store.sessions import Message, active_messages, add_message, create_session
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

pytestmark = pytest.mark.anyio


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


async def test_a_tool_result_sent_as_written_keeps_no_copy_and_is_sent_as_its_content(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(ToolCall("Read", {"path": "notes/acme.txt"}, call_id="look"))
    fake_openai.reply("There are no Acme notes yet.")
    with closing(connect()) as connection:
        agent = Agent(connection, fake_openai.client(), language_model=_model(), profile="dana")
        run = agent.run("notes", "Read my Acme notes", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()
        stored = connection.execute(
            "SELECT content, api_content FROM messages WHERE role = 'tool' AND session_id = 'notes'"
        ).fetchall()

    assert len(stored) == 1
    content, model_text = stored[0]
    assert content and model_text is None
    sent = next(
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output" and item.get("call_id") == "look"
    )
    assert sent == content


def test_a_model_text_that_differs_from_the_content_is_kept() -> None:
    with closing(connect()) as connection:
        create_session(connection, "kept", source="chat", model="gpt-6-luna", now=1.0)
        add_message(
            connection,
            "kept",
            Message("user", "Call Dana", api_content="Call Dana\n\n[Now: Friday 15:00]"),
            now=2.0,
        )
        add_message(
            connection, "kept", Message("user", "Then Globex", api_content="Then Globex"), now=3.0
        )
        add_message(connection, "kept", Message("assistant", "Done."), now=4.0)

        assert [message.api_content for message in active_messages(connection, "kept")] == [
            "Call Dana\n\n[Now: Friday 15:00]",
            None,
            None,
        ]
