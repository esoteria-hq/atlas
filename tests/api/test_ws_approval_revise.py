"""approval.revise over /ws: the user's change in words ("make it shorter", "say Thursday
instead") rewrites a waiting card's editable fields through one side call, checked as an edit is,
and the card stays waiting, never sent; approval.revise_undo puts back the version before it."""

import json
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.harness.draft_revising import INSTRUCTIONS
from atlas.store import approvals, attribution, db, draft_revisions
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, conversation, prompt_sent
from tests.fakes.side_calls import revised_draft

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"
TO_PRIYA: Json = {
    "to": ["priya@acme.com"],
    "cc": [],
    "bcc": [],
    "subject": "Contract",
    "body": "Hi Priya,\n\nThanks for the call. Thursday at 2 works for the review.\n\nRowan",
    "attachments": [],
}
MEMO: Json = {
    "app": "Brex",
    "action": "memo_set",
    "lines": [["Memo now", ""], ["New memo", "Dinner with Acme"]],
    "money": None,
    "warnings": [],
}


def _routed(body: Json) -> bool:
    return prompt_sent(body) == INSTRUCTIONS


@pytest.fixture
def place(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> tuple[str, str]:
    connection = connect_google(rpc, browser, fake_google, ACCOUNT)
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Noted.")
    rpc.submit(session, "Hello")
    return session, connection


def a_card(place: tuple[str, str], kind: approvals.CardKind, payload: Json) -> str:
    session, connection = place
    with closing(db.connect()) as database:
        return approvals.create_card(
            database,
            session_id=session,
            tool_call_id="call-1",
            connection_id=connection,
            account=ACCOUNT,
            kind=kind,
            payload=payload,
            summary=f"A {kind} card",
            now=1791558000,
        ).id


def stored(card_id: str) -> approvals.Card:
    with closing(db.connect()) as database:
        card = approvals.find_card(database, card_id)
    assert card is not None
    return card


def next_update(rpc: Rpc) -> Json:
    event = rpc.event()
    while event["type"] != "approval.update":
        event = rpc.event()
    return event["payload"]["card"]


def test_a_change_in_words_rewrites_the_draft_and_it_stays_waiting(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    shorter = "Hi Priya,\n\nThursday at 2 works.\n\nRowan"
    fake_openai.reply(revised_draft({"subject": "Contract", "body": shorter}), when=_routed)

    card = rpc.call("approval.revise", {"approval_id": email, "words": "make it shorter"})["card"]

    assert (card["status"], card["edited"]) == ("pending", True)
    assert card["body"]["email"]["body"] == shorter
    assert card["body"]["email"]["to"] == ["priya@acme.com"]
    assert stored(email).payload["body"] == shorter
    assert stored(email).proposed_payload == TO_PRIYA
    assert next_update(rpc)["body"]["email"]["body"] == shorter
    asked = json.loads(conversation(fake_openai.side_requests[-1])[-1]["content"])
    assert asked["change"] == "make it shorter"
    assert asked["draft"] == {"subject": "Contract", "body": TO_PRIYA["body"]}


def test_undo_puts_back_the_version_before_the_change(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    fake_openai.reply(
        revised_draft({"subject": "Contract", "body": "Thursday at 2 works."}), when=_routed
    )
    rpc.call("approval.revise", {"approval_id": email, "words": "make it shorter"})
    next_update(rpc)

    card = rpc.call(
        "approval.revise_undo",
        {"approval_id": email, "expected_revision": stored(email).content_revision},
    )["card"]

    assert (card["status"], card["edited"]) == ("pending", False)
    assert card["body"]["email"]["body"] == TO_PRIYA["body"]
    assert stored(email).payload == TO_PRIYA
    assert next_update(rpc)["body"]["email"]["body"] == TO_PRIYA["body"]
    with pytest.raises(RpcError) as again:
        rpc.call(
            "approval.revise_undo",
            {"approval_id": email, "expected_revision": stored(email).content_revision},
        )
    assert again.value.code == RpcErrorCode.INVALID_PARAMS


def test_undo_after_a_second_change_goes_back_one_change(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    fake_openai.reply(
        revised_draft({"subject": "Contract", "body": "Thursday at 2 works."}), when=_routed
    )
    rpc.call("approval.revise", {"approval_id": email, "words": "make it shorter"})
    fake_openai.reply(
        revised_draft({"subject": "Contract", "body": "Friday at 2 works."}), when=_routed
    )
    rpc.call("approval.revise", {"approval_id": email, "words": "say Friday instead"})

    card = rpc.call(
        "approval.revise_undo",
        {"approval_id": email, "expected_revision": stored(email).content_revision},
    )["card"]

    assert (card["body"]["email"]["body"], card["edited"]) == ("Thursday at 2 works.", True)
    assert stored(email).proposed_payload == TO_PRIYA


def test_approving_a_changed_card_sends_the_new_version_and_keeps_what_atlas_wrote(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    fake_openai.reply(
        revised_draft({"subject": "Contract", "body": "Thursday at 2 works."}), when=_routed
    )
    rpc.call("approval.revise", {"approval_id": email, "words": "make it shorter"})

    answer = rpc.call(
        "approval.decide",
        {
            "approval_id": email,
            "decision": "approve",
            "expected_revision": stored(email).content_revision,
        },
    )

    assert (answer["card"]["status"], answer["card"]["edited"]) == ("sending", True)
    assert stored(email).proposed_payload == TO_PRIYA
    assert stored(email).edited_fields() == ["body"]


SLACK: Json = {
    "workspace": "Esoteria",
    "workspace_address": "esoteria.slack.com",
    "destination": {
        "channel_id": "D0PRIYA",
        "label": "DM with Priya Rao",
        "kind": "dm",
        "shared": False,
        "members": 2,
    },
    "thread": None,
    "text": "Hi Priya, sharing the contract now. Let me know if Thursday still works for you.",
    "people": {},
    "channels": {},
    "files": [],
}
NOTE: Json = {
    "note_id": "note-1",
    "title": "Acme",
    "folder": "Notes",
    "account": "iCloud",
    "shared": None,
    "text": "Priya wants the pilot priced per seat. Legal reviews Thursday.",
}
TEXT: Json = {
    "conversation": "Priya Rao",
    "group": False,
    "people": ["+15551234567"],
    "replying_to": None,
    "chat_id": "chat-1",
    "to": "+15551234567",
    "text": "Running ten minutes late, sorry! See you at 2.",
}
INVITE: Json = {
    "action": "create",
    "title": "Acme contract review",
    "start": "2026-10-15T14:00:00-07:00",
    "end": "2026-10-15T14:30:00-07:00",
    "attendees": ["priya@acme.com"],
    "location": "",
    "description": "Walk through the redlines.",
}
CRM: Json = {
    "crm": "HubSpot",
    "subject": "deal",
    "word": "deal",
    "crm_id": "18273645",
    "name": "Acme pilot",
    "old": {"stage": "Discovery", "next_step": "Send pricing"},
    "stage": "Proposal",
    "next_step": "Send pricing on Thursday",
    "note": "Talked pricing with Priya.",
    "stages": ["Discovery", "Proposal", "Closed won"],
}
FORM: Json = {
    "parked_id": "parked-1",
    "url": "https://acme.com/contact",
    "title": "Contact us",
    "button": "Send",
    "fields": [
        {"label": "Name", "value": "Rowan Holland"},
        {"label": "Message", "value": "Hello! We'd love to talk about a pilot for your team."},
    ],
}
SPEND: Json = {
    "work": "apollo.emails",
    "app": "Apollo",
    "action": "Find each person's email",
    "prospect_list": "Q4 targets",
    "count": 25,
    "most": 40,
    "unit": "people",
    "credits_each": 1.0,
    "estimated_credits": 25.0,
    "balance": 100.0,
}


def shown(kind: str, card: Json) -> object:
    match kind:
        case "slack.send":
            return card["body"]["slack"]["text"]
        case "notes.append":
            return card["body"]["note"]["text"]
        case "imessage.send":
            return card["body"]["text_message"]["text"]
        case "calendar.change":
            return card["body"]["calendar"]["start"]
        case "crm.change":
            return [(change["field"], change["new"]) for change in card["body"]["crm"]["changes"]]
        case "browser.send":
            return [field["value"] for field in card["body"]["browser"]["fields"]]
        case _:
            return (card["body"]["spend"]["count"], card["body"]["spend"]["estimated_credits"])


@pytest.mark.parametrize(
    ("kind", "payload", "asked", "answer", "expected"),
    [
        (
            "slack.send",
            SLACK,
            {"text": SLACK["text"]},
            {"text": "Contract's in. Thursday still good?"},
            "Contract's in. Thursday still good?",
        ),
        (
            "notes.append",
            NOTE,
            {"text": NOTE["text"]},
            {"text": "Per-seat pilot pricing; legal Thursday."},
            "Per-seat pilot pricing; legal Thursday.",
        ),
        (
            "imessage.send",
            TEXT,
            {"text": TEXT["text"]},
            {"text": "10 min late, sorry!"},
            "10 min late, sorry!",
        ),
        (
            "calendar.change",
            INVITE,
            {
                "title": INVITE["title"],
                "start": INVITE["start"],
                "end": INVITE["end"],
                "location": "",
                "description": INVITE["description"],
            },
            {
                "title": INVITE["title"],
                "start": "2026-10-16T14:00:00-07:00",
                "end": "2026-10-16T14:30:00-07:00",
                "location": "",
                "description": INVITE["description"],
            },
            "2026-10-16T14:00:00-07:00",
        ),
        (
            "crm.change",
            CRM,
            {"stage": "Proposal", "next_step": "Send pricing on Thursday", "note": CRM["note"]},
            {"stage": "closed won", "next_step": "Kickoff Monday", "note": CRM["note"]},
            [("stage", "Closed won"), ("next_step", "Kickoff Monday")],
        ),
        (
            "browser.send",
            FORM,
            {"fields": {"Name": "Rowan Holland", "Message": FORM["fields"][1]["value"]}},
            {"fields": {"Name": "Rowan Holland", "Message": "Hi! Open to a pilot chat?"}},
            ["Rowan Holland", "Hi! Open to a pilot chat?"],
        ),
        (
            "credits.spend",
            SPEND,
            {"count": 25},
            {"count": 10},
            (10, 10.0),
        ),
    ],
)
def test_every_editable_kind_is_changed_in_words(
    rpc: Rpc,
    place: tuple[str, str],
    fake_openai: FakeOpenAI,
    kind: approvals.CardKind,
    payload: Json,
    asked: Json,
    answer: Json,
    expected: object,
) -> None:
    card_id = a_card(place, kind, payload)
    fake_openai.reply(revised_draft(answer), when=_routed)

    card = rpc.call("approval.revise", {"approval_id": card_id, "words": "change it"})["card"]

    assert json.loads(conversation(fake_openai.side_requests[-1])[-1]["content"])["draft"] == asked
    assert (card["status"], card["edited"]) == ("pending", True)
    assert shown(kind, card) == expected
    restored = rpc.call(
        "approval.revise_undo",
        {"approval_id": card_id, "expected_revision": stored(card_id).content_revision},
    )["card"]
    assert (restored["edited"], stored(card_id).payload) == (False, payload)


def test_a_crm_card_names_its_record_never_its_id(rpc: Rpc, place: tuple[str, str]) -> None:
    card_id = a_card(place, "crm.change", CRM)

    [card] = [each for each in rpc.call("approval.list")["cards"] if each["id"] == card_id]

    assert card["body"]["crm"]["record"] == "deal Acme pilot"


def refused(rpc: Rpc, card_id: str, words: str = "make it shorter") -> RpcError:
    with pytest.raises(RpcError) as refusal:
        rpc.call("approval.revise", {"approval_id": card_id, "words": words})
    return refusal.value


def test_a_card_words_cant_change_is_refused_in_words(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    memo = a_card(place, "finance.write", MEMO)

    refusal = refused(rpc, memo)

    assert refusal.code == RpcErrorCode.INVALID_PARAMS
    assert refusal.message == "Atlas can't change this card in words: ask Atlas for a new one."
    assert not any(_routed(request) for request in fake_openai.side_requests)


def test_a_decided_card_is_refused(rpc: Rpc, place: tuple[str, str]) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    rpc.call("approval.decide", {"approval_id": email, "decision": "dismiss"})

    refusal = refused(rpc, email)

    assert refusal.code == RpcErrorCode.ALREADY_DECIDED
    assert refusal.message == "This card was already dismissed."


@pytest.mark.parametrize(
    "answer",
    [
        {"subject": "Contract"},
        {"subject": "Contract", "body": 42},
        {"subject": "Contract", "body": "Shorter.", "to": "everyone@acme.com"},
        ["not", "an", "object"],
    ],
)
def test_an_answer_that_isnt_the_drafts_fields_changes_nothing(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI, answer: Any
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    fake_openai.reply(revised_draft(answer), when=_routed)

    refusal = refused(rpc, email)

    assert refusal.code == RpcErrorCode.INVALID_PARAMS
    assert refusal.message.startswith("Atlas couldn't make that change.")
    assert (stored(email).payload, stored(email).edited) == (TO_PRIYA, False)


@pytest.mark.parametrize(
    ("outcome", "reason", "words"),
    [
        ("unclear", "Which Thursday: the 15th or the 22nd?", "say Thursday instead"),
        ("cannot", "Atlas can't attach a file to this draft.", "attach the deck"),
        ("cannot", "Atlas can't send it from here: say approve to send it.", "send it now"),
    ],
)
def test_a_change_atlas_cant_tell_or_cant_make_says_why_and_changes_nothing(
    rpc: Rpc,
    place: tuple[str, str],
    fake_openai: FakeOpenAI,
    outcome: str,
    reason: str,
    words: str,
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    unchanged = {"subject": "Contract", "body": TO_PRIYA["body"]}
    fake_openai.reply({"outcome": outcome, "reason": reason, "fields": unchanged}, when=_routed)

    refusal = refused(rpc, email, words)

    assert (refusal.code, refusal.message) == (RpcErrorCode.INVALID_PARAMS, reason)
    assert (stored(email).payload, stored(email).edited) == (TO_PRIYA, False)


def test_a_change_that_says_why_not_with_no_reason_still_changes_nothing(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    shorter = {"subject": "Contract", "body": "Thursday works."}
    fake_openai.reply({"outcome": "cannot", "reason": None, "fields": shorter}, when=_routed)

    assert refused(rpc, email).message.startswith("Atlas couldn't make that change.")
    assert stored(email).payload == TO_PRIYA


def test_when_the_model_fails_nothing_changes(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    fake_openai.fail(400, "invalid_request_error", when=_routed)

    assert refused(rpc, email).message.startswith("Atlas couldn't make that change.")
    assert stored(email).payload == TO_PRIYA


def test_a_rewrite_the_card_wont_take_is_refused_with_its_reason(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    deal = a_card(place, "crm.change", CRM)
    fake_openai.reply(
        revised_draft(
            {"stage": "Negotiation", "next_step": "Send pricing on Thursday", "note": CRM["note"]}
        ),
        when=_routed,
    )

    refusal = refused(rpc, deal, "move it to negotiation")

    assert refusal.message.startswith("HubSpot has no stage 'Negotiation' for Acme pilot.")
    assert stored(deal).payload == CRM


def test_a_rewrite_that_changes_nothing_says_so(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    fake_openai.reply(
        revised_draft({"subject": "Contract", "body": TO_PRIYA["body"]}), when=_routed
    )

    refusal = refused(rpc, email, "what's the weather?")

    assert (
        refusal.message == "Atlas didn't find anything to change for that. The draft is as it was."
    )
    assert stored(email).edited is False


def test_a_slow_rewrite_cannot_overwrite_a_newer_accepted_revision(
    rpc: Rpc, client: TestClient, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    hold = Hold()
    fake_openai.reply(
        hold, revised_draft({"subject": "Contract", "body": "Older revision."}), when=_routed
    )
    first = rpc.send("approval.revise", {"approval_id": email, "words": "first change"})
    hold.wait_reached()
    try:
        with client.websocket_connect("/ws") as socket:
            other = Rpc(socket)
            fake_openai.reply(
                revised_draft({"subject": "Contract", "body": "Newer revision."}), when=_routed
            )
            latest = other.call("approval.revise", {"approval_id": email, "words": "new change"})
            assert latest["card"]["body"]["email"]["body"] == "Newer revision."
    finally:
        hold.release()

    with pytest.raises(RpcError, match="Review the updated version"):
        rpc.answer(first)
    assert stored(email).payload["body"] == "Newer revision."


def test_a_new_version_marks_the_guests_and_files_it_changed_as_the_user_may_edit_them(
    place: tuple[str, str], rpc: Rpc
) -> None:
    meeting: Json = {
        "action": "create",
        "title": "Acme pilot review",
        "start": "2026-11-06T15:00:00+00:00",
        "end": "2026-11-06T15:30:00+00:00",
        "attendees": ["priya@acme.com"],
    }
    plan = {"name": "plan.pdf", "source": "file", "size": 120}
    invite = a_card(place, "calendar.change", meeting)
    email = a_card(place, "email.send", {**TO_PRIYA, "attachments": [plan]})
    with closing(db.connect()) as database:
        approvals.revise(
            database, invite, {**meeting, "attendees": ["priya@acme.com", "dana@acme.com"]}
        )
        approvals.revise(database, email, {**TO_PRIYA, "attachments": []})

    cards = {card["id"]: card for card in rpc.call("approval.list")["cards"]}

    assert cards[invite]["changed_in_revision"] == ["attendees"]
    assert cards[email]["changed_in_revision"] == ["attachments"]


def test_a_keyed_change_in_words_is_answered_before_its_update(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    fake_openai.reply(revised_draft({"subject": "Contract", "body": "Thursday."}), when=_routed)

    asked = rpc.send(
        "approval.revise", {"approval_id": email, "words": "shorter", "request_key": "revise-1"}
    )

    assert "approval.update" not in rpc.before_answer(asked)
    assert next_update(rpc)["body"]["email"]["body"] == "Thursday."


def test_a_keyed_undo_of_a_change_in_words_is_answered_before_its_update(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    fake_openai.reply(revised_draft({"subject": "Contract", "body": "Thursday."}), when=_routed)
    rpc.call("approval.revise", {"approval_id": email, "words": "shorter"})
    next_update(rpc)
    rpc.received()

    asked = rpc.send(
        "approval.revise_undo",
        {
            "approval_id": email,
            "expected_revision": stored(email).content_revision,
            "request_key": "undo-1",
        },
    )

    assert "approval.update" not in rpc.before_answer(asked)
    assert next_update(rpc)["body"]["email"]["body"] == TO_PRIYA["body"]


def test_successful_revision_records_draft_revision_and_attribution(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    session, _ = place
    email = a_card(place, "email.send", TO_PRIYA)
    shorter = "Hi Priya,\n\nThursday at 2 works.\n\nRowan"
    fake_openai.reply(revised_draft({"subject": "Contract", "body": shorter}), when=_routed)

    rpc.call("approval.revise", {"approval_id": email, "words": "make it shorter"})

    with closing(db.connect()) as database:
        revisions = draft_revisions.unconsumed(database)
        events = attribution.for_card(database, email)

    assert len(revisions) == 1
    assert revisions[0].card_id == email
    assert revisions[0].card_kind == "email.send"
    assert revisions[0].words == "make it shorter"
    assert revisions[0].before_payload == {"subject": "Contract", "body": TO_PRIYA["body"]}
    assert revisions[0].after_payload == {"subject": "Contract", "body": shorter}
    assert revisions[0].consumed_at is None
    assert len(events) == 1
    assert events[0].surface == "approval.revise"
    assert events[0].outcome == "revised"
    assert events[0].card_id == email
    assert events[0].card_kind == "email.send"
    assert events[0].session_id == session
    assert events[0].created_at == revisions[0].created_at


def test_undo_and_failed_revisions_do_not_record_revisions_or_attribution(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    email = a_card(place, "email.send", TO_PRIYA)
    unchanged = {"subject": "Contract", "body": TO_PRIYA["body"]}
    fake_openai.reply(
        {"outcome": "cannot", "reason": "Cannot attach files.", "fields": unchanged},
        when=_routed,
    )

    refused(rpc, email, "attach the deck")

    with closing(db.connect()) as database:
        assert draft_revisions.unconsumed(database) == []
        assert attribution.for_card(database, email) == []

    fake_openai.reply(
        revised_draft({"subject": "Contract", "body": "Thursday at 2 works."}),
        when=_routed,
    )
    rpc.call("approval.revise", {"approval_id": email, "words": "make it shorter"})
    rpc.call(
        "approval.revise_undo",
        {"approval_id": email, "expected_revision": stored(email).content_revision},
    )

    with closing(db.connect()) as database:
        assert len(draft_revisions.unconsumed(database)) == 1
        assert len(attribution.for_card(database, email)) == 1
