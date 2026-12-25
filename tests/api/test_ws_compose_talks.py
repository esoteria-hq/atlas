"""Compose talks the way a chat does."""

import pytest

from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

SCREEN = {"app": "Google Chrome", "title": "Inbox - Gmail", "url": "https://mail.google.com/"}
SHARED_WITH_COMPOSE = [
    "## Who you are",
    "## Compose",
    "## User communication style",
    "## Never fabricate data",
    "## Never send email or messages unasked",
    "## Autonomy",
    "## When your action needs approval",
    "## Security",
    "## Untrusted content",
    "## Internal details",
    "## Time",
    "## Memory",
    "## People and companies",
    "## Where things go",
    "## Routines and briefs",
]


def _press(rpc: Rpc, instruction: str) -> list[Json]:
    rpc.call("compose.submit", {"instruction": instruction, "screen": SCREEN})
    return rpc.events_until_complete()


def test_a_press_shows_the_status_line_while_it_works_then_the_result_and_no_steps(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    fake_openai.reply("Checking now.", ToolCall("WebSearch", {"query": "Acme renewal"}))
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}))
    fake_openai.reply("Acme renews on 1 March.")

    events = _press(rpc, "when does Acme renew?")

    assert [(event["type"], event["payload"].get("text")) for event in events] == [
        ("message.delta", "Checking now."),
        ("message.retract", "Checking now."),
        ("status_line.set", "is digging around"),
        ("status_line.set", "is thinking back"),
        ("message.delta", "Acme renews on 1 March."),
        ("status_line.cleared", None),
        ("message.complete", "Acme renews on 1 March."),
    ]
