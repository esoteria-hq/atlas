"""An approval card in a chat follows Grok Bot: nothing new starts while it waits, and the user's
Allow once, Always allow or Deny comes back to Atlas as that action's result, which it replies to
(`.scratch/chat-cards/issues/05-approval-cards-wait-in-place.md`)."""

import json
import time
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import action_reviews, approvals, db, sessions, tasks
from tests.api.cloud_computers import name_cloud_computer
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.reviewer import allowed, blocked, review
from tests.store.test_notifications import card_work
from tests.tools import crm_cards
from tests.tools.crm_cards import PILOT
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

TO_CONTRACT = {"record": PILOT, "changes": {"stage": "Contract sent"}}
AMOUNT = {"record": PILOT, "changes": {"amount": "25000"}}
REASON = "This moves the Acme pilot to Contract sent. Nobody asked for that change."
RULE = "Update deal stages in HubSpot when the user asks"
LOCKED = "Another action is waiting for approval; nothing new may start yet."


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"rolodex_check_every": 3600.0, "look_every": 0.01}


@pytest.fixture(autouse=True)
def hubspot(fake_hubspot: FakeHubSpot) -> str:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    return crm_cards.seed_pages(fake_hubspot)


def _carded(fake_openai: FakeOpenAI, rpc: Rpc, *more: ToolCall) -> tuple[str, Json, list[Json]]:
    """A chat turn whose CRM change Auto Review blocks and whose retry raises the card, then
    `more` calls; its session, the card and the turn's events."""
    review(fake_openai, blocked(REASON, RULE))
    fake_openai.reply(ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"))
    fake_openai.reply(
        ToolCall(
            "EditCrmRecord",
            {**TO_CONTRACT, "request_approval": True, "block_reason": REASON},
            call_id="call-2",
        )
    )
    for call in more:
        fake_openai.reply(call)
    fake_openai.reply("It waits for your Allow.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Move the Acme pilot to Contract sent")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    return session, card, events


def _reply(rpc: Rpc, session: str) -> None:
    events: list[Json] = []
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        events.extend(rpc.received())
        if any(e["type"] == "message.complete" and e.get("session_id") == session for e in events):
            return
        time.sleep(0.05)
    raise AssertionError(f"Atlas didn't reply in the chat within {HANG_GUARD:.0f}s")


def _woken(fake_openai: FakeOpenAI, asked: int) -> str:
    [told] = [
        text
        for text in (json.dumps(conversation(r)) for r in fake_openai.requests[asked:])
        if "approval card" in text and "pressed" in text
    ]
    return told


def _output(fake_openai: FakeOpenAI, call_id: str) -> str:
    return next(
        item["output"]
        for request in fake_openai.requests
        for item in conversation(request)
        if item.get("call_id") == call_id and item["type"] == "function_call_output"
    )


def _says(words: str) -> ToolCall:
    """The woken run's reply, sent as the wake tells it to: through SendToUser, ending the turn."""
    return ToolCall("SendToUser", {"content": words, "end_turn": True})


def test_nothing_new_starts_in_the_chat_while_its_approval_card_waits(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    _carded(fake_openai, rpc, ToolCall("EditCrmRecord", AMOUNT, call_id="call-3"))

    assert LOCKED in _output(fake_openai, "call-3")
    assert fake_hubspot.writes == []


def test_a_money_card_from_an_earlier_turn_never_locks_the_chats_new_work(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    fake_openai.reply("Apollo can find those emails for 25 credits.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Get work emails for the Acme team.")
    with closing(db.connect()) as database:
        earlier = tasks.current(database, session)
        assert earlier is not None
        spend = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="spend-call",
            connection_id=None,
            account="Apollo",
            kind="credits.spend",
            payload={},
            summary="Get work emails for 25 people",
            now=time.time(),
        )
        action_reviews.bind(database, spend.id, earlier)
    fake_openai.reply(ToolCall("crm_change", TO_CONTRACT, call_id="call-1"))
    fake_openai.reply("Moved the Acme pilot to Contract sent.")

    rpc.submit(session, "Skip that, move the Acme pilot to Contract sent.")

    assert LOCKED not in _output(fake_openai, "call-1")
    assert [write.body for write in fake_hubspot.writes] == [
        {"properties": {"dealstage": "contractsent"}}
    ]


def test_a_subagents_money_card_locks_the_rest_of_its_turn(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    hold = Hold()
    fake_openai.reply(hold, ToolCall("crm_change", TO_CONTRACT, call_id="call-1"))
    fake_openai.reply("The Acme pilot waits on the credits card.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Find emails, then move Acme."})
    hold.wait_reached()
    with closing(db.connect()) as database:
        turn = tasks.current(database, session)
        assert turn is not None
        subagent = card_work(database, card=False)
        database.execute("UPDATE tasks SET parent_id=? WHERE id=?", (turn.id, subagent.id))
        spend = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="spend-call",
            connection_id=None,
            account="Apollo",
            kind="credits.spend",
            payload={},
            summary="Get work emails for 25 people",
            now=time.time(),
        )
        action_reviews.bind(database, spend.id, subagent)

    hold.release()
    rpc.events_until_complete(session_id=session)

    assert LOCKED in _output(fake_openai, "call-1")
    assert fake_hubspot.writes == []


@pytest.mark.parametrize("status", ["pending", "sending"])
def test_a_chats_money_card_locks_its_delegated_subagents_changes(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, status: str
) -> None:
    name_cloud_computer()
    fake_cloud_computer.command("mkdir -p exports", exit_code=0, output="Created exports.\n")
    review(fake_openai, allowed(), allowed())
    child = Hold()
    fake_openai.reply(
        ToolCall(
            "subagent_start",
            {
                "subagent_type": "executor",
                "description": "Prepare the export folder",
                "prompt": "Make an exports folder",
            },
        )
    )
    fake_openai.reply("The subagent is working on Acme.")
    fake_openai.reply(
        child,
        ToolCall("terminal", {"command": "mkdir -p exports"}, call_id="child-change"),
        when=lambda body: "Your assignment:" in prompt_sent(body),
    )
    fake_openai.reply("The change waits for approval.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Delegate making an exports folder.")
    child.wait_reached()
    with closing(db.connect()) as database:
        turn = tasks.current(database, session)
        assert turn is not None
        [delegated] = tasks.children(database, turn.id)
        assert sessions.sources(database, [delegated.session_id])[delegated.session_id] == "job"
        spend = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="spend-call",
            connection_id=None,
            account="Apollo",
            kind="credits.spend",
            payload={},
            summary="Get work emails for 25 people",
            now=time.time(),
        )
        action_reviews.bind(database, spend.id, turn)
        database.execute("UPDATE approvals SET status=? WHERE id=?", (status, spend.id))

    child.release()
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        try:
            output = _output(fake_openai, "child-change")
            break
        except StopIteration:
            time.sleep(0.05)
    else:
        raise AssertionError("The delegated change produced no result.")

    assert LOCKED in output
    assert not any(
        request.path in {"/terminal/run", "/terminal/start"}
        for request in fake_cloud_computer.asked()
    )


def test_allow_once_comes_back_to_atlas_as_the_actions_result_and_it_replies(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    session, card, _ = _carded(fake_openai, rpc)
    asked = len(fake_openai.requests)
    fake_openai.reply(_says("Moved the Acme pilot to Contract sent."))

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    _reply(rpc, session)

    [write] = fake_hubspot.writes
    assert write.body == {"properties": {"dealstage": "contractsent"}}
    told = _woken(fake_openai, asked)
    assert "The user pressed Allow once on your approval card" in told
    assert "it needs a reply" in told


def test_allow_on_a_card_with_no_always_allow_names_the_key_the_card_showed(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    review(fake_openai, blocked(REASON, None))
    fake_openai.reply(ToolCall("crm_change", TO_CONTRACT, call_id="call-1"))
    fake_openai.reply(
        ToolCall(
            "crm_change",
            {**TO_CONTRACT, "request_approval": True, "block_reason": REASON},
            call_id="call-2",
        )
    )
    fake_openai.reply("It waits for your Allow.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Move the Acme pilot to Contract sent")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert card["yes_word"] == "Allow"
    asked = len(fake_openai.requests)
    fake_openai.reply(_says("Moved the Acme pilot to Contract sent."))

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    _reply(rpc, session)

    assert len(fake_hubspot.writes) == 1
    assert "The user pressed Allow on your approval card" in _woken(fake_openai, asked)


def test_deny_comes_back_to_atlas_as_the_denial_and_it_replies(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    session, card, _ = _carded(fake_openai, rpc)
    asked = len(fake_openai.requests)
    fake_openai.reply(_says("OK, the pilot stays where it is."))

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "dismiss"})
    _reply(rpc, session)

    assert fake_hubspot.writes == []
    told = _woken(fake_openai, asked)
    assert "The user pressed Deny on your approval card" in told
    assert "Do not retry it, and don't reach the same result another way." in told


def _card_now(rpc: Rpc, card_id: str) -> Json:
    cards = rpc.call("approval.list", {"include_recent": True})["cards"]
    return next(c for c in cards if c["id"] == card_id)


def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.05)
    raise AssertionError("never happened")


def test_the_users_next_message_cancels_the_waiting_approval_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    session, card, _ = _carded(fake_openai, rpc)
    asked = len(fake_openai.requests)
    fake_openai.reply("Holding off on the pilot.")

    rpc.submit(session, "Actually, hold off on that.")

    cancelled = _card_now(rpc, card["id"])
    assert cancelled["status"] == "dismissed"
    assert cancelled["outcome"]["state"] == "cancelled"
    assert cancelled["outcome"]["word"] == "Cancelled by your new message"
    assert cancelled["outcome"]["reason"] == {"kind": "new_message"}
    told = json.dumps(conversation(fake_openai.requests[asked]))
    assert "interrupted by the user's new message before anyone answered it" in told
    with pytest.raises(RpcError):
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    assert fake_hubspot.writes == []


def test_a_message_sent_while_the_turn_still_runs_cancels_the_waiting_approval_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot, handed: Handed
) -> None:
    hold = Hold()
    review(fake_openai, blocked(REASON, RULE))
    fake_openai.reply(ToolCall("crm_change", TO_CONTRACT, call_id="call-1"))
    fake_openai.reply(
        ToolCall(
            "crm_change",
            {**TO_CONTRACT, "request_approval": True, "block_reason": REASON},
            call_id="call-2",
        )
    )
    fake_openai.reply("It waits ", hold, "for your Allow.")
    fake_openai.reply("Holding off on the pilot.")
    session = rpc.call("session.create")["session_id"]
    rpc.call(
        "prompt.submit", {"session_id": session, "text": "Move the Acme pilot to Contract sent"}
    )
    hold.wait_reached()
    [card] = [c for c in rpc.call("approval.list")["cards"] if c["kind"] == "auto_review.action"]

    corrected = correct_while_held(rpc, session, "Hold off on that.", hold, handed)
    rpc.events_until_complete(session_id=session)

    assert corrected["status"] == "steered"
    assert _card_now(rpc, card["id"])["status"] == "dismissed"
    with pytest.raises(RpcError):
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    assert fake_hubspot.writes == []


def test_a_message_the_engine_refuses_leaves_the_chats_approval_card_waiting(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.command(
        "charge-customer", exit_code=None, output="Outcome unknown.", status="unknown"
    )
    fake_openai.reply(ToolCall("terminal", {"command": "charge-customer"}))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Run charge-customer once")
    with closing(db.connect()) as database:
        card = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="held-call",
            connection_id=None,
            account="Atlas",
            kind="auto_review.action",
            payload={"tool": "crm_change", "arguments": AMOUNT, "reason": REASON, "rule": RULE},
            summary="Set the Acme pilot to $25k",
            now=time.time(),
        )

    # The turn waits on "Did this go through?", which a new message can't answer.
    with pytest.raises(RpcError):
        rpc.call("prompt.submit", {"session_id": session, "text": "Set the pilot to $25k."})

    assert _card_now(rpc, card.id)["status"] == "pending"


def test_a_card_raised_with_nobody_waiting_expires_after_30_minutes(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, "sam@acmecloud.com")
    # The user sends a draft; the turn Send wakes is Atlas's own, and its CRM change gets a card.
    fake_openai.reply(
        ToolCall(
            "email_send",
            {"to": ["priya@acme.com"], "subject": "Contract", "body": "Sent over."},
            call_id="call-0",
        )
    )
    fake_openai.reply("Here's the email.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Email Priya the contract.")
    draft = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    review(fake_openai, blocked(REASON, RULE))
    fake_openai.reply(ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"))
    fake_openai.reply(
        ToolCall(
            "EditCrmRecord",
            {**TO_CONTRACT, "request_approval": True, "block_reason": REASON},
            call_id="call-2",
        )
    )
    fake_openai.reply("Sent. The stage waits for your Allow.")
    rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})

    def carded() -> list[Json]:
        cards = rpc.call("approval.list")["cards"]
        return [c for c in cards if c["kind"] == "auto_review.action"]

    _until(lambda: bool(carded()))
    [card] = carded()

    clock.now = clock.now + timedelta(minutes=31)

    _until(lambda: _card_now(rpc, card["id"])["status"] == "dismissed")
    expired = _card_now(rpc, card["id"])
    assert "expired before anyone answered it" in (expired["problem"] or "")
    assert expired["outcome"]["state"] == "expired"
    assert expired["outcome"]["reason"] == {"kind": "expired", "waited": 1800}
    assert expired["outcome"]["detail"] == "No answer in 30 minutes, so Atlas didn't do this"


def test_a_held_action_atlas_proposed_itself_with_nobody_waiting_expires_after_30_minutes(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
    browser: TestClient,
    fake_google: FakeGoogle,
    hubspot: str,
) -> None:
    connect_google(rpc, browser, fake_google, "sam@acmecloud.com")
    rpc.call(
        "permission_levels.set",
        {"connection_id": hubspot, "action": "crm_change", "level": "needs_approval"},
    )
    fake_openai.reply(
        ToolCall(
            "email_send",
            {"to": ["priya@acme.com"], "subject": "Contract", "body": "Sent over."},
            call_id="call-0",
        )
    )
    fake_openai.reply("Here's the email.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Email Priya the contract.")
    draft = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    # The turn Send wakes is Atlas's own: its CRM change waits on a card nobody is waiting on.
    fake_openai.reply(ToolCall("crm_change", AMOUNT, call_id="call-1"))
    fake_openai.reply("Sent. The amount waits for your Allow.")
    rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})

    def carded() -> list[Json]:
        return [c for c in rpc.call("approval.list")["cards"] if c["kind"] == "crm.change"]

    _until(lambda: bool(carded()))
    [card] = carded()

    clock.now = clock.now + timedelta(minutes=31)

    _until(lambda: _card_now(rpc, card["id"])["status"] == "dismissed")
    assert "expired before anyone answered it" in (_card_now(rpc, card["id"])["problem"] or "")


def test_a_card_in_the_users_own_turn_waits_as_long_as_they_need(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    _, card, _ = _carded(fake_openai, rpc)

    clock.now = clock.now + timedelta(hours=3)
    time.sleep(0.5)

    assert _card_now(rpc, card["id"])["status"] == "pending"


def test_atlas_cards_on_approvals_do_not_expire_when_chat_cards_do(
    rpc: Rpc, clock: MovableClock
) -> None:
    chat = "unattended-chat"
    now = clock.now.timestamp()
    cards: list[approvals.Card] = []
    with closing(db.connect()) as database:
        sessions.create_session(database, chat, source="chat", model="m", now=now)
        sessions.create_session(database, "routine-run", source="job", model="m", now=now)
        for session in (chat, "routine-run"):
            # Each raised in a turn Atlas started itself, which nobody waits on.
            woke = sessions.add_message(
                database,
                session,
                sessions.Message(
                    "user",
                    "The user sent the email.",
                    display_metadata=sessions.DisplayMetadata(from_atlas=True),
                ),
                now=now,
            )
            turn = tasks.begin(
                database,
                session_id=session,
                message_id=woke,
                instruction="The user sent the email.",
                trigger="chat",
                toolset="chat",
                owner="test",
                now=now,
            )
            tasks.finish(database, turn, "completed", now=now)
            card = approvals.create_card(
                database,
                session_id=session,
                tool_call_id=f"call-{session}",
                connection_id=None,
                account="Atlas",
                kind="auto_review.action",
                payload={
                    "tool": "EditCrmRecord",
                    "arguments": TO_CONTRACT,
                    "reason": REASON,
                    "rule": RULE,
                },
                summary="Move the Acme pilot to Contract sent",
                now=now,
            )
            action_reviews.bind(database, card.id, turn)
            cards.append(card)
    clock.now += timedelta(minutes=31)

    _until(lambda: _card_now(rpc, cards[0].id)["status"] == "dismissed")

    kept = _card_now(rpc, cards[1].id)
    assert kept["place"] == "approvals"
    assert kept["status"] == "pending"


def _held_crm_card(fake_openai: FakeOpenAI, rpc: Rpc, hubspot: str) -> tuple[str, Json]:
    """A chat turn whose CRM change waits on its card because the user set it to Needs approval."""
    rpc.call(
        "permission_levels.set",
        {"connection_id": hubspot, "action": "EditCrmRecord", "level": "needs_approval"},
    )
    fake_openai.reply(ToolCall("EditCrmRecord", AMOUNT, call_id="call-1"))
    fake_openai.reply("It waits for your Allow.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Set the Acme pilot to $25k")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    return session, card


def test_every_held_action_reads_deny_always_allow_allow_once(
    fake_openai: FakeOpenAI, rpc: Rpc, hubspot: str
) -> None:
    _, card = _held_crm_card(fake_openai, rpc, hubspot)

    assert (card["kind"], card["yes_word"], card["no_word"]) == ("crm.change", "Allow once", "Deny")
    assert card["always_allow"] is True


def test_allow_once_on_a_held_crm_change_wakes_atlas_with_what_it_did(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot, hubspot: str
) -> None:
    session, card = _held_crm_card(fake_openai, rpc, hubspot)
    asked = len(fake_openai.requests)
    fake_openai.reply(_says("The pilot is at $25k now."))

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    _reply(rpc, session)

    [write] = fake_hubspot.writes
    assert write.body == {"properties": {"amount": "25000"}}
    assert "The user pressed Allow once on your approval card" in _woken(fake_openai, asked)


def test_allow_all_on_held_crm_changes_makes_each_and_wakes_atlas_once_with_both(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot, hubspot: str
) -> None:
    """A card group of held actions (docs/adr/2026-11-09-one-card-for-many-approvals.md): one
    press of Allow all makes each change, and Atlas wakes once both are done, hearing both
    (reviewed: it woke on the first to finish)."""
    session, held = _held_crm_card(fake_openai, rpc, hubspot)
    # The same change, waiting beside it: a turn's held call holds the turn, so the second is
    # made here as another of the chat's runs would leave it.
    with closing(db.connect()) as database:
        first = approvals.find_card(database, held["id"])
        assert first is not None
        second = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="call-2",
            connection_id=first.connection_id,
            account=first.account,
            kind="crm.change",
            payload=first.payload,
            summary=first.summary,
            now=time.time(),
        )
    cards = [card for card in rpc.call("approval.list")["cards"] if card["session_id"] == session]
    assert {card["id"] for card in cards} == {first.id, second.id}
    assert cards[0]["group"] is not None
    assert cards[0]["group"] == cards[1]["group"]
    asked = len(fake_openai.requests)
    fake_openai.reply(_says("Both changes are in."))

    answer = rpc.call(
        "approval.decide_all",
        {"cards": [{"approval_id": card["id"]} for card in cards], "decision": "approve"},
    )
    _reply(rpc, session)

    assert answer["left"] == []
    # Made once: the other of the same change found the deal changed under it.
    assert [write.body for write in fake_hubspot.writes] == [{"properties": {"amount": "25000"}}]
    with closing(db.connect()) as database:
        done = [approvals.find_card(database, each) for each in (first.id, second.id)]
    assert sorted(card.status if card else "" for card in done) == ["failed", "sent"]
    # One wake, naming what became of each.
    told = _woken(fake_openai, asked)
    assert "didn't go through" in told
    assert "confirmed done" in told


def test_always_allow_on_a_held_action_lets_its_kind_run_with_no_card_from_then_on(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot, hubspot: str
) -> None:
    session, card = _held_crm_card(fake_openai, rpc, hubspot)
    fake_openai.reply("Done, and I won't ask about these again.")

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "always_allow"})
    _reply(rpc, session)

    levels = rpc.call("permission_levels.read", {"connection_id": hubspot})["actions"]
    assert next(a for a in levels if a["id"] == "EditCrmRecord")["level"] == "always_allow"


def test_always_allow_on_a_held_action_whose_account_is_gone_says_how_to_connect_it_again(
    fake_openai: FakeOpenAI, rpc: Rpc, hubspot: str
) -> None:
    _, card = _held_crm_card(fake_openai, rpc, hubspot)
    rpc.call("connection.remove", {"connection_id": hubspot})

    with pytest.raises(RpcError) as refused:
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "always_allow"})

    assert "isn't connected any more" in refused.value.message
    assert "Connectors" in refused.value.message
    [waiting] = [c for c in rpc.call("approval.list")["cards"] if c["id"] == card["id"]]
    assert waiting["status"] == "pending"
