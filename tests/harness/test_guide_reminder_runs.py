"""A run that uses an app's tools before loading its connector guide hears, on the call's result,
to load the guide first, as Grok Bot's runs do; once loaded, no more; in work nobody asked for
too; never in a run that can't load a skill
(docs/adr/2026-11-16-an-apps-tool-result-reminds-atlas-to-load-its-guide.md)."""

import json
from contextlib import closing
from typing import Any

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.store.db import connect
from atlas.store.run_kind import Trigger
from tests.fakes.fake_openai import FakeOpenAI, Part, ToolCall
from tests.fakes.side_calls import is_side_call

pytestmark = pytest.mark.anyio

REMIND_GOOGLE = (
    'Before your next Google tool call, load the Google guide with Skill (name "using-google") '
    "and follow it."
)
SEARCH = ToolCall("SearchGoogleMethods", {"query": "files"})
DONE = ToolCall("SendToUser", {"content": "Found the Drive methods.", "end_turn": True})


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


def _is_run(body: dict[str, Any]) -> bool:
    return not is_side_call(body)


async def _run(
    fake_openai: FakeOpenAI,
    *replies: Part,
    trigger: Trigger = "chat",
    toolset: str = "chat",
    allowed_tools: frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    """The run's requests to the model, which answers each with the next of `replies`."""
    for reply in replies:
        fake_openai.reply(reply, when=_is_run)
    with closing(connect()) as connection:
        agent = Agent(connection, fake_openai.client(), language_model=_model(), profile="dana")
        run = agent.run(
            "work",
            "Which Google methods list Drive files?",
            trigger=trigger,
            toolset=toolset,
            allowed_tools=allowed_tools,
        )
        async for _ in run.events:
            pass
        await agent.aclose()
    return [body for body in fake_openai.requests if _is_run(body)]


def _told(body: dict[str, Any]) -> list[list[str]]:
    """The guide reminders on each tool result the request carries, in order."""
    return [
        [
            line
            for line in json.loads(item["output"]).get("atlas_news", [])
            if line.startswith("Before your next")
        ]
        for item in body["input"]
        if item.get("type") == "function_call_output"
    ]


def _searched(body: dict[str, Any]) -> bool:
    return any(
        item.get("type") == "function_call_output" and '"methods"' in item["output"]
        for item in body["input"]
    )


async def test_a_chat_that_searches_google_without_its_guide_is_told_to_load_it(
    fake_openai: FakeOpenAI,
) -> None:
    requests = await _run(fake_openai, SEARCH, DONE)

    assert _searched(requests[1]), "the Google method search did not run"
    assert _told(requests[1]) == [[REMIND_GOOGLE]]


async def test_the_reminder_stops_once_the_guide_is_loaded(fake_openai: FakeOpenAI) -> None:
    requests = await _run(
        fake_openai,
        SEARCH,
        ToolCall("Skill", {"name": "using-google"}),
        ToolCall("SearchGoogleMethods", {"query": "sheets"}),
        DONE,
    )

    # Told after the first search; nothing after the load or the search that followed it.
    assert _told(requests[-1]) == [[REMIND_GOOGLE], [], []]


async def test_a_reminder_comes_again_each_step_until_the_guide_is_loaded(
    fake_openai: FakeOpenAI,
) -> None:
    requests = await _run(
        fake_openai, SEARCH, ToolCall("SearchGoogleMethods", {"query": "sheets"}), DONE
    )

    assert _told(requests[-1]) == [[REMIND_GOOGLE], [REMIND_GOOGLE]]


async def test_work_nobody_asked_for_is_reminded_too(fake_openai: FakeOpenAI) -> None:
    requests = await _run(
        fake_openai, SEARCH, "Checked the Drive methods.", trigger="job", toolset="proactive"
    )

    assert _searched(requests[1]), "the Google method search did not run"
    assert _told(requests[1]) == [[REMIND_GOOGLE]]


async def test_a_run_not_offered_skill_is_never_reminded(fake_openai: FakeOpenAI) -> None:
    requests = await _run(
        fake_openai,
        SEARCH,
        DONE,
        allowed_tools=frozenset({"SearchGoogleMethods", "SendToUser"}),
    )

    assert _searched(requests[1]), "the Google method search did not run"
    assert _told(requests[1]) == [[]]
