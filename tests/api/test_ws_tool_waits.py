"""The rep sees Atlas waiting on a busy provider: while a tool step waits before trying Slack,
Google or Microsoft again, the session's clients get tool.waiting naming the step, the provider,
why and about how long, and tool.waiting again with no wait once it is over; live, on catching up
and on reloading. Stop still ends the wait at once. Waits are recorded, never slept."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.tools.registry import namespace_of
from tests.api.conftest import Waits
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.slack_cards import ASKED_LINK, ESOTERIA, connect_esoteria
from tests.api.slack_chat import connect_slack
from tests.fakes.documents import pdf_with
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.google_data import Mail
from tests.fakes.slack_content import SlackChannel, SlackFile, SlackPost
from tests.waits import HANG_GUARD

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


type Json = dict[str, Any]

# A busy channel in Esoteria: 40 messages a minute apart, the newest last.
BUSY = (
    SlackChannel("C0BUSY", "busy", members=("U0ROWAN", "U0SAM")),
    *[
        SlackPost("C0BUSY", "U0SAM", f"{1791550000 + 60 * n}.000100", f"Note {n}")
        for n in range(40)
    ],
)
QUOTE = SlackFile("F0QUOTE", "Quote.pdf", pdf_with("Enterprise price is $40 per seat"), "U0SAM")
GLOBEX = SlackWorkspace("T0GLOBEX", "Globex", "globex")
ROWAN_IN_GLOBEX = SlackMember("U0ROWANG", "rowan@globex.com", real_name="Rowan K", handle="rowan")
READ_LIMIT = "it limits how often Atlas may read"
READ_LIMITED = {"provider": "Slack", "reason": READ_LIMIT, "seconds": 60, "permission": None}


@pytest.fixture
def esoteria(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_esoteria(rpc, browser, fake_slack)
    fake_slack.content(ESOTERIA).add(*BUSY, QUOTE)


def start_reading_on(
    fake_openai: FakeOpenAI, rpc: Rpc, *then: str | Hold, bridge: bool = False
) -> Json:
    """Under Slack's throttle, a run that reads #busy and then reads on (call-2), which Slack
    makes wait; `then` is the reply after it. The session as created, once call-2's step started."""
    for call_id, arguments in [
        ("call-1", {"channel": "busy"}),
        ("call-2", {"channel": "busy", "cursor": "15"}),
    ]:
        fake_openai.reply(
            ToolCall(
                "CallDynamicTool" if bridge else "ReadSlackConversation",
                {"namespace": "slack", "toolName": "ReadSlackConversation", "arguments": arguments}
                if bridge
                else arguments,
                call_id=call_id,
            )
        )
    fake_openai.reply(*(then or ("Done.",)))
    created = rpc.call("session.create")
    rpc.call("prompt.submit", {"session_id": created["session_id"], "text": "Read it all"})
    while (event := rpc.event())["type"] != "tool.start" or (
        event["payload"]["tool_call_id"] != "call-2"
    ):
        pass
    return created


def run_once(
    fake_openai: FakeOpenAI, rpc: Rpc, tool: str, arguments: Json, *, bridge: bool = False
) -> list[Json]:
    """A chat run in which the model calls `tool` once (call-1): the run's events."""
    call = (
        ToolCall(
            "CallDynamicTool",
            {"namespace": namespace_of(tool), "toolName": tool, "arguments": arguments},
            call_id="call-1",
        )
        if bridge
        else ToolCall(tool, arguments, call_id="call-1")
    )
    fake_openai.reply(call)
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    return rpc.submit(session_id, "Go ahead")


def steps_of(events: list[Json]) -> list[tuple[str, str, Json | None]]:
    """The tool events among `events`: each one's type, step and wait (None but on tool.waiting)."""
    return [
        (event["type"], event["payload"]["tool_call_id"], event["payload"].get("wait"))
        for event in events
        if event["type"].startswith("tool.")
    ]


def waited_once(wait: Json) -> list[tuple[str, str, Json | None]]:
    """call-1's step, as it goes when it waits once."""
    return [
        ("tool.start", "call-1", None),
        ("tool.waiting", "call-1", wait),
        ("tool.waiting", "call-1", None),
        ("tool.complete", "call-1", None),
    ]


@pytest.mark.usefixtures("esoteria")
def test_while_slacks_throttle_holds_a_read_the_step_says_atlas_waits_until_it_reads_on(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, waits: Waits
) -> None:
    fake_slack.throttle()
    waits.hold = Hold()
    start_reading_on(fake_openai, rpc)
    waits.hold.wait_reached()

    waiting = rpc.event()
    waits.hold.release()
    rest = rpc.events_until_complete()

    assert (waiting["type"], waiting["payload"]) == (
        "tool.waiting",
        {"tool_call_id": "call-2", "wait": READ_LIMITED},
    )
    assert steps_of(rest) == [
        ("tool.waiting", "call-2", None),
        ("tool.complete", "call-2", None),
    ]
    assert waits == [60]


@pytest.mark.usefixtures("esoteria")
@pytest.mark.parametrize(
    ("tool", "arguments", "method", "reason"),
    [
        ("SearchSlack", {"words": "meet"}, "search.messages", "it's busy"),
        ("slack_send", {"channel": "#deals", "text": "Signed."}, "conversations.list", "it's busy"),
        ("slack_send", {"link": ASKED_LINK, "text": "Yes."}, "conversations.replies", READ_LIMIT),
        ("ReadConnectedFile", {"file_id": "F0QUOTE"}, "files.info", "it's busy"),
    ],
)
def test_every_slack_tool_shows_its_wait_on_a_busy_slack(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_slack: FakeSlack,
    tool: str,
    arguments: Json,
    method: str,
    reason: str,
) -> None:
    fake_slack.busy(method, 1, retry_after=5)

    events = run_once(fake_openai, rpc, tool, arguments)

    assert steps_of(events) == waited_once(
        {"provider": "Slack", "reason": reason, "seconds": 5, "permission": None}
    )


@pytest.mark.parametrize("bridge", [False, True])
def test_each_wait_on_googles_ladder_shows_while_it_lasts(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, bridge: bool
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    fake_google.mailbox("rowan@example.com").add(Mail("t1", "Priya <priya@acme.com>", "Contract"))
    fake_google.busy_gmail("rowan@example.com", times=2)

    events = run_once(fake_openai, rpc, "SearchEmailThreads", {"words": "contract"}, bridge=bridge)

    busy = {"provider": "Google", "reason": "it's busy", "permission": None}
    assert steps_of(events) == [
        ("tool.start", "call-1", None),
        ("tool.waiting", "call-1", {**busy, "seconds": 2}),
        ("tool.waiting", "call-1", None),
        ("tool.waiting", "call-1", {**busy, "seconds": 10}),
        ("tool.waiting", "call-1", None),
        ("tool.complete", "call-1", None),
    ]


def test_a_wait_on_microsoft_shows_while_it_lasts(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, "rowan@contoso.com")
    fake_microsoft.mailbox("rowan@contoso.com").add(
        OutlookMail("m1", "c1", "Raj <raj@acme.com>", "Contract")
    )
    fake_microsoft.throttle(1, status=503, retry_after=3)

    events = run_once(fake_openai, rpc, "SearchEmailThreads", {"words": "contract"})

    assert steps_of(events) == waited_once(
        {"provider": "Microsoft", "reason": "it's busy", "seconds": 3, "permission": None}
    )


@pytest.mark.usefixtures("esoteria")
def test_a_step_waiting_on_two_workspaces_at_once_shows_one_wait_until_both_are_over(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    waits: Waits,
) -> None:
    connect_slack(rpc, browser, fake_slack, GLOBEX, ROWAN_IN_GLOBEX)
    fake_slack.busy("search.messages", 2, retry_after=5)
    waits.hold = Hold()
    fake_openai.reply(ToolCall("SearchSlack", {"words": "meet"}, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Search Slack"})
    deadline = time.monotonic() + HANG_GUARD
    while len(waits) < 2:
        assert time.monotonic() < deadline, "both workspaces should be waiting"
        time.sleep(0.01)

    waits.hold.release()
    events = rpc.events_until_complete()

    assert steps_of(events) == waited_once(
        {"provider": "Slack", "reason": "it's busy", "seconds": 5, "permission": None}
    )


@pytest.mark.usefixtures("esoteria")
@pytest.mark.parametrize("bridge", [False, True])
def test_stop_while_a_step_waits_ends_the_wait_and_its_line_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, waits: Waits, bridge: bool
) -> None:
    fake_slack.throttle()
    waits.hold = Hold()
    created = start_reading_on(fake_openai, rpc, bridge=bridge)
    waits.hold.wait_reached()
    assert rpc.event()["type"] == "tool.waiting"

    stopped = rpc.call("session.interrupt", {"session_id": created["session_id"]})
    events = rpc.events_until_complete()

    assert stopped == {"status": "interrupted"}
    assert steps_of(events) == [
        ("tool.waiting", "call-2", None),
        ("tool.complete", "call-2", None),
    ]
    assert events[-1]["payload"]["status"] == "interrupted"


@pytest.mark.usefixtures("esoteria")
def test_a_client_opening_the_session_while_a_step_waits_is_told_of_the_wait(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc, fake_slack: FakeSlack, waits: Waits
) -> None:
    fake_slack.throttle()
    waits.hold = Hold()
    created = start_reading_on(fake_openai, rpc)
    assert rpc.event()["type"] == "tool.waiting"

    with client.websocket_connect("/ws") as other_socket:
        joined = Rpc(other_socket).call("session.resume", {"session_id": created["session_id"]})
    waits.hold.release()
    rpc.events_until_complete()

    assert joined["inflight"]["waiting"] == {"tool_call_id": "call-2", "wait": READ_LIMITED}


@pytest.mark.usefixtures("esoteria")
def test_a_client_back_after_a_wait_ended_is_not_left_showing_it(
    fake_openai: FakeOpenAI, client: TestClient, fake_slack: FakeSlack, waits: Waits
) -> None:
    fake_slack.throttle()
    waits.hold, answering = Hold(), Hold()
    with client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        created = start_reading_on(fake_openai, rpc, "Read ", answering, "it all.")
        waiting = rpc.event()
    waits.hold.release()
    answering.wait_reached()

    with client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        caught_up = rpc.call(
            "session.events.since",
            {
                "session_id": created["session_id"],
                "epoch": created["epoch"],
                "last_seen": waiting["seq"],
            },
        )
        reloaded = rpc.call("session.resume", {"session_id": created["session_id"]})
        answering.release()
        rpc.events_until_complete()

    assert waiting["type"] == "tool.waiting"
    assert steps_of(caught_up["events"]) == [
        ("tool.waiting", "call-2", None),
        ("tool.complete", "call-2", None),
    ]
    assert reloaded["inflight"]["waiting"] is None


def test_an_approved_send_retries_a_busy_provider_without_sending_twice(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    waits: Waits,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, "rowan@contoso.com")
    fake_microsoft.throttle(1, retry_after=4, only="/send")
    events = run_once(
        fake_openai,
        rpc,
        "email_send",
        {"to": ["raj@acme.com"], "subject": "Hi", "body": "Hello."},
    )
    from tests.api.action_decisions import commit

    assert waits == []
    assert commit(fake_openai, rpc, events)["status"] == "sent"
    assert waits == [4]
    assert len(fake_microsoft.mailbox("rowan@contoso.com").sent) == 1
    assert rpc.call("task.list")["tasks"][0]["status"] == "completed"
