"""Early wake: as a run begins, a request that likely needs the cloud computer (a link, browsing
words, a chat that used it already) starts its wake before the model's first step, so most of the
wake is hidden; a question only email or calendar answers leaves it asleep. The guess goes through
the same pricing and hours gate as a real wake, and a wrong one fails nothing."""

import time
from collections.abc import Callable

import pytest

from atlas.integrations.machine_broker import ComputerUsage, UsageUnavailable
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser import PRICING, PRICING_SNAPSHOT
from tests.api.tool_runs import Json, browse, in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


@pytest.fixture(autouse=True)
def named(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot=PRICING_SNAPSHOT)


def eventually(check: Callable[[], bool]) -> bool:
    """Whether `check` holds within `HANG_GUARD`: the engine runs on another thread."""
    deadline = time.monotonic() + HANG_GUARD
    while not check():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.01)
    return True


def held_at_first_call(fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, text: str) -> Hold:
    """Send `text`, its first model call held before it asks for a step: the run has begun and
    nothing has been asked of the cloud computer yet."""
    hold = Hold()

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    fake_openai.reply(
        hold,
        ToolCall(
            "Task",
            {
                "subagent_type": "computerUse",
                "description": "The pricing page",
                "prompt": f"Open {PRICING} and report the plans.",
                "run_in_background": False,
            },
        ),
        when=chat,
    )
    fake_openai.reply(ToolCall("OpenUrl", {"url": PRICING}, call_id="call-1"), when=in_computer_use)
    fake_openai.reply("Status: done", when=in_computer_use)
    fake_openai.reply("Done.", when=chat)
    rpc.call("prompt.submit", {"session_id": session_id, "text": text})
    hold.wait_reached()
    return hold


def finish(hold: Hold, rpc: Rpc, session_id: str) -> list[Json]:
    hold.release()
    return rpc.events_until_complete(session_id=session_id)


def answered(events: list[Json]) -> Json:
    return events[-1]["payload"]


def test_a_browsing_request_starts_the_wake_before_the_first_browser_step(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session_id = rpc.call("session.create")["session_id"]

    hold = held_at_first_call(fake_openai, rpc, session_id, f"Open {PRICING} and read the plans")

    assert eventually(lambda: fake_cloud_computer.broker.wakes == 1)
    assert fake_cloud_computer.paths() == []
    assert fake_cloud_computer.broker.reasons == ["a link in the request"]
    events = finish(hold, rpc, session_id)
    assert answered(events)["status"] == "complete"
    assert fake_cloud_computer.paths() == ["/browser/navigate"]


def test_an_email_only_request_leaves_the_cloud_computer_asleep(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_openai.reply("Dana asked to move the renewal call to Thursday.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "What did Dana from acme.com say in her last email?")

    assert answered(events)["status"] == "complete"
    assert fake_cloud_computer.broker.wakes == 0


def test_a_chat_that_browsed_earlier_wakes_it_on_its_next_message(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session_id = browse(
        fake_openai,
        rpc,
        "Open Acme's pricing",
        ToolCall("OpenUrl", {"url": PRICING}, call_id="call-0"),
    )
    assert fake_cloud_computer.broker.reasons == [""]
    fake_cloud_computer.now += 61  # long enough that the engine no longer knows it awake

    hold = held_at_first_call(fake_openai, rpc, session_id, "Which plan is cheapest?")

    assert eventually(lambda: fake_cloud_computer.broker.wakes == 2)
    assert fake_cloud_computer.broker.reasons[1] == "the chat used the cloud computer"
    assert fake_cloud_computer.paths() == ["/browser/navigate"]
    finish(hold, rpc, session_id)


@pytest.mark.parametrize(
    "meter",
    [
        ComputerUsage("local-test-computer", 0, 0, pricing_configured=False),
        ComputerUsage("local-test-computer", 720_000, 0.1, True, out_of_hours=True),
        UsageUnavailable("unavailable"),
    ],
    ids=["pricing unset", "hours used", "usage unknown"],
)
def test_a_guess_the_gate_refuses_doesnt_wake_it_or_fail_the_turn(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    meter: ComputerUsage | UsageUnavailable,
) -> None:
    fake_cloud_computer.broker.meter = meter
    fake_openai.reply("Their pricing page lists three plans.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, f"Browse {PRICING} for me")

    assert answered(events)["status"] == "complete"
    assert fake_cloud_computer.broker.wakes == 0


def test_a_wrong_guess_costs_only_the_wake(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_openai.reply("Yes, that's the link Dana sent on Monday.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, f"Is {PRICING} the link Dana sent?")

    assert answered(events)["status"] == "complete"
    assert answered(events)["text"] == "Yes, that's the link Dana sent on Monday."
    assert fake_cloud_computer.broker.wakes == 1
    assert fake_cloud_computer.paths() == []


def test_a_guess_whose_wake_breaks_fails_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.broker.breaks = True
    fake_openai.reply("Yes, that's the link Dana sent on Monday.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, f"Is {PRICING} the link Dana sent?")

    assert answered(events)["status"] == "complete"
    assert answered(events)["text"] == "Yes, that's the link Dana sent on Monday."
