"""Runs take turns on the cloud computer's browser: a browser tool waits while another session
holds it, the orb hears so, and a run lets go of the browser when it ends, however it ends. The
run that browses is the chat's computerUse Subagent."""

import time

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser import PRICING, PRICING_SNAPSHOT
from tests.api.tool_runs import Json, browse_heard, in_computer_use, run_tool, subagent_steps
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, Part, ToolCall
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


@pytest.fixture(autouse=True)
def named(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot=PRICING_SNAPSHOT)


def stop(rpc: Rpc, session_id: str) -> list[Json]:
    """Press Stop mid-run: every event of the run from here, through its message.complete."""
    request_id = rpc.send("session.interrupt", {"session_id": session_id})
    events: list[Json] = []
    while (frame := rpc.frame()).get("id") != request_id:
        events.append(frame["params"])
    return events + rpc.events_until_complete()


def updates(events: list[Json]) -> list[Json]:
    return [event["payload"] for event in events if event["type"] == "computer.update"]


def chat_ended(events: list[Json], session_id: str) -> list[str]:
    """How the chat's run ended, as its message.complete among `events` says."""
    return [
        event["payload"]["status"]
        for event in events
        if event["type"] == "message.complete" and event.get("session_id") == session_id
    ]


def chat(body: Json) -> bool:
    return not in_computer_use(body) and not is_side_call(body)


def opening_pricing(fake_openai: FakeOpenAI, rpc: Rpc, *then: Part) -> str:
    """The rep asks for Acme's pricing; the chat hands it to a computerUse Subagent it waits for,
    which opens the page and then says `then`. The chat's session, its run still going."""
    asked = "Open Acme's pricing"
    start = {
        "subagent_type": "computerUse",
        "description": "Acme's pricing",
        "prompt": asked,
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("Task", start), when=chat)
    fake_openai.fallback_reply("Done.", when=chat)
    fake_openai.reply(ToolCall("OpenUrl", {"url": PRICING}, call_id="call-1"), when=in_computer_use)
    if then:
        fake_openai.reply(*then, when=in_computer_use)
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": asked})
    return session_id


def subagent(rpc: Rpc) -> Json:
    """The chat's Subagent, once it has started."""
    deadline = time.monotonic() + HANG_GUARD
    while not (children := [t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    return children[0]


def test_a_browser_tool_waits_its_turn_and_the_orb_hears_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.busy_next(2)

    _, events = browse_heard(
        fake_openai,
        rpc,
        "Open Acme's pricing",
        ToolCall("OpenUrl", {"url": PRICING}, call_id="call-1"),
    )

    # The rep's window hears the cloud computer's updates while the chat's Subagent browses.
    heard = updates(events)
    assert heard, "the rep's window heard nothing of the cloud computer"
    ready = heard[-1]
    assert isinstance(ready["task_id"], str) and ready["task_id"]
    assert heard == [
        {
            "state": "waiting_for_turn",
            "text": "Waiting for the cloud computer…",
            "page_title": None,
            "page_url": None,
            "task_id": None,
            "route": "cloud",
            "held_by": "atlas",
            "lifecycle": "ready",
        },
        {
            "state": "ready",
            "text": "Using the cloud computer",
            "page_title": "Acme pricing",
            "page_url": PRICING,
            "task_id": ready["task_id"],
            "route": "cloud",
            "held_by": "atlas",
            "lifecycle": "ready",
        },
    ]
    navigations = [
        request for request in fake_cloud_computer.requests if request.path == "/browser/navigate"
    ]
    assert len(navigations) == 3
    [step] = subagent_steps(rpc)
    assert step["summary"] == "Opened Acme pricing (https://acme.com/pricing)."


def test_the_run_lets_go_of_the_browser_when_it_ends(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    release = fake_cloud_computer.requests[-1]
    assert release.path == "/browser/release"
    # The Subagent browsed in the chat's browser, which its run lets go of.
    [chat] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"] is None]
    assert called.session_id != chat["session_id"]
    assert release.body["session_id"] == chat["session_id"]


def test_a_run_that_never_used_the_browser_lets_nothing_go(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_openai.reply("Hi.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Hi")

    assert fake_cloud_computer.requests == []


def test_a_stopped_run_lets_go_of_the_browser_too(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    hold = Hold()
    session_id = opening_pricing(fake_openai, rpc, "Reading", hold, " it now")
    hold.wait_reached()
    before = len(fake_cloud_computer.requests)

    stop(rpc, session_id)

    # The cloud computer's upkeep may also clean up after the stopped task once it ends.
    deadline = time.monotonic() + HANG_GUARD
    while "/browser/release" not in [r.path for r in fake_cloud_computer.requests[before:]]:
        assert time.monotonic() < deadline, "the stopped Subagent never let go of the browser"
        time.sleep(0.05)
    [release] = [r for r in fake_cloud_computer.requests[before:] if r.path == "/browser/release"][
        :1
    ]
    # The chat's browser, which its Subagent drove.
    assert release.body["session_id"] == session_id


def test_stop_ends_a_wait_for_the_browser(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.busy_next(1_000_000)
    fake_cloud_computer.wait_hold = Hold()
    session_id = opening_pricing(fake_openai, rpc)
    fake_cloud_computer.wait_hold.wait_reached()

    events = stop(rpc, session_id)

    while not (said := chat_ended(events, session_id)):
        events += rpc.events_until_complete(session_id=session_id)
    assert said == ["interrupted"]
    # The Subagent stops with the chat; a stopped run records no result for its last step.
    deadline = time.monotonic() + HANG_GUARD
    while subagent(rpc)["status"] != "stopped":
        assert time.monotonic() < deadline, subagent(rpc)
        time.sleep(0.05)
