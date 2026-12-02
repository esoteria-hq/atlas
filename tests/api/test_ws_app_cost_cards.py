"""An app action that spends the rep's credits waits on a cost card: `RunAppAction` on one of
Hunter's finders proposes a `credits.spend` card whose work is the app action (the app, the action,
what it runs on, the estimate and the rep's balance) and returns at once, spending nothing; Approve
runs that exact call once, without the model, and records what came back, the credits spent and
the balance after; Dismiss spends nothing; it can't be edited; a restart never runs it twice. An
exact cost over the balance proposes no card; an "up to" one proposes it with a warning."""

import json
import time
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store.db import connect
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
from tests.waits import HANG_GUARD

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


type Json = dict[str, Any]

VIVEK = VendorUser("vivek@esoteria.ai", name="Vivek K", team="1001")
FIND_PRIYA = {
    "app": "hunter",
    "action": "Email-Finder",
    "arguments": {"domain": "acme.com", "full_name": "Priya Shah"},
}


@pytest.fixture
def hunter(rpc: Rpc, browser: TestClient, fake_hunter: FakeMcpVendor) -> FakeMcpVendor:
    """Vivek's Hunter, connected, its server listing some of Hunter's tools, a found email costing
    a credit; its requests start empty after."""
    serve_hunter_tools(fake_hunter)
    fake_hunter.charge("Email-Finder", 1)
    connect_app(rpc, browser, fake_hunter, VIVEK)
    fake_hunter.requests.clear()
    return fake_hunter


def propose(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> tuple[str, list[Json]]:
    """A chat run in which the model calls RunAppAction once; the session and its events."""
    fake_openai.reply(ToolCall("RunAppAction", arguments, call_id="call-1"))
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, "Find Priya Shah's email at acme.com with Hunter")


def output_of(fake_openai: FakeOpenAI, call_id: str) -> str:
    """What the tool call `call_id` gave back to the model."""
    return str(result_item(fake_openai, call_id)["output"])


def tool_output(fake_openai: FakeOpenAI) -> Json:
    return tools_own(result_item(fake_openai, "call-1"))


def run_until_completed(rpc: Rpc, task_id: str) -> None:
    """Wait until the task of a routine's run completes."""
    deadline = time.monotonic() + HANG_GUARD
    while rpc.call("execution.get", {"task_id": task_id})["card"]["task"]["status"] != "waiting":
        assert time.monotonic() < deadline
        time.sleep(0.02)


def called(hunter: FakeMcpVendor, tool: str) -> list[Json]:
    """The arguments of each call of `tool` Hunter was sent."""
    return [arguments for name, arguments in hunter.tool_calls if name == tool]


def test_finding_an_email_proposes_a_cost_card_and_spends_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    session_id, events = propose(fake_openai, rpc, FIND_PRIYA)

    card = card_of(events)
    assert card["kind"] == "credits.spend"
    assert card["session_id"] == session_id
    assert card["account"] == "vivek@esoteria.ai"
    assert card["summary"] == "Run Email-Finder in Hunter"
    assert card["status"] == "pending"
    assert card["spend"] is None
    assert card["app_action"] == {
        "app": "Hunter",
        "action": "Email-Finder",
        "runs_on": [
            {"name": "Domain", "value": "acme.com"},
            {"name": "Full name", "value": "Priya Shah"},
        ],
        "estimated_credits": 1.0,
        "up_to": True,
        "balance": 2380.0,
        "warnings": [],
        "outcome": None,
    }
    assert tool_output(fake_openai) == {
        "card": f"“{card['summary']}” is now a card in the chat (id: {card['id']}).",
        "approval_id": card["id"],
        "message": "Proposed: running Email-Finder in Hunter (up to 1 credit, only when Hunter"
        " finds something; the user has 2,380) is waiting for the user's approval in Atlas. No"
        " credits have been spent. What Hunter answers reaches you with the user's next message"
        " once they approve.",
    }
    assert called(hunter, "Email-Finder") == []
    assert hunter.credits == 2380


def test_approve_runs_the_exact_call_once_and_records_what_came_back_and_the_credits_spent(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    _, events = propose(fake_openai, rpc, FIND_PRIYA)
    requests_before = len(fake_openai.requests)

    answered = decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert answered["status"] == "sending"
    assert [update["status"] for update in updates] == ["sending", "sent"]
    assert called(hunter, "Email-Finder") == [{"domain": "acme.com", "full_name": "Priya Shah"}]
    assert updates[-1]["app_action"]["outcome"] == {
        "said": "Ran Email-Finder in Hunter: about 1 credit spent.",
        "answer": '{"data": {"email": "priya@acme.com", "score": 97}}',
        "credits_spent": 1.0,
        "balance": 2379.0,
    }
    assert updates[-1]["problem"] is None
    assert fake_openai.asked_nothing_new_since(requests_before)


def test_dismiss_spends_nothing_and_asks_hunter_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    _, events = propose(fake_openai, rpc, FIND_PRIYA)
    calls_before = len(hunter.tool_calls)

    dismissed = decide(rpc, card_of(events), "dismiss")
    updates = updates_until_settled(rpc)

    assert dismissed["status"] == "dismissed"
    assert [update["status"] for update in updates] == ["dismissed"]
    assert len(hunter.tool_calls) == calls_before
    assert hunter.credits == 2380


def test_the_card_cant_be_edited(fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor) -> None:
    _, events = propose(fake_openai, rpc, FIND_PRIYA)

    with pytest.raises(RpcError) as refused:
        decide(rpc, card_of(events), "approve", {"count": 2})

    assert refused.value.code == -32602
    assert refused.value.message == "Nothing on this card can be changed: ask Atlas again instead."
    assert rpc.call("approval.list")["cards"][0]["status"] == "pending"
    assert called(hunter, "Email-Finder") == []


@pytest.mark.parametrize(
    ("action", "arguments", "estimate", "up_to", "costs"),
    [
        ("Domain-Search", {"domain": "acme.com", "limit": 25}, 3.0, True, "up to 3 credits"),
        ("Domain-Search", {"domain": "acme.com"}, 1.0, True, "up to 1 credit"),
        ("Email-Verifier", {"email": "priya@acme.com"}, 0.5, False, "0.5 credits;"),
        ("Find-People", {"domain": "acme.com"}, None, False, "its cost unknown"),
    ],
)
def test_the_estimate_follows_hunters_sheet_and_is_unknown_without_a_figure(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    hunter: FakeMcpVendor,
    action: str,
    arguments: Json,
    estimate: float | None,
    up_to: bool,
    costs: str,
) -> None:
    hunter.add_tool("Email-Verifier", {"data": {"status": "valid"}})
    hunter.add_tool("Find-People", {"data": {"people": []}})

    _, events = propose(
        fake_openai, rpc, {"app": "hunter", "action": action, "arguments": arguments}
    )

    shown = card_of(events)["app_action"]
    assert (shown["estimated_credits"], shown["up_to"]) == (estimate, up_to)
    assert costs in tool_output(fake_openai)["message"]
    if estimate is None:
        assert shown["warnings"] == [
            "Atlas doesn't know what Hunter's Find-People costs, so it can't estimate it."
        ]
    assert called(hunter, action) == []


def test_a_balance_hunter_wont_say_is_unknown_and_so_are_the_credits_spent(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.fail("Get-Account-Details", "You can't see this team's account.")

    _, events = propose(fake_openai, rpc, FIND_PRIYA)
    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    shown = card_of(events)["app_action"]
    assert shown["balance"] is None
    assert shown["warnings"] == ["Hunter didn't say how many credits you have left."]
    assert "Hunter didn't say how many the user has" in tool_output(fake_openai)["message"]
    assert updates[-1]["status"] == "sent"
    assert updates[-1]["app_action"]["outcome"]["said"] == (
        "Ran Email-Finder in Hunter: Hunter didn't say how many credits were spent."
    )
    assert updates[-1]["app_action"]["outcome"]["credits_spent"] is None
    assert updates[-1]["app_action"]["outcome"]["balance"] is None


def test_an_exact_cost_over_the_credits_left_is_answered_in_words_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.add_tool("Email-Verifier", {"data": {"status": "valid"}})
    hunter.credits = 0

    result, step = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "hunter", "action": "Email-Verifier", "arguments": {"email": "priya@acme.com"}},
    )

    assert result == {
        "balance": 0.0,
        "message": "Hunter says the user has 0 credits left, and Email-Verifier costs 0.5"
        " credits, so no card was proposed: the user can get more in Hunter or wait until those"
        " credits renew.",
    }
    assert step["summary"] == (
        "Hunter says you have 0 credits left, and Email-Verifier costs 0.5 credits, so no card was"
        " proposed: you can get more in Hunter or wait until those credits renew."
    )
    assert step["ok"] is True
    assert rpc.call("approval.list")["cards"] == []
    assert called(hunter, "Email-Verifier") == []


def test_an_up_to_cost_over_the_credits_left_proposes_the_card_with_a_warning(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.credits = 0.5

    _, events = propose(fake_openai, rpc, FIND_PRIYA)

    shown = card_of(events)["app_action"]
    warning = (
        "That's up to 1 credit, more than the 0.5 credits you have left: Hunter charges only"
        " when it finds something, so it may cost less."
    )
    assert (shown["estimated_credits"], shown["up_to"], shown["balance"]) == (1.0, True, 0.5)
    assert shown["warnings"] == [warning]
    assert tool_output(fake_openai)["warnings"] == [warning]
    assert called(hunter, "Email-Finder") == []


def test_hunter_refusing_fails_the_card_in_its_words_with_nothing_spent(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    hunter.fail("Email-Finder", "You don't have enough credits for this request.")
    _, events = propose(fake_openai, rpc, FIND_PRIYA)

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "failed"
    assert updates[-1]["problem"] == (
        "Hunter said: You don't have enough credits for this request. No credits were spent."
    )
    assert updates[-1]["app_action"]["outcome"]["answer"] is None
    assert updates[-1]["app_action"]["outcome"]["balance"] == 2380.0


@pytest.mark.parametrize("breaks", ["cut_off", "fail_on_its_side"])
def test_a_call_cut_off_or_failing_on_hunters_side_ends_unknown_and_is_never_tried_again(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor, breaks: str
) -> None:
    getattr(hunter, breaks)("Email-Finder")
    _, events = propose(fake_openai, rpc, FIND_PRIYA)

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "unknown"
    assert updates[-1]["problem"] == (
        "Atlas can't tell whether Hunter ran Email-Finder: check your credit usage in Hunter"
        " before asking again."
    )
    assert updates[-1]["app_action"]["outcome"]["credits_spent"] == 1.0
    assert len(called(hunter, "Email-Finder")) == 1


def test_a_call_cut_off_by_a_restart_is_unknown_and_never_run_again(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor, clock: MovableClock
) -> None:
    session_id, events = propose(fake_openai, rpc, FIND_PRIYA)
    hold = hunter.hold("Email-Finder")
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
        "credits.spend",
        "unknown",
        "Atlas can't tell how many credits were spent: check your credit usage in the app"
        " before asking again.",
    )
    assert len(called(hunter, "Email-Finder")) == 1


def test_a_chat_task_leaves_the_card_waiting_and_runs_it_only_on_approve(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    """The rep's request carries out most actions at once, but never a spend of their credits
    (docs/adr/2026-10-11-spending-credits-and-launching-a-campaign-still-wait-for-the-rep.md)."""
    session_id, events = propose(fake_openai, rpc, FIND_PRIYA)

    with closing(connect()) as database:
        [(tasks,)] = database.execute(
            "SELECT count(*) FROM tasks WHERE session_id = ?", (session_id,)
        ).fetchall()
        [(requested,)] = database.execute("SELECT count(*) FROM requested_actions").fetchall()
    card = card_of(events)
    assert (tasks, requested) == (1, 0)
    assert [waiting["id"] for waiting in rpc.call("approval.list")["cards"]] == [card["id"]]
    assert "action_id" not in tool_output(fake_openai)
    assert called(hunter, "Email-Finder") == []

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(called(hunter, "Email-Finder")) == 1


def test_a_routine_leaves_the_card_waiting_on_the_approvals_page(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Monday emails",
            "instruction": "Find Priya Shah's email at acme.com with Hunter",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    fake_openai.reply(ToolCall("RunAppAction", FIND_PRIYA))
    fake_openai.reply("It's waiting for your approval.")

    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    run_until_completed(rpc, task_id)

    from tests.waits import until

    [card] = until(lambda: rpc.call("approval.list")["cards"])
    assert (card["kind"], card["status"]) == ("credits.spend", "pending")
    assert card["app_action"]["action"] == "Email-Finder"
    assert called(hunter, "Email-Finder") == []


def test_what_came_back_reaches_the_session_with_its_next_message(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    session_id, events = propose(fake_openai, rpc, FIND_PRIYA)
    from tests.api.action_decisions import commit, woken_told

    commit(fake_openai, rpc, events)
    fake_openai.reply("Her email is priya@acme.com.")

    rpc.submit(session_id, "What did Hunter find?")

    # A chat card that spends: its outcome wakes Atlas (`api/chat_wakes.py`).
    told = woken_told(fake_openai.requests)
    assert "The user pressed Approve on your card to spend" in told
    assert "priya@acme.com" in told


def test_a_long_answer_is_kept_as_its_start_and_saved_whole_for_atlas_to_read(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    emails = [{"value": f"person{n}@acme.com", "type": "personal"} for n in range(300)]
    hunter.add_tool("Domain-Search", {"data": {"emails": emails}})
    session_id, events = propose(
        fake_openai,
        rpc,
        {"app": "hunter", "action": "Domain-Search", "arguments": {"domain": "acme.com"}},
    )

    from tests.api.action_decisions import commit

    outcome = commit(fake_openai, rpc, events)["app_action"]["outcome"]
    saved = outcome["said"].split("saved as ")[1].split(" ")[0]
    fake_openai.reply(ToolCall("Read", {"path": saved, "offset": 1190}, call_id="call-2"))
    fake_openai.reply("They're all there.")
    rpc.submit(session_id, "Show me the rest")

    assert outcome["answer"].startswith('{\n "data": {\n  "emails": [\n')
    assert len(outcome["answer"]) <= 4_000
    assert outcome["said"].startswith("Ran Domain-Search in Hunter: no credits spent. Its whole")
    assert saved.startswith("saved/hunter-domain-search-")
    assert "person299@acme.com" in output_of(fake_openai, "call-2")


def press(fake_openai: FakeOpenAI, rpc: Rpc, tool: str, arguments: Json) -> Json:
    """A Compose press in which the model calls `tool` once: what it gave back to the model."""
    fake_openai.reply(ToolCall(tool, arguments, call_id="press-1"))
    fake_openai.reply("Done.")
    rpc.call("compose.submit", {"instruction": "Add Priya's email", "screen": {}})
    rpc.events_until_complete()
    # A press soon after another continues its session, whose earlier calls come first.
    *_, output = (
        item
        for item in conversation(fake_openai.requests[-1])
        if item.get("call_id") == "press-1" and item["type"] == "function_call_output"
    )
    return json.loads(output["output"])


def test_compose_neither_offers_nor_runs_what_spends_credits(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    searched = press(fake_openai, rpc, "SearchAppActions", {"query": "find an email"})
    refused = press(fake_openai, rpc, "RunAppAction", FIND_PRIYA)

    assert "Email-Finder" not in [a["action"] for a in searched["actions"]]
    # Refused as not run, naming what it would do, with chat as the way to it.
    assert refused["error"].startswith("Not run: Email-Finder would spend the user's credits")
    assert "Atlas's chat" in refused["error"]
    assert rpc.call("approval.list")["cards"] == []
    assert called(hunter, "Email-Finder") == []


def test_in_a_chat_a_cost_card_holds_the_turn_and_its_outcome_wakes_atlas(
    fake_openai: FakeOpenAI, rpc: Rpc, hunter: FakeMcpVendor
) -> None:
    """Grok Bot's payment card (`.scratch/chat-cards/issues/09-money-cards-end-the-turn.md`):
    nothing else with an effect starts while it waits; the user's approval, with what it spent,
    wakes Atlas to reply."""
    fake_openai.reply(ToolCall("RunAppAction", FIND_PRIYA, call_id="call-1"))
    fake_openai.reply(ToolCall("RunAppAction", FIND_PRIYA, call_id="call-2"))
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session_id, "Find Priya Shah's email at acme.com with Hunter"))
    assert "nothing new may start yet" in json.loads(output_of(fake_openai, "call-2"))["error"]
    asked = len(fake_openai.requests)
    fake_openai.reply("Found it: priya@acme.com, for 1 credit.")

    decide(rpc, card, "approve")
    updates_until_settled(rpc)
    deadline = time.monotonic() + HANG_GUARD
    while not any(
        "pressed Approve" in json.dumps(r["input"]) for r in fake_openai.requests[asked:]
    ):
        assert time.monotonic() < deadline, "Atlas was never woken"
        time.sleep(0.05)

    [woken] = [
        r for r in fake_openai.requests[asked:] if "pressed Approve" in json.dumps(r["input"])
    ]
    assert "1 credit spent" in json.dumps(woken["input"])
