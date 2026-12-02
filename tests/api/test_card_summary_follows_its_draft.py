"""A card's summary (its name on the card, in approval.list and on the chat's card) follows the
draft: a change in words, Undo, or an edit approved with the card says the new subject, title,
recipients or time in place of the old, in the words the summary was written in."""

from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.harness.draft_revising import INSTRUCTIONS
from atlas.store import approvals, db
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent
from tests.fakes.side_calls import revised_draft

type Json = dict[str, Any]

ACCOUNT = "vivek@esoteria.ai"
PRICING: Json = {
    "to": ["priya@acme.com"],
    "cc": [],
    "bcc": [],
    "subject": "Attio pricing: four plans and what each costs per seat",
    "body": "Hi Priya,\n\nAttio has four plans, each priced per seat per month.\n\nVivek",
    "attachments": [],
}
REVIEW: Json = {
    "action": "create",
    "calendar_id": ACCOUNT,
    "event_id": None,
    "changed": ["attendees", "description", "end", "location", "start", "title"],
    "add_meet": False,
    "response": None,
    "title": "Acme contract review",
    "start": "2026-10-15T14:00:00-07:00",
    "end": "2026-10-15T14:30:00-07:00",
    "attendees": ["priya@acme.com"],
    "location": "",
    "description": "Walk through the redlines.",
    "notify": True,
    "zone": "America/Los_Angeles",
}


@pytest.fixture
def place(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> tuple[str, str]:
    connection = connect_google(rpc, browser, fake_google, ACCOUNT)
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Noted.")
    rpc.submit(session, "Hello")
    return session, connection


def a_card(place: tuple[str, str], kind: approvals.CardKind, payload: Json, summary: str) -> str:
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
            summary=summary,
            now=1791558000,
        ).id


def stored_summary(card_id: str) -> str:
    with closing(db.connect()) as database:
        card = approvals.find_card(database, card_id)
    assert card is not None
    return card.summary


def listed_summary(rpc: Rpc, card_id: str) -> str:
    return next(c["summary"] for c in rpc.call("approval.list")["cards"] if c["id"] == card_id)


def _routed(body: Json) -> bool:
    return prompt_sent(body) == INSTRUCTIONS


def test_a_shorter_subject_renames_the_card_and_undo_names_it_back(
    rpc: Rpc, place: tuple[str, str], fake_openai: FakeOpenAI
) -> None:
    email = a_card(place, "email.send", PRICING, f"Email to priya@acme.com: {PRICING['subject']}")
    fake_openai.reply(
        revised_draft(
            {"subject": "Attio pricing: four plans per seat", "body": "Four plans, per seat."}
        ),
        when=_routed,
    )

    card = rpc.call("approval.revise", {"approval_id": email, "words": "make it shorter"})["card"]

    renamed = "Email to priya@acme.com: Attio pricing: four plans per seat"
    assert card["summary"] == renamed
    assert listed_summary(rpc, email) == renamed
    assert stored_summary(email) == renamed

    card = rpc.call(
        "approval.revise_undo",
        {"approval_id": email, "expected_revision": card["content_revision"]},
    )["card"]

    assert card["summary"] == f"Email to priya@acme.com: {PRICING['subject']}"
    assert stored_summary(email) == card["summary"]


def test_an_email_approved_with_new_recipients_and_subject_is_named_by_them(
    rpc: Rpc, place: tuple[str, str]
) -> None:
    email = a_card(place, "email.send", PRICING, f"Email to priya@acme.com: {PRICING['subject']}")

    card = rpc.call(
        "approval.decide",
        {
            "approval_id": email,
            "decision": "approve",
            "edits": {"to": ["dana@acme.com", "priya@acme.com"], "subject": "Attio's plans"},
        },
    )["card"]

    assert card["summary"] == "Email to dana@acme.com, priya@acme.com: Attio's plans"
    assert stored_summary(email) == card["summary"]


@pytest.mark.parametrize(
    "summary,renamed",
    [
        # As EditCalendarEvent names a new event.
        (
            "Invite priya@acme.com: Acme contract review, Thu Oct 15, 2:00 PM PDT",
            "Invite priya@acme.com: Acme redlines, Fri Oct 16, 9:30 AM PDT",
        ),
        # As Find a time's spoken invite names it.
        (
            "Invite priya@acme.com: Acme contract review, Thu, Oct 15, 2:00 pm to 2:30 pm PDT",
            "Invite priya@acme.com: Acme redlines, Fri, Oct 16, 9:30 am to 10:00 am PDT",
        ),
    ],
)
def test_an_invite_approved_at_another_time_is_named_by_its_title_and_time(
    rpc: Rpc, place: tuple[str, str], summary: str, renamed: str
) -> None:
    invite = a_card(place, "calendar.change", REVIEW, summary)

    card = rpc.call(
        "approval.decide",
        {
            "approval_id": invite,
            "decision": "approve",
            "edits": {
                "title": "Acme redlines",
                "start": "2026-10-16T09:30:00-07:00",
                "end": "2026-10-16T10:00:00-07:00",
            },
        },
    )["card"]

    assert card["summary"] == renamed
