"""A sleeping cloud computer wakes when Atlas's computerUse Subagent needs it: the machine broker
starts it, the chat's orb hears "starting" then "ready", and a cloud computer that can't wake
(out of hours, unavailable) says why. Stop ends a wait for it at once."""

import time

import pytest

from atlas.integrations.machine_broker import Waking
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser import PRICING, PRICING_SNAPSHOT
from tests.api.test_ws_browser_turns import updates
from tests.api.tool_runs import Json, browse_heard, in_computer_use, subagent_steps, tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import HANG_GUARD

STARTING = {
    "state": "starting",
    "text": "Starting the cloud computer…",
    "page_title": None,
    "page_url": None,
    "task_id": None,
    "route": "cloud",
    "held_by": "atlas",
    "lifecycle": "starting",
}
READY = {
    "state": "ready",
    "text": "Using the cloud computer",
    "page_title": None,
    "page_url": None,
    "task_id": None,
    "route": "cloud",
    "held_by": "atlas",
    "lifecycle": "ready",
}
ON_PRICING = {**READY, "page_title": "Acme pricing", "page_url": PRICING}


@pytest.fixture(autouse=True)
def named(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot=PRICING_SNAPSHOT)


def open_pricing(fake_openai: FakeOpenAI, rpc: Rpc) -> list[Json]:
    """The chat's computerUse Subagent opens Acme's pricing; what the chat heard."""
    return browse_heard(
        fake_openai,
        rpc,
        "Open Acme's pricing",
        ToolCall("OpenUrl", {"url": PRICING}, call_id="call-1"),
    )[1]


def step_of(rpc: Rpc) -> Json:
    """The computerUse Subagent's first step, as the Task panel shows it, and whether it worked."""
    step = subagent_steps(rpc)[0]
    return {
        **step,
        "ok": step["status"] == "completed"
        and not step["summary"].startswith(("The cloud computer", "This profile", "Atlas stopped")),
    }


def test_a_sleeping_cloud_computer_wakes_and_the_orb_hears_starting_then_ready(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.broker.answers(Waking("starting"), Waking("starting"))

    events = open_pricing(fake_openai, rpc)

    task_id = updates(events)[-1]["task_id"]
    assert isinstance(task_id, str) and task_id
    assert updates(events) == [STARTING, READY, {**ON_PRICING, "task_id": task_id}]
    assert fake_cloud_computer.waits == [2.0, 2.0]
    assert step_of(rpc)["ok"] is True


def test_an_awake_cloud_computer_isnt_woken_again_for_each_step(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _, events = browse_heard(
        fake_openai,
        rpc,
        "Open Acme's pricing and read it again",
        ToolCall("OpenUrl", {"url": PRICING}, call_id="call-1"),
        ToolCall("ReadPageElements", {}, call_id="call-2"),
    )

    assert fake_cloud_computer.broker.wakes == 1
    assert [update["state"] for update in updates(events)] == ["ready", "ready"]


def test_a_cloud_computer_awake_a_minute_ago_is_checked_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    open_pricing(fake_openai, rpc)
    fake_cloud_computer.now += 61

    open_pricing(fake_openai, rpc)

    assert fake_cloud_computer.broker.wakes == 2


@pytest.mark.parametrize(
    "waking",
    [
        Waking(
            "out_of_hours",
            "The cloud computer has used its 200 hours for this month, so it can't wake until the "
            "month is over: an admin can raise the limit.",
        ),
        Waking("unavailable", "This profile has no cloud computer: an admin creates it."),
    ],
)
def test_a_cloud_computer_that_cant_wake_says_why_and_nothing_is_asked_of_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, waking: Waking
) -> None:
    fake_cloud_computer.broker.answers(waking)

    events = open_pricing(fake_openai, rpc)

    assert updates(events) == [
        {
            "state": waking.state,
            "text": waking.reason,
            "page_title": None,
            "page_url": None,
            "task_id": None,
            "route": "cloud",
            "held_by": "atlas",
            "lifecycle": waking.state,
        }
    ]
    output = tool_output(fake_openai, "call-1")
    assert output["error"] == waking.reason
    assert fake_cloud_computer.paths() == []


def test_a_cloud_computer_that_fell_asleep_meanwhile_is_woken_and_asked_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.asleep_for_next(1)
    fake_cloud_computer.broker.answers(Waking("ready"), Waking("starting"))

    open_pricing(fake_openai, rpc)

    assert step_of(rpc)["ok"] is True
    assert fake_cloud_computer.broker.wakes == 3  # at first, then again once it didn't answer
    assert fake_cloud_computer.paths() == ["/browser/navigate"]


def test_stop_ends_a_wait_for_the_cloud_computer_to_wake(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.broker.answers(*[Waking("starting")] * 1_000)
    fake_cloud_computer.wait_hold = Hold()
    start = {
        "subagent_type": "computerUse",
        "description": "Acme's pricing",
        "prompt": "Open Acme's pricing",
    }
    fake_openai.reply(ToolCall("Task", start), when=lambda b: not in_computer_use(b))
    fake_openai.reply("Opening it.", when=lambda b: not in_computer_use(b))
    fake_openai.reply(ToolCall("OpenUrl", {"url": PRICING}, call_id="call-1"), when=in_computer_use)
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Open Acme's pricing"})
    fake_cloud_computer.wait_hold.wait_reached()

    # The chat's turn has ended; its Stop stops the Subagent still waiting.
    rpc.call("session.interrupt", {"session_id": session_id})

    deadline = time.monotonic() + HANG_GUARD
    while any(t["status"] != "stopped" for t in rpc.call("task.list")["tasks"]):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert fake_cloud_computer.paths() == []
