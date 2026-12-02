"""Starting a campaign or sequence in an app, or adding people to one that is sending, waits on a
launch card: `RunAppAction` on one of Hunter's sequence launches proposes an `app.launch` card (the
app, the action, the sequence and how many people) and returns at once, sending nothing; Approve
runs that exact call once, without the model, and records what came back; Dismiss sends nothing;
it can't be edited; a restart never runs it twice; tasks and routines leave it waiting."""

import json
import time
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store.db import connect
from tests.api.action_decisions import commit, woken_told
from tests.api.apollo_chat import run_tool
from tests.api.app_sign_ins import connect_app
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.tool_results import result_item, tools_own
from tests.fakes.clock import MovableClock
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.mcp_vendors import serve_hunter_tools
from tests.left_out_pages import left_out
from tests.waits import HANG_GUARD

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


type Json = dict[str, Any]

VIVEK = VendorUser("vivek@esoteria.ai", name="Vivek K", team="1001")
START = {"app": "hunter", "action": "Start-Sequence", "arguments": {"id": "42"}}
ADD_THREE = {
    "app": "hunter",
    "action": "Add-Sequence-Recipients",
    "arguments": {"id": 42, "emails": ["anna@werk1.de", "ben@werk1.de"], "lead_ids": [9]},
}


@pytest.fixture
def hunter(rpc: Rpc, browser: TestClient, fake_hunter: FakeMcpVendor) -> FakeMcpVendor:
    """Vivek's Hunter, connected, its server listing some of Hunter's tools, adding recipients to
    a sequence among them; its requests start empty after."""
    serve_hunter_tools(fake_hunter)
    fake_hunter.add_tool(
        "Add-Sequence-Recipients",
        {"data": {"recipients_added": 3, "skipped_recipients": None}},
        description="Add recipients to a sequence. The email might be sent shortly after.",
    )
    connect_app(rpc, browser, fake_hunter, VIVEK)
    fake_hunter.requests.clear()
    return fake_hunter


def propose(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> tuple[str, list[Json]]:
    """A chat run in which the model calls RunAppAction once; the session and its events."""
    fake_openai.reply(ToolCall("RunAppAction", arguments, call_id="call-1"))
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, "Start my Hunter sequence 42")


def output_of(fake_openai: FakeOpenAI, call_id: str) -> str:
    """What the tool call `call_id` gave back to the model, as the latest request sent it."""
    return result_item(fake_openai, call_id)["output"]


def tool_output(fake_openai: FakeOpenAI) -> Json:
    """The tool's own answer to the run's one call, apart from the engine's news on it."""
    return tools_own(result_item(fake_openai, "call-1"))


def test_starting_a_sequence_proposes_a_launch_card_and_sends_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    session_id, events = propose(fake_openai, rpc, START)

    card = card_of(events)
    assert card["kind"] == "app.launch"
    assert card["session_id"] == session_id
    assert card["account"] == "vivek@esoteria.ai"
    assert card["summary"] == "Run start sequence in Hunter"
    assert card["status"] == "pending"
    assert card["app_action"] is None
    assert card["app_launch"] == {
        "app": "Hunter",
        "action": "Start-Sequence",
        "called": "sequence",
        "campaign": "42",
        "people": None,
        # The sequence's own line names it; no raw id line.
        "runs_on": [],
        "outcome": None,
    }
    assert tool_output(fake_openai) == {
        "card": f"“{card['summary']}” is now a card in the chat (id: {card['id']}).",
        "approval_id": card["id"],
        "message": "Proposed: running Start-Sequence in Hunter (sequence 42, everyone in it) is"
        " waiting for the user's approval in Atlas, since its people get emails at once. Nothing"
        " has been sent. What Hunter answers reaches you with the user's next message once they"
        " approve.",
    }
    assert started(hunter) == []


def test_the_sequence_reads_by_the_name_the_work_read_it_by_and_no_id_line_shows(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.add_tool(
        "List-Sequences",
        {"data": {"sequences": [{"id": 42, "name": "Q4 founders"}]}},
        description="List the sequences of your Hunter account.",
        annotations={"readOnlyHint": True},
    )
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {"app": "hunter", "action": "List-Sequences", "arguments": {}},
            call_id="call-0",
        )
    )
    _, events = propose(fake_openai, rpc, START)

    card = card_of(events)
    assert card["app_launch"]["campaign"] == "Q4 founders"
    assert card["app_launch"]["runs_on"] == []
    assert "(sequence Q4 founders, everyone in it)" in tool_output(fake_openai)["message"]


def test_a_sequence_the_work_never_read_reads_by_the_name_hunter_gives_it(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.add_tool(
        "Get-Sequence",
        {"data": {"id": 42, "name": "Q4 founders", "status": "draft"}},
        description="Get one sequence of your Hunter account.",
        annotations={"readOnlyHint": True},
    )
    _, events = propose(fake_openai, rpc, START)

    card = card_of(events)
    assert card["app_launch"]["campaign"] == "Q4 founders"
    assert hunter.tool_calls == [("Get-Sequence", {"id": "42"})]


def test_adding_people_to_a_sequence_counts_them_on_the_card(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    _, events = propose(fake_openai, rpc, ADD_THREE)

    card = card_of(events)
    assert card["summary"] == "Run add sequence recipients in Hunter for 3 people"
    assert card["app_launch"]["campaign"] == "42"
    assert card["app_launch"]["people"] == 3
    assert card["app_launch"]["runs_on"] == [
        {"name": "Emails", "value": '["anna@werk1.de", "ben@werk1.de"]'},
        {"name": "Lead ids", "value": "[9]"},
    ]
    assert "(sequence 42, 3 people)" in tool_output(fake_openai)["message"]
    assert started(hunter) == []


def started(hunter: FakeMcpVendor) -> list[tuple[str, Json]]:
    """Each call of a launch Hunter was sent, as (tool, arguments)."""
    launches = ("Start-Sequence", "Add-Sequence-Recipients")
    return [(name, arguments) for name, arguments in hunter.tool_calls if name in launches]


def test_approve_runs_the_exact_call_once_and_records_what_came_back(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    _, events = propose(fake_openai, rpc, ADD_THREE)
    requests_before = len(fake_openai.requests)

    answered = decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert answered["status"] == "sending"
    assert [update["status"] for update in updates] == ["sending", "sent"]
    assert started(hunter) == [
        (
            "Add-Sequence-Recipients",
            {"id": 42, "emails": ["anna@werk1.de", "ben@werk1.de"], "lead_ids": [9]},
        )
    ]
    assert updates[-1]["app_launch"]["outcome"] == {
        "said": "Ran Add-Sequence-Recipients in Hunter.",
        "answer": '{"data": {"recipients_added": 3, "skipped_recipients": null}}',
    }
    assert updates[-1]["problem"] is None
    assert fake_openai.asked_nothing_new_since(requests_before)


def test_the_user_sees_a_launch_go_as_the_model_hears_it_launched_or_not(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    # The app takes a launch on, so the model hears the app accepted it (`approval_outcomes`):
    # the user sees it launching and launched, never a bare Allowed, and Didn't launch when the
    # app refused it, never a bare Failed.
    _, events = propose(fake_openai, rpc, START)
    decide(rpc, card_of(events), "approve")
    went = updates_until_settled(rpc)

    assert [update["outcome"]["word"] for update in went] == ["Launching…", "Launched"]

    hunter.fail("Start-Sequence", "Connect an email account before starting this sequence.")
    _, events = propose(fake_openai, rpc, START)
    decide(rpc, card_of(events), "approve")
    failed = updates_until_settled(rpc)[-1]["outcome"]

    assert (failed["state"], failed["word"]) == ("failed", "Didn't launch")


def test_dismiss_sends_nothing(fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor) -> None:
    _, events = propose(fake_openai, rpc, START)

    dismissed = decide(rpc, card_of(events), "dismiss")
    updates = updates_until_settled(rpc)

    assert dismissed["status"] == "dismissed"
    assert [update["status"] for update in updates] == ["dismissed"]
    assert started(hunter) == []


def test_the_card_cant_be_edited(fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor) -> None:
    _, events = propose(fake_openai, rpc, START)

    with pytest.raises(RpcError) as refused:
        decide(rpc, card_of(events), "approve", {"count": 2})

    assert refused.value.code == -32602
    assert refused.value.message == "These can't be changed on this card: count."
    assert rpc.call("approval.list")["cards"][0]["status"] == "pending"
    assert started(hunter) == []


def test_hunter_refusing_fails_the_card_in_its_words_with_nothing_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.fail("Start-Sequence", "Connect an email account before starting this sequence.")
    _, events = propose(fake_openai, rpc, START)

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "failed"
    assert updates[-1]["problem"] == (
        "Hunter said: Connect an email account before starting this sequence. Nothing was sent."
    )
    assert updates[-1]["app_launch"]["outcome"] is None


def test_an_address_that_bounced_elsewhere_is_not_enrolled_with_nobody_left_out(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    with closing(connect()) as database:
        # The bounce's own campaign event is beside the point here; only the address matters.
        database.execute("PRAGMA foreign_keys=OFF")
        database.execute(
            "INSERT INTO campaign_bounced_addresses VALUES ('anna@werk1.de','elsewhere',1.0)"
        )
        database.commit()
    add_anna = {
        "app": "hunter",
        "action": "Add-Sequence-Recipients",
        "arguments": {"id": 42, "emails": ["Anna@Werk1.de"]},
    }
    _, events = propose(fake_openai, rpc, add_anna)

    # Refused before any card: the rep is never offered a launch that can't go.
    assert not any(e["type"] == "approval.request" for e in events)
    assert started(hunter) == []


def test_someone_left_out_on_their_page_after_the_card_was_made_is_never_enrolled(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    add_anna = {
        "app": "hunter",
        "action": "Add-Sequence-Recipients",
        "arguments": {"id": 42, "emails": ["anna@werk1.de", "ben@werk1.de"]},
    }
    _, events = propose(fake_openai, rpc, add_anna)
    left_out("Anna@Werk1.de", by="them", why="Unsubscribed")

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "failed"
    assert updates[-1]["problem"] == "Current exclusions prevent sending to: anna@werk1.de"
    assert started(hunter) == []


@pytest.mark.parametrize("breaks", ["cut_off", "fail_on_its_side"])
def test_a_call_cut_off_or_failing_on_hunters_side_ends_unknown_and_is_never_tried_again(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor, breaks: str
) -> None:
    getattr(hunter, breaks)("Start-Sequence")
    _, events = propose(fake_openai, rpc, START)

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "unknown"
    assert updates[-1]["problem"] == (
        "Atlas can't tell whether Hunter ran Start-Sequence: check the sequence in Hunter before"
        " asking again."
    )
    assert len(started(hunter)) == 1


def test_a_call_cut_off_by_a_restart_is_unknown_and_never_run_again(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor, clock: MovableClock
) -> None:
    session_id, events = propose(fake_openai, rpc, START)
    hold = hunter.hold("Start-Sequence")
    decide(rpc, card_of(events), "approve")
    hold.wait_reached()

    restarted = create_app(
        openai=fake_openai.client(), clock=clock, providers=Providers(hunter.provider())
    )
    with rep_client(restarted) as client, client.websocket_connect("/ws") as socket:
        history = Rpc(socket).call("session.history", {"session_id": session_id})
    hold.release()
    updates_until_settled(rpc)

    reply = history["messages"][-1]
    card = next(part["card"] for part in reply["parts"] if part["kind"] == "approval")
    assert (card["kind"], card["status"], card["problem"]) == (
        "app.launch",
        "unknown",
        "Atlas can't tell whether it started sending: check the campaign or sequence in the app"
        " before asking again.",
    )
    assert len(started(hunter)) == 1


def test_a_disconnected_hunter_sends_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    _, events = propose(fake_openai, rpc, START)
    [connection] = rpc.call("connection.list")["connections"]
    rpc.call("connection.remove", {"connection_id": connection["id"]})

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert (updates[-1]["status"], updates[-1]["problem"]) == (
        "failed",
        "Hunter was disconnected, so nothing was sent.",
    )
    assert started(hunter) == []


def test_a_chat_task_leaves_the_card_waiting_and_runs_it_only_on_approve(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    """The rep's request carries out most actions at once, but never a launch
    (docs/adr/2026-10-11-spending-credits-and-launching-a-campaign-still-wait-for-the-rep.md)."""
    session_id, events = propose(fake_openai, rpc, START)

    with closing(connect()) as database:
        [(tasks,)] = database.execute(
            "SELECT count(*) FROM tasks WHERE session_id = ?", (session_id,)
        ).fetchall()
        [(requested,)] = database.execute("SELECT count(*) FROM requested_actions").fetchall()
    card = card_of(events)
    assert (tasks, requested) == (1, 0)
    assert [waiting["id"] for waiting in rpc.call("approval.list")["cards"]] == [card["id"]]
    assert "action_id" not in tool_output(fake_openai)
    assert started(hunter) == []

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(started(hunter)) == 1


def run_until_completed(rpc: Rpc, task_id: str) -> None:
    """Wait until the task of a routine's run completes."""
    deadline = time.monotonic() + HANG_GUARD
    while rpc.call("execution.get", {"task_id": task_id})["card"]["task"]["status"] != "waiting":
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_a_routine_leaves_the_card_waiting_on_the_approvals_page(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Monday sequence",
            "instruction": "Start my Hunter sequence 42",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    fake_openai.reply(ToolCall("RunAppAction", START))
    fake_openai.reply("It's waiting for your approval.")

    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    run_until_completed(rpc, task_id)

    from tests.waits import until

    [card] = until(lambda: rpc.call("approval.list")["cards"])
    assert (card["kind"], card["status"]) == ("app.launch", "pending")
    assert card["app_launch"]["action"] == "Start-Sequence"
    assert started(hunter) == []


def test_what_came_back_reaches_the_session_with_its_next_message(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    _, events = propose(fake_openai, rpc, START)

    # A chat's held action: its Allow wakes Atlas with what the launch did (`api/chat_wakes.py`),
    # naming the key the card showed (a launch has no Always allow, so Allow).
    assert card_of(events)["yes_word"] == "Allow"
    fake_openai.reply("It's sending.")
    commit(fake_openai, rpc, events)

    told = woken_told(fake_openai.requests)
    assert "The user pressed Allow on your approval card" in told
    assert "started" in told


def test_search_says_a_launch_runs_on_a_launch_card(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    result, _ = run_tool(fake_openai, rpc, "SearchAppActions", {"query": "start my sequence"})

    found = next(a for a in result["actions"] if a["action"] == "Start-Sequence")
    assert found["runs"] == ("sending or launching waits for the user's exact review-card click")


def press(fake_openai: FakeOpenAI, rpc: Rpc, tool: str, arguments: Json) -> Json:
    """A Compose press in which the model calls `tool` once: what it gave back to the model."""
    fake_openai.reply(ToolCall(tool, arguments, call_id="press-1"))
    fake_openai.reply("Done.")
    rpc.call("compose.submit", {"instruction": "Start my sequence", "screen": {}})
    rpc.events_until_complete()
    # A press soon after another continues its session, whose earlier calls come first.
    *_, output = (
        item
        for item in conversation(fake_openai.requests[-1])
        if item.get("call_id") == "press-1" and item["type"] == "function_call_output"
    )
    return json.loads(output["output"])


def test_compose_neither_offers_nor_runs_a_launch(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    searched = press(fake_openai, rpc, "SearchAppActions", {"query": "start my sequence"})
    refused = press(fake_openai, rpc, "RunAppAction", START)

    assert "Start-Sequence" not in [a["action"] for a in searched["actions"]]
    # Refused as not run, naming what it would do, with chat as the way to it.
    assert refused["error"].startswith("Not run: Start-Sequence would email people")
    assert "Atlas's chat" in refused["error"]
    assert rpc.call("approval.list")["cards"] == []
    assert hunter.tool_calls == []
