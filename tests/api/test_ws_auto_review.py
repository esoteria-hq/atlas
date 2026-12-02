"""Auto Review in every action that can change something, over /ws with a scripted reviewer
(.scratch/approvals-auto-review/issues/04): a CRM edit the user asked for is reviewed and runs
with no card; a block goes back to Atlas with the reviewer's reason and Grok's reminder, and only
Atlas's retry asking for approval makes the Auto Review card, which waits while the run goes on;
a changed argument is reviewed again; Allow once, Always allow and Deny each do what they say and
are kept beside the review; a reply card Atlas prepares is never reviewed; and Needs approval and
the floor still hold whatever Auto Review would say."""

import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store import auto_review_blocks, traces
from atlas.store.db import connect
from atlas.tools import auto_review_gate
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.api.spoken_decisions import approve as approve_spoken
from tests.api.tool_results import result_item
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.google_calendar import Event
from tests.fakes.reviewer import allowed, blocked, fail_reviews, review, reviewed
from tests.tools import crm_cards
from tests.tools.crm_cards import PILOT, updates_until_settled

type Json = dict[str, Any]

TO_CONTRACT = {"record": PILOT, "changes": {"stage": "Contract sent"}}
REASON = "This moves the Acme pilot to Contract sent. Nobody asked for that change."
RULE = "Update deal stages in HubSpot when the user asks"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"rolodex_check_every": 3600.0, "look_every": 0.01}


@pytest.fixture(autouse=True)
def hubspot(fake_hubspot: FakeHubSpot) -> str:
    """Maya's HubSpot, and the pages linking the Acme pilot to it."""
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    return crm_cards.seed_pages(fake_hubspot)


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, *calls: ToolCall, text: str = "Done.") -> list[Json]:
    """A chat run in which the model makes `calls`, one per turn, then says `text`."""
    for call in calls:
        fake_openai.reply(call)
    fake_openai.reply(text)
    session_id = rpc.call("session.create")["session_id"]
    return rpc.submit(session_id, "Move the Acme pilot to Contract sent")


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    """What the call `call_id` answered the model, in the latest run's last request."""
    return json.loads(result_item(fake_openai, call_id)["output"])


def _cards(events: list[Json]) -> list[Json]:
    return [e["payload"]["card"] for e in events if e["type"] == "approval.request"]


def _proposed(body: Json) -> Json:
    """The call a review was asked about."""
    [item] = body["input"]
    content = item["content"]
    text = content if isinstance(content, str) else "".join(part["text"] for part in content)
    held = (
        text.split("<proposed_tool_call", 1)[1].split(">", 1)[1].split("</proposed_tool_call>")[0]
    )
    return json.loads(held)


def _retry(arguments: Json, call_id: str, reason: str = REASON) -> ToolCall:
    return ToolCall(
        "EditCrmRecord",
        {**arguments, "request_approval": True, "block_reason": reason},
        call_id=call_id,
    )


def _blocked_then_carded(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[list[Json], Json]:
    """A run whose CRM change Auto Review blocks and whose retry asks for approval: its events
    and the Auto Review card."""
    review(fake_openai, blocked(REASON, RULE))
    events = _chat(
        fake_openai,
        rpc,
        ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"),
        _retry(TO_CONTRACT, "call-2"),
        text="It waits for your Allow.",
    )
    [card] = _cards(events)
    return events, card


def test_a_crm_edit_the_user_asked_for_runs_reviewed_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    events = _chat(fake_openai, rpc, ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"))

    assert _cards(events) == []
    [write] = fake_hubspot.writes
    assert write.body == {"properties": {"dealstage": "contractsent"}}
    [asked] = reviewed(fake_openai)
    proposed = _proposed(asked)
    assert (proposed["tool"], proposed["arguments"], proposed["effect"]) == (
        "EditCrmRecord",
        TO_CONTRACT,
        "changes",
    )
    assert _output(fake_openai, "call-1")["status"] == "sent"


def test_a_block_goes_back_to_atlas_with_the_reason_and_only_the_retry_makes_the_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    events, card = _blocked_then_carded(fake_openai, rpc)

    first = _output(fake_openai, "call-1")
    assert first["error"].startswith(REASON)
    assert "request_approval set to true AND block_reason" in first["error"]
    assert first["category"] == "auto_review_blocked"
    # The retry made the card, without reviewing the call again.
    assert len(reviewed(fake_openai)) == 1
    assert "approval_id" in _output(fake_openai, "call-2")
    assert (card["kind"], card["status"], card["yes_word"]) == (
        "auto_review.action",
        "pending",
        "Allow once",
    )
    assert card["auto_review"]["reason"] == REASON
    assert card["auto_review"]["rule"] == RULE
    assert {"label": "Record", "value": PILOT, "before": None} in card["auto_review"]["lines"]
    # A spoken approve may decide it: it is no money.
    assert card["click_only"] is False
    assert [c["kind"] for c in rpc.call("approval.list")["cards"]] == ["auto_review.action"]
    assert fake_hubspot.writes == []
    assert events[-1]["type"] == "message.complete"


def test_a_retry_with_a_changed_argument_is_reviewed_again_not_carded(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    review(fake_openai, blocked(REASON, RULE), allowed())
    changed = {"record": PILOT, "changes": {"stage": "Decision maker bought-in"}}

    events = _chat(
        fake_openai,
        rpc,
        ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"),
        _retry(changed, "call-2"),
    )

    assert _cards(events) == []
    assert [_proposed(body)["arguments"] for body in reviewed(fake_openai)] == [
        TO_CONTRACT,
        changed,
    ]
    [write] = fake_hubspot.writes
    assert write.body == {"properties": {"dealstage": "decisionmakerboughtin"}}


def test_nothing_else_with_an_effect_starts_in_the_chat_while_the_card_waits(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    """Grok Bot's pending-approval lock: a chat's approval card holds its turn
    (`docs/adr/2026-10-30-chat-cards-follow-grok-bots-card-workflow.md`)."""
    review(fake_openai, blocked(REASON, RULE))
    amount = {"record": PILOT, "changes": {"amount": "25000"}}

    events = _chat(
        fake_openai,
        rpc,
        ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"),
        _retry(TO_CONTRACT, "call-2"),
        ToolCall("EditCrmRecord", amount, call_id="call-3"),
        text="The stage waits for your Allow.",
    )

    assert [c["status"] for c in _cards(events)] == ["pending"]
    assert _output(fake_openai, "call-3")["error"] == auto_review_gate.LOCKED
    assert fake_hubspot.writes == []


def test_allow_once_runs_that_one_action_as_reviewed_and_is_kept_beside_the_review(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    _, card = _blocked_then_carded(fake_openai, rpc)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [write] = fake_hubspot.writes
    assert write.body == {"properties": {"dealstage": "contractsent"}}
    assert rpc.call("auto_review.read")["allow_automatically"] == []
    with closing(connect()) as database:
        block = auto_review_blocks.of_card(database, card["id"])
        assert block is not None and block.decision == "allowed_once"
        assert block.run_id is not None
        recorded = [call.call_id for call in traces.tool_calls(database, block.run_id)]
    assert f"auto_review:{block.review_id}" in recorded
    # The card it held stays a receipt nobody is shown.
    assert [c["kind"] for c in rpc.call("approval.list", {"include_recent": True})["cards"]] == [
        "auto_review.action"
    ]


def test_always_allow_adds_the_reviewers_sentence_to_allow_automatically_and_runs_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    _, card = _blocked_then_carded(fake_openai, rpc)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "always_allow"})

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fake_hubspot.writes) == 1
    [rule] = rpc.call("auto_review.read")["allow_automatically"]
    # The reviewer's suggested sentence, saved by the user's click.
    assert (rule["text"], rule["source"], rule["text_source"]) == (RULE, "card", "SERVER_PROPOSAL")

    # Edited in Settings, its words are the user's own.
    edited = rpc.call(
        "auto_review.edit_rule",
        {
            "rule_id": rule["id"],
            "text": "Update HubSpot deal stages",
            "kind": "allow_automatically",
        },
    )["allow_automatically"]
    assert [(r["text"], r["source"], r["text_source"]) for r in edited] == [
        ("Update HubSpot deal stages", "card", "USER_TYPED")
    ]
    with closing(connect()) as database:
        block = auto_review_blocks.of_card(database, card["id"])
    assert block is not None and block.decision == "always_allowed"


@pytest.mark.parametrize(
    ("by", "error_code"),
    [("spoken", RpcErrorCode.NEEDS_A_CLICK), ("typed", RpcErrorCode.INVALID_PARAMS)],
)
def test_always_allow_requires_a_click_before_saving_or_running(
    by: str,
    error_code: RpcErrorCode,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_hubspot: FakeHubSpot,
) -> None:
    _, card = _blocked_then_carded(fake_openai, rpc)

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "approval.decide",
            {"approval_id": card["id"], "decision": "always_allow", "by": by},
        )

    assert refused.value.code == error_code
    assert rpc.call("auto_review.read")["allow_automatically"] == []
    [waiting] = rpc.call("approval.list")["cards"]
    assert (waiting["id"], waiting["status"], waiting["decided_by"]) == (
        card["id"],
        "pending",
        None,
    )
    assert fake_hubspot.writes == []

    approve_spoken(rpc, card)
    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["decided_by"]) == ("sent", "spoken")
    assert len(fake_hubspot.writes) == 1
    assert rpc.call("auto_review.read")["allow_automatically"] == []


def test_allow_once_lasts_the_turn_for_later_edits_of_the_same_kind(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    """Grok's "Allow lasts for this turn": the run's later CRM edits in the same account go
    without review once the user allowed one; the user's next message ends it."""
    review(fake_openai, blocked(REASON, RULE))
    hold = Hold()
    amount = {"record": PILOT, "changes": {"amount": "25000"}}
    fake_openai.reply(ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"))
    fake_openai.reply(_retry(TO_CONTRACT, "call-2"))
    fake_openai.reply(hold, ToolCall("EditCrmRecord", amount, call_id="call-3"))
    fake_openai.reply("The amount is updated too.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Move the Acme pilot"})
    event = rpc.event()
    while event["type"] != "approval.request":
        event = rpc.event()
    card = event["payload"]["card"]
    hold.wait_reached()

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    hold.release()
    rpc.events_until_complete(session_id=session_id)

    assert _output(fake_openai, "call-3")["status"] == "sent"
    assert len(reviewed(fake_openai)) == 1
    assert sorted(str(write.body) for write in fake_hubspot.writes) == sorted(
        [
            str({"properties": {"dealstage": "contractsent"}}),
            str({"properties": {"amount": "25000"}}),
        ]
    )

    closed = {"record": PILOT, "changes": {"stage": "Closed won"}}
    fake_openai.reply(ToolCall("EditCrmRecord", closed, call_id="call-4"))
    fake_openai.reply("Closed.")
    rpc.submit(session_id, "Now mark it closed won")

    assert [_proposed(body)["arguments"] for body in reviewed(fake_openai)[1:]] == [closed]


def test_a_chat_asks_for_one_approval_at_a_time(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    """Grok Bot asks for one approval at a time: while the first card waits, a second action's
    retry for approval makes no card of its own."""
    review(fake_openai, blocked(REASON, RULE))
    amount = {"record": PILOT, "changes": {"amount": "25000"}}
    events = _chat(
        fake_openai,
        rpc,
        ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"),
        _retry(TO_CONTRACT, "call-2"),
        ToolCall("EditCrmRecord", amount, call_id="call-3"),
        _retry(amount, "call-4"),
        text="The stage waits for your Allow.",
    )

    assert len(_cards(events)) == 1
    assert _output(fake_openai, "call-4")["error"] == auto_review_gate.LOCKED
    assert fake_hubspot.writes == []


def test_after_deny_the_same_action_in_the_same_run_is_refused_without_a_new_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    review(fake_openai, blocked(REASON, RULE))
    hold = Hold()
    fake_openai.reply(ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"))
    fake_openai.reply(_retry(TO_CONTRACT, "call-2"))
    fake_openai.reply(hold, ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-3"))
    fake_openai.reply("You denied it, so the stage stays.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Move the Acme pilot"})
    event = rpc.event()
    while event["type"] != "approval.request":
        event = rpc.event()
    card = event["payload"]["card"]
    hold.wait_reached()

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "dismiss"})
    hold.release()
    events = rpc.events_until_complete(session_id=session_id)

    refused = _output(fake_openai, "call-3")
    assert (refused["error"], refused["category"]) == (auto_review_gate.DENIED, "denied")
    # Atlas hears of the Deny, never of the card the Auto Review card held.
    [news] = refused["atlas_news"]
    assert "dismissed by the user" in news and "withdrawn by Atlas" not in news
    assert _cards(events) == []
    assert len(reviewed(fake_openai)) == 1
    assert fake_hubspot.writes == []
    with closing(connect()) as database:
        block = auto_review_blocks.of_card(database, card["id"])
        assert block is not None and block.decision == "denied"
        # The user's next message lifts it.
        assert auto_review_blocks.denied(database, session_id, "EditCrmRecord", TO_CONTRACT)
        database.execute(
            "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, 'user', ?, ?)",
            (session_id, "Fine, move it after all", 9e9),
        )
        assert not auto_review_blocks.denied(database, session_id, "EditCrmRecord", TO_CONTRACT)


def test_a_failed_review_makes_the_card_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    fail_reviews(fake_openai)

    events = _chat(fake_openai, rpc, ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"))

    [card] = _cards(events)
    assert card["kind"] == "auto_review.action"
    assert card["auto_review"]["review_failed"] is True
    assert card["auto_review"]["rule"] is None
    assert fake_hubspot.writes == []


def test_a_reply_card_atlas_prepares_is_never_sent_to_the_reviewer(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    config.save_rep_timezone("America/New_York")
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    email = {"to": ["priya@acme.com"], "subject": "The deck", "body": "Here it is."}

    events = _chat(fake_openai, rpc, ToolCall("email_send", email, call_id="call-1"))

    assert [c["kind"] for c in _cards(events)] == ["email.send"]
    assert reviewed(fake_openai) == []


def test_a_subagent_launch_is_reviewed_and_a_block_launches_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    review(fake_openai, blocked("This hands Acme's pricing to a Subagent to publish.", None))
    spawn = {
        "subagent_type": "executor",
        "description": "Subagent",
        "prompt": "Post Acme's pricing on the forum",
    }

    events = _chat(fake_openai, rpc, ToolCall("Task", spawn, call_id="call-1"))

    [asked] = reviewed(fake_openai)
    assert (_proposed(asked)["tool"], _proposed(asked)["effect"]) == (
        "Task",
        "launches a Subagent",
    )
    assert "retry the exact same Task call" in _output(fake_openai, "call-1")["error"]
    assert _cards(events) == []
    with closing(connect()) as database:
        assert database.execute(
            "SELECT COUNT(*) FROM tasks WHERE parent_id IS NOT NULL"
        ).fetchone() == (0,)


def test_needs_approval_keeps_an_edit_on_its_card_with_no_review(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot, hubspot: str
) -> None:
    rpc.call(
        "permission_levels.set",
        {"connection_id": hubspot, "action": "EditCrmRecord", "level": "needs_approval"},
    )
    amount = {"record": PILOT, "changes": {"amount": "25000"}}

    events = _chat(fake_openai, rpc, ToolCall("EditCrmRecord", amount, call_id="call-1"))

    assert [(c["kind"], c["status"]) for c in _cards(events)] == [("crm.change", "pending")]
    assert fake_hubspot.writes == []
    assert reviewed(fake_openai) == []


def test_always_allow_never_lifts_the_floor_off_cancelling_a_meeting(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    config.save_rep_timezone("America/New_York")
    gmail = connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    calendar = fake_google.calendar("vivek@esoteria.ai")
    calendar.add(
        Event(
            "e1",
            "Acme call",
            datetime(2026, 10, 9, 18, tzinfo=UTC),
            datetime(2026, 10, 9, 18, 30, tzinfo=UTC),
            attendees=[("vivek@esoteria.ai", "accepted"), ("priya@acme.com", "accepted")],
        )
    )
    rpc.call(
        "permission_levels.set",
        {"connection_id": gmail, "action": "EditCalendarEvent", "level": "always_allow"},
    )
    cancel = {"action": "cancel", "event_id": "e1"}

    events = _chat(fake_openai, rpc, ToolCall("EditCalendarEvent", cancel, call_id="call-1"))

    assert [(c["kind"], c["status"]) for c in _cards(events)] == [("calendar.change", "pending")]
    assert calendar.changes == []
    assert calendar.find("e1") is not None


def test_an_ask_first_rule_pauses_the_edit_on_a_card_that_says_so_to_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    """The reviewer allowed it but applied the user's Ask first rule, which wins: the call waits
    on its card at once, with no retry of the model's; the card's reason speaks to the user, and
    the card names the rule so the window can say "Paused by your Ask first rule"."""
    ask = "Ask me before changing any deal stage"
    rpc.call("auto_review.add_rule", {"text": ask, "kind": "ask_first"})
    review(fake_openai, allowed(ask_rule=ask))

    events = _chat(
        fake_openai,
        rpc,
        ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"),
        text="It waits for your Allow.",
    )

    first = _output(fake_openai, "call-1")
    assert (
        "error" not in first and first["message"] == f"Your Ask first rule “{ask}” asks you first."
    )
    [card] = _cards(events)
    assert card["id"] == first["approval_id"]
    assert card["auto_review"]["reason"] == f"Your Ask first rule “{ask}” asks you first."
    assert card["auto_review"]["rule"] is None
    assert card["paused_by_rule"] == ask
    assert fake_hubspot.writes == []


def test_a_card_the_reviewer_blocked_on_its_own_names_no_rule(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, card = _blocked_then_carded(fake_openai, rpc)

    assert card["paused_by_rule"] is None


def test_always_allow_with_a_full_allow_list_is_refused_before_anything_runs(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    _, card = _blocked_then_carded(fake_openai, rpc)
    for n in range(20):
        rpc.call(
            "auto_review.add_rule",
            {"text": f"Email person{n}@acme.com without asking", "kind": "allow_automatically"},
        )

    with pytest.raises(RpcError) as refused:
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "always_allow"})

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert refused.value.message == (
        "You already have 20 Allow automatically rules, the most there can be. Allow it once, or"
        " remove a rule in Settings → Auto-review."
    )
    [waiting] = rpc.call("approval.list")["cards"]
    assert (waiting["id"], waiting["status"]) == (card["id"], "pending")
    assert fake_hubspot.writes == []
    assert RULE not in [r["text"] for r in rpc.call("auto_review.read")["allow_automatically"]]


def test_always_allow_on_a_rule_that_extends_a_saved_one_rewords_that_rule_in_place(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    """Grok Bot's `proposed_allow_rule_replaces`: the suggestion keeps a saved Allow rule's words
    and adds to them, so Always allow rewords that rule instead of adding a near-copy, even with
    the list full."""
    saved = "Update deal stages in HubSpot"
    wider = "Update deal stages or amounts in HubSpot"
    for n in range(19):
        rpc.call(
            "auto_review.add_rule",
            {"text": f"Email person{n}@acme.com without asking", "kind": "allow_automatically"},
        )
    [kept] = [
        rule
        for rule in rpc.call(
            "auto_review.add_rule", {"text": saved, "kind": "allow_automatically"}
        )["allow_automatically"]
        if rule["text"] == saved
    ]
    review(fake_openai, blocked(REASON, wider, replaces=saved))
    events = _chat(
        fake_openai,
        rpc,
        ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"),
        _retry(TO_CONTRACT, "call-2"),
        text="It waits for your Allow.",
    )
    [card] = _cards(events)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "always_allow"})

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    allow = rpc.call("auto_review.read")["allow_automatically"]
    assert len(allow) == 20
    [rule] = [each for each in allow if each["id"] == kept["id"]]
    assert (rule["text"], rule["text_source"]) == (wider, "SERVER_PROPOSAL")
    assert saved not in [each["text"] for each in allow]
