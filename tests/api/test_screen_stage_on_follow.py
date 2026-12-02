"""A window that follows a chat again (opening it, a reload) hears the cloud computer's stage the
engine already holds for that chat with `screen.endings`, so its Cloud computer entry says Sleeping,
or why it can't be used, before the engine's next change: the engine pushes only changes, and only
to chats it told before. Without its page or task, so it never opens the Screen by itself; nothing
for a chat the engine hasn't told since it started, whose stage would only be a guess."""

import pytest

from atlas.integrations.machine_broker import Waking
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser import PRICING, PRICING_SNAPSHOT
from tests.api.tool_runs import browse_heard
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

OUT_OF_HOURS = (
    "The cloud computer has used its 200 hours for this month, so it can't wake until the month is "
    "over: an admin can raise the limit."
)


@pytest.fixture(autouse=True)
def named(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot=PRICING_SNAPSHOT)


def browsed(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    """A chat whose computerUse helper opened Acme's pricing: its session."""
    session, _ = browse_heard(
        fake_openai, rpc, "Open Acme's pricing", ToolCall("OpenUrl", {"url": PRICING})
    )
    return session


def test_a_chat_that_used_it_hears_the_stage_held_without_its_page_or_task(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = browsed(fake_openai, rpc)

    answer = rpc.call("screen.endings", {"session_id": session})

    assert answer["computer"] == {
        "state": "ready",
        "text": "Using the cloud computer",
        "page_title": None,
        "page_url": None,
        "task_id": None,
        "route": "cloud",
        "held_by": "atlas",
        "lifecycle": "ready",
    }


def test_a_stage_that_cant_be_used_comes_with_why(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.broker.answers(Waking("out_of_hours", OUT_OF_HOURS))
    session = browsed(fake_openai, rpc)

    computer = rpc.call("screen.endings", {"session_id": session})["computer"]

    assert (computer["lifecycle"], computer["text"]) == ("out_of_hours", OUT_OF_HOURS)


def test_a_chat_not_told_since_the_engine_started_hears_no_stage(rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]

    assert rpc.call("screen.endings", {"session_id": session}) == {"endings": [], "computer": None}
