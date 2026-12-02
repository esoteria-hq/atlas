"""Spoken approval confirms the intended draft while clicks and typed sends stay immediate."""

from contextlib import closing
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from atlas.approvals import spoken_approval
from atlas.store import approvals, spoken_approvals
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.spoken_card_cases import CASES, seeded
from tests.api.spoken_decisions import settled
from tests.api.test_ws_approvals import (
    ACCOUNT,
    TO_PRIYA,
    card_of,
    propose,
    updates_until_settled,
)
from tests.api.test_ws_approvals import connected as connected
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.left_out_pages import person


@pytest.fixture(params=[False, True])
def lit_required(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> bool:
    required = bool(request.param)
    monkeypatch.setattr(spoken_approval, "SPOKEN_NEEDS_LIT", required)
    return required


def test_first_spoken_yes_asks_then_the_confirmation_sends_the_exact_draft_once(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    person("Priya Shah", "priya@acme.com")
    _, events = propose(fake_openai, rpc, TO_PRIYA)
    card = card_of(events)
    assert card["spoken_confirm"] == {"question": "Send it to Priya?", "wait_ms": 30000}
    decision = {
        "approval_id": card["id"],
        "decision": "approve",
        "by": "spoken",
        "lit": "opened",
        "expected_revision": card["content_revision"],
        "decision_id": "first-spoken-send",
    }
    with pytest.raises(RpcError) as refused:
        rpc.call("approval.decide", decision)
    assert refused.value.code == 4015
    data = refused.value.data
    assert data is not None
    assert data["question"] == "Send it to Priya?"
    assert isinstance(data["confirm_id"], str) and data["confirm_id"]
    assert isinstance(data["expires_at"], float)
    assert fake_google.sent(ACCOUNT) == []
    assert rpc.call("approval.list")["cards"][0]["status"] == "pending"

    accepted = rpc.call("approval.decide", {**decision, "confirm_id": data["confirm_id"]})
    assert accepted["card"]["decided_by"] == "spoken"
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert rpc.call("approval.decide", decision)["card"]["status"] == "sent"
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.message["To"] == "priya@acme.com"
    assert sent.body() == "Hi Priya,\n\nThursday works.\n"


def _voice(card: Json, **extra: object) -> Json:
    return {
        "approval_id": card["id"],
        "decision": "approve",
        "by": "spoken",
        "lit": "opened",
        "expected_revision": card["content_revision"],
        **extra,
    }


def _challenge(rpc: Rpc, decision: Json) -> Json:
    with pytest.raises(RpcError) as refused:
        rpc.call("approval.decide", decision)
    assert refused.value.code == 4015
    assert refused.value.data is not None
    return refused.value.data


def _draft(rpc: Rpc, model: FakeOpenAI, body: str = "Thursday works.") -> Json:
    _, events = propose(model, rpc, {**TO_PRIYA, "subject": f"V7 {uuid4().hex}", "body": body})
    cards = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert cards, [
        item
        for request in model.requests
        for item in conversation(request)
        if item.get("type") == "function_call_output"
    ]
    return cards[0]


def test_only_the_first_three_accepted_confirmations_ask_and_the_fourth_sends_immediately(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    for number in range(1, 5):
        card = _draft(rpc, fake_openai, f"Approved draft {number}.")
        decision = _voice(card, decision_id=f"spoken-{number}")
        if number <= 3:
            assert card["spoken_confirm"] is not None
            first = _challenge(rpc, decision)
            assert len(fake_google.sent(ACCOUNT)) == number - 1
            decision["confirm_id"] = first["confirm_id"]
        else:
            assert card["spoken_confirm"] is None
        rpc.call("approval.decide", decision)
        assert updates_until_settled(rpc)[-1]["status"] == "sent"
        assert len(fake_google.sent(ACCOUNT)) == number
    assert [sent.body() for sent in fake_google.sent(ACCOUNT)] == [
        "Approved draft 1.\n",
        "Approved draft 2.\n",
        "Approved draft 3.\n",
        "Approved draft 4.\n",
    ]


def test_a_repeated_first_yes_does_not_extend_the_engine_deadline_and_expiry_cannot_send(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    card = _draft(rpc, fake_openai)
    decision = _voice(card)
    first = _challenge(rpc, decision)
    assert first["expires_at"] == clock().timestamp() + 30
    clock.now += timedelta(seconds=29)
    assert _challenge(rpc, decision) == first
    clock.now += timedelta(seconds=1)
    stale = _challenge(rpc, {**decision, "confirm_id": first["confirm_id"]})
    assert stale["confirm_id"] is None and stale["expires_at"] is None
    assert fake_google.sent(ACCOUNT) == []
    fresh = _challenge(rpc, decision)
    assert fresh["confirm_id"] != first["confirm_id"]
    assert fresh["expires_at"] == clock().timestamp() + 30


def test_a_confirmation_cannot_authorize_another_card_lit_claim_or_edited_effect(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    card = _draft(rpc, fake_openai)
    token = _challenge(rpc, _voice(card))["confirm_id"]
    other = _draft(rpc, fake_openai, "Another draft.")
    for changed in (
        _voice(other, confirm_id=token),
        _voice(card, confirm_id=token, lit="arrival"),
        _voice(card, confirm_id=token, edits={"body": "Words the question never approved."}),
    ):
        assert _challenge(rpc, changed)["confirm_id"] is None
    assert fake_google.sent(ACCOUNT) == []
    assert all(c["status"] == "pending" for c in rpc.call("approval.list")["cards"])


def test_a_confirmation_on_a_changed_revision_refuses_without_a_replacement_token(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    card = _draft(rpc, fake_openai)
    token = _challenge(rpc, _voice(card))["confirm_id"]
    with closing(connect()) as database:
        current = approvals.find_card(database, card["id"])
        assert current is not None
        approvals.revise(database, current.id, {**current.payload, "body": "New reviewed words."})
    [changed] = rpc.call("approval.list")["cards"]
    assert _challenge(rpc, _voice(changed, confirm_id=token))["confirm_id"] is None
    assert fake_google.sent(ACCOUNT) == []


def test_a_failed_receipt_rolls_back_the_yes_and_never_starts_its_provider_send(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    card = _draft(rpc, fake_openai)
    decision = _voice(card, decision_id="atomic-spoken-yes")
    token = _challenge(rpc, decision)["confirm_id"]
    with closing(connect()) as database:
        database.execute(
            "CREATE TRIGGER refuse_decision BEFORE INSERT ON approval_decisions"
            " BEGIN SELECT RAISE(ABORT, 'receipt storage failed'); END"
        )
    with pytest.raises(RpcError) as refused:
        rpc.call("approval.decide", {**decision, "confirm_id": token})
    assert refused.value.code == -32603
    assert (
        rpc.call("approval.decision_status", {"decision_id": "atomic-spoken-yes"})["card"] is None
    )
    assert rpc.call("approval.list")["cards"][0]["status"] == "pending"
    assert fake_google.sent(ACCOUNT) == []
    with closing(connect()) as database:
        database.execute("DROP TRIGGER refuse_decision")
    rpc.call("approval.decide", {**decision, "confirm_id": token})
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fake_google.sent(ACCOUNT)) == 1


def test_another_spoken_effect_on_a_settled_card_is_already_decided_not_a_new_question(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    card = _draft(rpc, fake_openai)
    rpc.call(
        "approval.decide",
        {"approval_id": card["id"], "decision": "approve", "decision_id": "clicked-send"},
    )
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    with pytest.raises(RpcError) as refused:
        rpc.call(
            "approval.decide",
            _voice(card, decision_id="another-effect", edits={"body": "Different words."}),
        )
    assert refused.value.code == 4010
    assert refused.value.data is None
    assert len(fake_google.sent(ACCOUNT)) == 1


def test_a_desktop_without_lit_is_legacy_only_while_the_switch_is_off(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle, lit_required: bool
) -> None:
    card = _draft(rpc, fake_openai)
    decision = _voice(card)
    decision.pop("lit")
    if lit_required:
        with pytest.raises(RpcError) as refused:
            rpc.call("approval.decide", decision)
        assert refused.value.code == 4011
        assert fake_google.sent(ACCOUNT) == []
    else:
        rpc.call("approval.decide", decision)
        assert updates_until_settled(rpc)[-1]["status"] == "sent"
        assert len(fake_google.sent(ACCOUNT)) == 1
    another = _draft(rpc, fake_openai)
    assert another["spoken_confirm"] is not None


def test_a_spoken_yes_or_dismiss_without_lit_needs_a_click_while_a_press_or_typed_yes_goes(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    card = _draft(rpc, fake_openai)
    assert card["spoken_confirm"] is not None
    for decision in ("approve", "dismiss"):
        without_lit = _voice(card, decision=decision, decision_id=f"old-desktop-{decision}")
        without_lit.pop("lit")
        with pytest.raises(RpcError) as refused:
            rpc.call("approval.decide", without_lit)
        assert refused.value.code == 4011
        assert refused.value.data is None
    [waiting] = rpc.call("approval.list")["cards"]
    assert waiting["status"] == "pending" and waiting["decided_by"] is None
    assert fake_google.sent(ACCOUNT) == []
    with closing(connect()) as database:
        assert spoken_approvals.counts(database) == {}

    pressed = rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    assert pressed["card"]["decided_by"] == "pressed"
    assert updates_until_settled(rpc)[-1]["status"] == "sent"

    arguments = {**TO_PRIYA, "subject": "Typed with no lit"}
    session, events = propose(fake_openai, rpc, arguments)
    typed = card_of(events)
    fake_openai.reply(ToolCall("email_send", {**arguments, "send_now": True}, call_id="typed-yes"))
    fake_openai.reply("Sent.")
    rpc.submit(session, "Send it")
    done = settled(rpc, typed["id"])
    assert done["status"] == "sent" and done["decided_by"] == "typed"
    assert len(fake_google.sent(ACCOUNT)) == 2
    with closing(connect()) as database:
        assert spoken_approvals.counts(database) == {}


def test_spoken_dismiss_obeys_lit_but_never_asks_or_counts(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle, lit_required: bool
) -> None:
    card = _draft(rpc, fake_openai)
    if lit_required:
        with pytest.raises(RpcError) as refused:
            rpc.call(
                "approval.decide",
                {"approval_id": card["id"], "decision": "dismiss", "by": "spoken"},
            )
        assert refused.value.code == 4011
    answer = rpc.call("approval.decide", _voice(card, decision="dismiss"))
    assert answer["card"]["status"] == "dismissed"
    assert answer["card"]["decided_by"] == "spoken"
    with closing(connect()) as database:
        stored = approvals.find_card(database, card["id"])
        assert stored is not None and stored.decided_lit == "opened"
    assert fake_google.sent(ACCOUNT) == []
    assert _draft(rpc, fake_openai)["spoken_confirm"] is not None


def test_a_provider_failure_still_counts_the_accepted_confirmation(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    fake_google.refuse_gmail(ACCOUNT, 403)
    for number in range(3):
        card = _draft(rpc, fake_openai, f"Draft {number}.")
        decision = _voice(card)
        token = _challenge(rpc, decision)["confirm_id"]
        rpc.call("approval.decide", {**decision, "confirm_id": token})
        assert updates_until_settled(rpc)[-1]["status"] == "failed"
    assert fake_google.sent(ACCOUNT) == []
    assert _draft(rpc, fake_openai)["spoken_confirm"] is None


def test_clicking_during_confirmation_never_uses_or_counts_the_spoken_question(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    for number in range(2):
        card = _draft(rpc, fake_openai, f"Confirmed {number}.")
        decision = _voice(card)
        token = _challenge(rpc, decision)["confirm_id"]
        rpc.call("approval.decide", {**decision, "confirm_id": token})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"
    clicked = _draft(rpc, fake_openai, "Clicked draft.")
    token = _challenge(rpc, _voice(clicked))["confirm_id"]
    rpc.call(
        "approval.decide",
        {
            "approval_id": clicked["id"],
            "decision": "approve",
            "decision_id": "clicked-during-question",
        },
    )
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    recovered = rpc.call(
        "approval.decide", _voice(clicked, confirm_id=token, decision_id="late-capsule-confirm")
    )
    assert recovered["card"]["decided_by"] == "pressed"
    assert len(fake_google.sent(ACCOUNT)) == 3
    assert _draft(rpc, fake_openai)["spoken_confirm"] is not None


def test_the_lit_rule_confirmation_and_expiry_cover_each_ordinary_action_kind(
    rpc: Rpc, connected: str, clock: MovableClock, lit_required: bool
) -> None:
    for kind in CASES:
        card = seeded(rpc, connected, kind)
        assert not card["click_only"]
        assert card["spoken_confirm"] is not None
        if lit_required:
            without_lit = _voice(card)
            without_lit.pop("lit")
            with pytest.raises(RpcError) as refused:
                rpc.call("approval.decide", without_lit)
            assert refused.value.code == 4011
        with pytest.raises(RpcError) as refused:
            rpc.call("approval.decide", _voice(card, lit="drafted"))
        assert refused.value.code == 4011
        first = _challenge(rpc, _voice(card))
        assert first["confirm_id"]
        assert first["expires_at"] == clock().timestamp() + 30
        clock.now += timedelta(seconds=30)
        invalid = _challenge(rpc, _voice(card, confirm_id=first["confirm_id"]))
        assert invalid["confirm_id"] is None
        fresh = _challenge(rpc, _voice(card))
        assert fresh["confirm_id"] != first["confirm_id"]
        decided = rpc.call("approval.decide", _voice(card, decision="dismiss"))["card"]
        assert decided["status"] == "dismissed"


def test_a_capsule_question_belongs_to_the_run_that_just_drafted_the_card(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    fake_openai.reply(ToolCall("email_send", TO_PRIYA))
    fake_openai.reply("Ready.")
    first_press = rpc.call(
        "compose.submit",
        {"instruction": "Draft Priya's email", "screen": {"app": "Atlas public fixture"}},
    )
    card = card_of(rpc.events_until_complete())
    first = _challenge(rpc, _voice(card, lit="drafted"))
    assert first["confirm_id"]
    fake_openai.reply("The weather is sunny.")
    next_press = rpc.call(
        "compose.submit",
        {"instruction": "Tell me the weather", "screen": {"app": "Atlas public fixture"}},
    )
    rpc.events_until_complete()
    assert next_press["session_id"] == first_press["session_id"]
    with pytest.raises(RpcError) as refused:
        rpc.call("approval.decide", _voice(card, lit="drafted", confirm_id=first["confirm_id"]))
    assert refused.value.code == 4011
    assert fake_google.sent(ACCOUNT) == []
    assert rpc.call("approval.list")["cards"][0]["status"] == "pending"


@pytest.mark.parametrize(
    ("kind", "heading", "expected"),
    [
        (
            "crm.change",
            "Allow Atlas to update Acme pilot in HubSpot?",
            "Allow Atlas to update Acme pilot in HubSpot?",
        ),
        ("email.send", "Some prose that is not a question", "Send it to priya@example.test?"),
        ("calendar.change", None, "Invite priya@example.test to Acme kickoff?"),
    ],
)
def test_confirmation_question_precedence_uses_the_current_card_view(
    rpc: Rpc, connected: str, kind: approvals.CardKind, heading: str | None, expected: str
) -> None:
    card = seeded(rpc, connected, kind, heading=heading)
    assert card["spoken_confirm"]["question"] == expected
    assert _challenge(rpc, _voice(card))["question"] == expected


def test_an_overlong_heading_and_key_fall_back_to_a_short_yes_question(
    rpc: Rpc, connected: str
) -> None:
    payload = {**CASES["email.send"], "to": ["a" * 80 + "@example.test"]}
    card = seeded(rpc, connected, "email.send", payload=payload, heading="A" * 80 + "?")
    assert card["spoken_confirm"]["question"] == "Send it?"
    assert _challenge(rpc, _voice(card))["question"] == "Send it?"


def test_the_first_three_count_is_independent_for_every_ordinary_kind(
    rpc: Rpc, connected: str
) -> None:
    for kind in CASES:
        for number in range(4):
            card = seeded(rpc, connected, kind)
            decision = _voice(card)
            if number < 3:
                assert card["spoken_confirm"] is not None
                decision["confirm_id"] = _challenge(rpc, decision)["confirm_id"]
            else:
                assert card["spoken_confirm"] is None
            assert rpc.call("approval.decide", decision)["card"]["status"] == "sending"


def test_two_windows_confirming_one_card_send_and_count_once(
    rpc: Rpc, client: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    card = _draft(rpc, fake_openai)
    token = _challenge(rpc, _voice(card))["confirm_id"]
    with client.websocket_connect("/ws") as socket:
        other = Rpc(socket)
        one = rpc.send("approval.decide", _voice(card, confirm_id=token, decision_id="window"))
        two = other.send("approval.decide", _voice(card, confirm_id=token, decision_id="capsule"))
        assert rpc.answer(one)["card"]["status"] in {"sending", "sent"}
        assert other.answer(two)["card"]["status"] in {"sending", "sent"}
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fake_google.sent(ACCOUNT)) == 1
    for number in range(2):
        following = _draft(rpc, fake_openai, f"Following draft {number}.")
        assert following["spoken_confirm"] is not None
        decision = _voice(following)
        token = _challenge(rpc, decision)["confirm_id"]
        rpc.call("approval.decide", {**decision, "confirm_id": token})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _draft(rpc, fake_openai)["spoken_confirm"] is None


def test_a_purchase_never_takes_a_spoken_yes_or_dismiss_even_with_lit_and_a_token(
    rpc: Rpc, connected: str
) -> None:
    card = seeded(
        rpc,
        connected,
        "finance.buy",
        payload={
            "provider": "ramp",
            "app": "Ramp",
            "item": "Fixture",
            "merchant": "Acme",
            "merchant_url": "https://example.test",
            "line_items": [],
            "amount": {"amount_minor": 100, "currency": "USD", "display": "$1.00"},
            "card": {"name": "Ramp Agent Card (Software)"},
        },
    )
    assert card["click_only"] and card["spoken_confirm"] is None
    for decision in ("approve", "dismiss"):
        with pytest.raises(RpcError) as refused:
            rpc.call("approval.decide", _voice(card, decision=decision, confirm_id="not-a-token"))
        assert refused.value.code == 4011
        assert refused.value.data is None
    [waiting] = rpc.call("approval.list")["cards"]
    assert waiting["status"] == "pending" and waiting["decided_by"] is None


def test_typed_send_during_a_spoken_question_sends_once_without_using_its_count(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    for number in range(2):
        card = _draft(rpc, fake_openai, f"Spoken draft {number}.")
        decision = _voice(card)
        token = _challenge(rpc, decision)["confirm_id"]
        rpc.call("approval.decide", {**decision, "confirm_id": token})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"
    arguments = {**TO_PRIYA, "subject": "Typed during a spoken question"}
    session, events = propose(fake_openai, rpc, arguments)
    typed = card_of(events)
    _challenge(rpc, _voice(typed))
    fake_openai.reply(ToolCall("email_send", {**arguments, "send_now": True}, call_id="typed-yes"))
    fake_openai.reply("Sent.")
    rpc.submit(session, "Send it")
    done = settled(rpc, typed["id"])
    assert done["status"] == "sent" and done["decided_by"] == "typed"
    assert len(fake_google.sent(ACCOUNT)) == 3
    assert _draft(rpc, fake_openai)["spoken_confirm"] is not None


def test_an_unbounded_website_button_still_has_a_question_of_at_most_sixty_characters(
    rpc: Rpc, connected: str
) -> None:
    button = "Deliver " + "a" * 80
    card = seeded(
        rpc,
        connected,
        "browser.send",
        payload={**CASES["browser.send"], "button": button},
        heading="A" * 80 + "?",
        summary="A" * 80,
    )
    assert card["yes_word"] == button
    assert card["spoken_confirm"]["question"] == "Deliver " + "a" * 47 + "… it?"
    assert len(card["spoken_confirm"]["question"]) == 60
    assert _challenge(rpc, _voice(card))["question"] == card["spoken_confirm"]["question"]


def test_bringing_back_a_spoken_dismissal_clears_its_previous_lit_provenance(
    rpc: Rpc, connected: str
) -> None:
    card = seeded(rpc, connected, "email.send")
    rpc.call("approval.decide", _voice(card, decision="dismiss"))
    rpc.call("trail.bring_back", {"card": "approval", "id": card["id"]})
    with closing(connect()) as database:
        returned = approvals.find_card(database, card["id"])
        assert returned is not None and returned.decided_by is None
        assert returned.decided_lit is None
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    with closing(connect()) as database:
        clicked = approvals.find_card(database, card["id"])
        assert clicked is not None and clicked.decided_by == "pressed"
        assert clicked.decided_lit is None


def test_a_pressed_retry_does_not_keep_the_first_spoken_decisions_lit_provenance(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    fake_google.refuse_gmail(ACCOUNT, 403)
    card = _draft(rpc, fake_openai)
    decision = _voice(card)
    token = _challenge(rpc, decision)["confirm_id"]
    rpc.call("approval.decide", {**decision, "confirm_id": token})
    assert updates_until_settled(rpc)[-1]["status"] == "failed"
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "try_again"})
    with closing(connect()) as database:
        retried = approvals.find_card(database, card["id"])
        assert retried is not None and retried.decided_by == "pressed"
        assert retried.decided_lit is None
