"""A computerUse Subagent's website card shows in the chat that started it, as a helper passes
its approval cards up to the chat."""

import pytest

from tests.api.rpc import Rpc
from tests.api.test_ws_browser_send import rosas_removal
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.reviewer import hold_what_reaches_people

# A chat's own run streams no steps (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


@pytest.fixture(autouse=True)
def nobody_asked(fake_openai: FakeOpenAI) -> None:
    hold_what_reaches_people(fake_openai)


def test_a_subagents_website_card_is_heard_in_the_chat_that_started_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, heard = rosas_removal(fake_openai, rpc, fake_cloud_computer)

    requested = [e for e in heard if e["type"] == "approval.request"]

    assert [e["session_id"] for e in requested] == [session]


def test_a_subagents_website_card_shows_in_its_chat_under_the_task_call_that_started_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, _ = rosas_removal(fake_openai, rpc, fake_cloud_computer)
    [card] = rpc.call("approval.list")["cards"]

    [reply] = [
        m
        for m in rpc.call("session.history", {"session_id": session})["messages"]
        if m["role"] == "atlas"
    ]
    parts = [
        (p["kind"], p.get("tool_call_id") or p.get("card", {}).get("id")) for p in reply["parts"]
    ]

    task_step = parts.index(("tool", "start"))
    assert parts[task_step + 1] == ("approval", card["id"])
