"""A card approval and a slow rewrite must refer to the exact reviewed content."""

from contextlib import closing

import pytest

from atlas.store import approvals
from atlas.store.db import connect
from tests.api.rpc import Rpc, RpcError
from tests.api.spoken_decisions import challenge
from tests.api.test_ws_approvals import (
    ACCOUNT,
    TO_PRIYA,
    card_of,
    propose,
    updates_until_settled,
)
from tests.api.test_ws_approvals import (
    connected as connected,
)
from tests.api.widgets import ask
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI


def test_stale_approval_sends_nothing_and_fresh_review_sends_exact_new_words(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    _, events = propose(fake_openai, rpc, TO_PRIYA)
    reviewed = card_of(events)
    assert reviewed["content_revision"] == 1
    with closing(connect()) as database:
        stored = approvals.find_card(database, reviewed["id"])
        assert stored is not None
        approvals.revise(database, stored.id, {**stored.payload, "body": "New reviewed words."})
    [updated] = rpc.call("approval.list")["cards"]
    assert updated["content_revision"] == 2

    with pytest.raises(RpcError, match="Review the updated version"):
        rpc.call(
            "approval.decide",
            {
                "approval_id": reviewed["id"],
                "decision": "approve",
                "expected_revision": 1,
            },
        )
    assert fake_google.sent(ACCOUNT) == []
    assert rpc.call("approval.list")["cards"][0]["status"] == "pending"

    rpc.call(
        "approval.decide",
        {
            "approval_id": updated["id"],
            "decision": "approve",
            "expected_revision": 2,
        },
    )
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.body() == "New reviewed words.\n"


def test_one_decision_identity_can_be_recovered_and_replayed_without_sending_twice(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    _, events = propose(fake_openai, rpc, TO_PRIYA)
    card = card_of(events)
    decision = {
        "approval_id": card["id"],
        "decision": "approve",
        "expected_revision": card["content_revision"],
        "decision_id": "reviewed-send",
    }
    rpc.call("approval.decide", decision)
    assert updates_until_settled(rpc)[-1]["status"] == "sent"

    recovered = rpc.call("approval.decision_status", {"decision_id": "reviewed-send"})
    assert recovered["card"]["status"] == "sent"
    assert rpc.call("approval.decide", decision)["card"]["status"] == "sent"
    assert len(fake_google.sent(ACCOUNT)) == 1
    with pytest.raises(RpcError, match="different decision"):
        rpc.call("approval.decide", {**decision, "edits": {"body": "Another message"}})
    assert len(fake_google.sent(ACCOUNT)) == 1


def test_unrelated_chat_direction_preserves_the_waiting_draft(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    session, events = propose(fake_openai, rpc, TO_PRIYA)
    reviewed = card_of(events)
    fake_openai.reply("Acme is in London.")
    rpc.submit(session, "Where is Acme based?")
    cards = rpc.call("approval.list")["cards"]
    [kept] = [card for card in cards if card["id"] == reviewed["id"]]
    assert kept["email"] == reviewed["email"]
    assert kept["status"] == "pending"
    assert kept["review_problem"] is None
    assert fake_google.sent(ACCOUNT) == []
    rpc.call(
        "approval.decide",
        {
            "approval_id": kept["id"],
            "decision": "approve",
            "expected_revision": kept["content_revision"],
        },
    )
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fake_google.sent(ACCOUNT)) == 1


def test_a_late_confirmation_is_told_to_the_model_after_an_unknown_outcome(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session, events = propose(fake_openai, rpc, TO_PRIYA)
    card = card_of(events)
    with closing(connect()) as database:
        stored = approvals.find_card(database, card["id"])
        assert stored is not None
        approvals.start_sending(database, stored.id, stored.payload, now=10)
        approvals.finish(database, stored.id, "unknown", problem="Gmail did not answer.")
        assert [item.status for item in approvals.take_outcomes(database, session, now=11)] == [
            "unknown"
        ]
        approvals.settle_unknown(database, stored.id, "sent", said="Found in Sent.", result_id="m1")
        [confirmed] = approvals.take_outcomes(database, session, now=12)
        assert confirmed.status == "sent"
        assert confirmed.result_id == "m1"
        assert approvals.take_outcomes(database, session, now=13) == []


def test_not_now_and_bring_back_advance_state_without_changing_reviewed_content(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _, events = propose(fake_openai, rpc, TO_PRIYA)
    card = card_of(events)
    aside = rpc.call(
        "approval.decide",
        {"approval_id": card["id"], "decision": "not_now", "expected_revision": 1},
    )["card"]
    assert aside["state_revision"] > card["state_revision"]
    assert aside["content_revision"] == 1
    back = rpc.call(
        "approval.decide",
        {"approval_id": card["id"], "decision": "back_now", "expected_revision": 1},
    )["card"]
    assert back["state_revision"] > aside["state_revision"]
    assert back["content_revision"] == 1


def test_set_aside_bring_back_and_dismiss_need_no_revision_on_a_revised_card(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    """Needs you's Set aside list sends no revision: putting a card off, bringing it back or
    dismissing it reads none of its words, so a revised card moves like any other."""
    _, events = propose(fake_openai, rpc, TO_PRIYA)
    card = card_of(events)
    with closing(connect()) as database:
        stored = approvals.find_card(database, card["id"])
        assert stored is not None
        approvals.revise(database, stored.id, {**stored.payload, "body": "Shorter."})
    for decision in ("not_now", "back_now", "dismiss"):
        moved = rpc.call("approval.decide", {"approval_id": card["id"], "decision": decision})[
            "card"
        ]
        assert moved["content_revision"] == 2
    assert moved["status"] == "dismissed"
    assert fake_google.sent(ACCOUNT) == []


def test_answering_atlas_question_keeps_the_draft_waiting_and_sendable(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    """The user's answer gives the turn a new direction but decides nothing about the draft they
    have in front of them: it still sends exactly as shown
    (`.scratch/ci-runs-per-pr/issues/20-a-message-keeps-a-waiting-card.md`)."""
    from tests.fakes.fake_openai import ToolCall

    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("email_send", TO_PRIYA))
    # A chat asks with a SendToUser widget, which ends the turn; the user's pick is their next
    # message.
    fake_openai.reply(ask("Which market?", ["London", "Paris"], call_id="market"))
    reviewed = card_of(rpc.submit(session, "Draft Priya's email and research the market"))
    [question] = [
        step
        for step in rpc.call("task.list", {"session_id": session, "latest": True})["tasks"]
        if step["status"] == "waiting"
    ]
    assert question["wait_reason"] == "answer"
    fake_openai.reply("I'll use London.")
    rpc.submit(session, "London")
    [kept] = [card for card in rpc.call("approval.list")["cards"] if card["id"] == reviewed["id"]]
    assert kept["email"] == reviewed["email"]
    assert kept["review_problem"] is None
    rpc.call(
        "approval.decide",
        {
            "approval_id": kept["id"],
            "decision": "approve",
            "expected_revision": kept["content_revision"],
        },
    )
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fake_google.sent(ACCOUNT)) == 1


def test_a_changed_draft_after_the_answer_replaces_the_one_waiting(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    """A draft the user's later direction changed (the answer to Atlas's question) replaces the
    one still waiting for the same email, rather than waiting beside it."""
    from tests.fakes.fake_openai import ToolCall

    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("email_send", TO_PRIYA))
    fake_openai.reply(ask("Which day?", ["Thursday", "Friday"], call_id="day"))
    first = card_of(rpc.submit(session, "Draft Priya's email and ask me which day"))
    friday = {**TO_PRIYA, "body": "Hi Priya,\n\nFriday works."}
    fake_openai.reply(ToolCall("email_send", friday, call_id="again"))
    fake_openai.reply("Changed it to Friday.")

    rpc.submit(session, "Friday")

    cards = rpc.call("approval.list", {"include_recent": True})["cards"]
    waiting = [card for card in cards if card["status"] == "pending"]
    assert [card["email"]["body"] for card in waiting] == [friday["body"]]
    assert next(card for card in cards if card["id"] == first["id"])["status"] == "dismissed"
    assert fake_google.sent(ACCOUNT) == []


def test_the_same_decision_from_another_window_is_answered_as_the_first(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    """Compose and the main window each give a decision its own id: a yes from both is one yes,
    the second answered with the card the first decided, not refused as already decided."""
    _, events = propose(fake_openai, rpc, TO_PRIYA)
    card = card_of(events)
    yes = {
        "approval_id": card["id"],
        "decision": "approve",
        "expected_revision": card["content_revision"],
    }
    said = {**yes, "decision_id": "compose-yes", "by": "spoken", "lit": "opened"}
    asked = challenge(rpc, said)
    rpc.call("approval.decide", {**said, "confirm_id": asked["confirm_id"]})
    assert updates_until_settled(rpc)[-1]["status"] == "sent"

    again = rpc.call("approval.decide", {**yes, "decision_id": "window-yes"})
    assert again["card"]["status"] == "sent"
    assert len(fake_google.sent(ACCOUNT)) == 1
    recovered = rpc.call("approval.decision_status", {"decision_id": "window-yes"})
    assert recovered["card"]["status"] == "sent"
    with pytest.raises(RpcError, match="already approved"):
        rpc.call("approval.decide", {**yes, "decision": "dismiss", "decision_id": "window-no"})
    with pytest.raises(RpcError, match="already approved"):
        rpc.call(
            "approval.decide",
            {**yes, "decision_id": "window-edited", "edits": {"body": "Other words."}},
        )
