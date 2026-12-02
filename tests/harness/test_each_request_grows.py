"""Each request a session sends is the one before it plus what happened since: the Task note is
written into the conversation once and nothing is rebuilt after the history, so the model API's
prefix cache serves every earlier item again
(docs/adr/2026-10-22-the-conversation-is-written-once.md)."""

import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.store import approvals
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI, Reasoning, ToolCall

pytestmark = pytest.mark.anyio

MONDAY = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)
DECIDED = "[Cards decided since the user's last message: "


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


async def _turn(fake_openai: FakeOpenAI, text: str, when: datetime) -> None:
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: when,
        )
        run = agent.run("chat", text, trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()


def _dismissed_while_atlas_works(_body: dict[str, Any]) -> dict[str, Any]:
    """The user dismisses an earlier card while the model writes this call, so the run hears of
    it on the call's result (`atlas_news`)."""
    now = MONDAY.timestamp()
    with closing(connect()) as connection:
        card = approvals.create_card(
            connection,
            session_id="chat",
            tool_call_id="earlier-call",
            connection_id=None,
            account="dana@acme.com",
            kind="email.send",
            payload={},
            summary="Email Lee at Acme",
            now=now,
        )
        approvals.dismiss(connection, card.id, now=now, by="pressed")
    return {"status": "is reading the Acme thread"}


def _news(body: dict[str, Any]) -> list[str]:
    return [
        line
        for item in body["input"]
        if item.get("type") == "function_call_output"
        for line in json.loads(item["output"]).get("atlas_news", [])
    ]


def _first_change(before: list[Any], after: list[Any]) -> str:
    for index, item in enumerate(before):
        if index >= len(after):
            return f"item {index} was dropped: {json.dumps(item)[:300]}"
        if after[index] != item:
            return (
                f"item {index} changed from {json.dumps(item)[:300]} "
                f"to {json.dumps(after[index])[:300]}"
            )
    return "no item changed"


async def test_every_request_starts_with_the_whole_request_before_it(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(Reasoning("enc-acme"), ToolCall("SetStatus", _dismissed_while_atlas_works))
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Acme renews in March.", "end_turn": True})
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "Globex in May.", "end_turn": True}))
    await _turn(fake_openai, "When does Acme renew?", MONDAY)
    await _turn(fake_openai, "And Globex?", MONDAY + timedelta(minutes=5))

    requests: list[Any] = [
        body for body in fake_openai.requests if body.get("prompt_cache_key", "").endswith(":chat")
    ]
    assert len(requests) == 3
    # What the test is about: a reasoning item and a decided card's news, both sent once.
    assert any(item.get("type") == "reasoning" for item in requests[1]["input"]), (
        "the model's reasoning item never went back to it: the request after a call sends the "
        "reasoning that came with it (openai_transport._input_items)"
    )
    assert any(line.startswith(DECIDED) for line in _news(requests[1])), (
        "the card the user decided while Atlas worked never reached the next request as "
        "atlas_news on the call's result (conversation_notes._tell_news)"
    )
    for before, after in zip(requests, requests[1:], strict=False):
        assert after["instructions"] == before["instructions"], (
            "a later request's instructions differ from an earlier one's: words that change "
            "between requests go in the session context or the conversation, never the "
            "instructions"
        )
        assert after["input"][: len(before["input"])] == before["input"], (
            "a later request rewrote what an earlier one sent, "
            f"{_first_change(before['input'], after['input'])}. Likely causes: a Task note or "
            "news rebuilt after the history instead of written once (conversation_notes.write), "
            "an earlier turn's reasoning items left out, or a stored message sent differently "
            "the second time"
        )
