"""A Mac that goes to sleep while a run is under way: each Mac tool call that can't reach it tells
the model to do the rest of the work without the Mac, as the Task note of a run that started
without it does (`capabilities.MAC_OFFLINE`), while the step the user sees keeps its own words.
The reminder says the same: "The user's computer is offline, so local egress through it is
paused"."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall

# Observed through the step events a run without SendToUser streams.
pytestmark = pytest.mark.usefixtures("streaming_chat")

type Json = dict[str, Any]

WITHOUT_THE_MAC = "Do the rest of the work without the user's Mac; Mac work waits until it's back."
GONE = "Rowan's MacBook Pro went away before it answered: it may have gone to sleep."
AWAY = (
    "Files is switched on for Rowan's MacBook Pro, which isn't reachable right now: it may be"
    " asleep, or Atlas isn't running on it."
)


def _step(events: list[Json]) -> Json:
    return next(e for e in events if e["type"] == "tool.complete")["payload"]


def test_a_mac_that_sleeps_while_it_is_asked_tells_the_model_to_carry_on_without_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
        mac.next_ask()
    events = rpc.events_until_complete()

    assert tool_output(fake_openai) == {"error": GONE, "next": WITHOUT_THE_MAC}
    assert _step(events)["summary"] == GONE


def test_a_mac_that_slept_before_the_call_tells_the_model_to_carry_on_without_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    started = Hold()
    fake_openai.reply(
        started, ToolCall("SearchComputerFiles", {"words": "Acme pricing"}, call_id="call-1")
    )
    fake_openai.reply("Done.")
    with mac_on_the_line(client, "mac_files"):
        session_id = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": session_id, "text": "Find the Acme pricing deck"})
        started.wait_reached()
    started.release()
    events = rpc.events_until_complete()

    assert tool_output(fake_openai) == {"error": AWAY, "next": WITHOUT_THE_MAC}
    assert _step(events)["summary"] == AWAY


def test_a_mac_tool_called_in_a_run_that_started_without_the_mac_says_to_carry_on_without_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files"):
        pass
    start_run(fake_openai, rpc, "SearchComputerFiles", {"words": "Acme pricing"})
    rpc.events_until_complete()

    assert tool_output(fake_openai) == {"error": AWAY, "next": WITHOUT_THE_MAC}
