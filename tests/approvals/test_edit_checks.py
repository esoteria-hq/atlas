"""An edit the rep makes to a waiting card (in its editor, or in words) is refused, in their
words, when it would break what the card does: an email with no one or no address to go to, a
new email with no subject, a reply moved out of its thread; a calendar change at a time that
isn't one or ending before it starts, a cancel or answer changed at all, notes Atlas only has a
preview of; a line break in a website's one-line field."""

from typing import Any

import pytest

from atlas.approvals.approvals import CardRefused, edited
from atlas.card_kinds import CardKind
from atlas.store.approvals import Card


def card(kind: CardKind, **payload: Any) -> Card:
    return Card(
        id="c1",
        session_id="s1",
        tool_call_id="t1",
        connection_id=None,
        account="rowan@example.com",
        kind=kind,
        payload=payload,
        proposed_payload=None,
        summary="",
        status="pending",
        problem=None,
        result_id=None,
        result_link=None,
        outcome=None,
        created_at=0.0,
        decided_at=None,
    )


EMAIL: dict[str, Any] = {
    "to": ["priya@acme.com"],
    "cc": [],
    "bcc": [],
    "subject": "Pilot",
    "body": "Hi",
}
MEETING: dict[str, Any] = {
    "action": "update",
    "title": "Pilot call",
    "start": "2026-10-15T14:00:00-07:00",
    "end": "2026-10-15T14:30:00-07:00",
    "changed": [],
}


@pytest.mark.parametrize(
    ("edits", "why"),
    [
        ({"to": []}, "at least one recipient"),
        ({"to": ["priya"]}, "priya isn't an email address"),
        ({"cc": ["raj@acme"]}, "raj@acme isn't an email address"),
        ({"subject": "  "}, "A new email needs a subject"),
    ],
)
def test_an_email_edit_that_breaks_it_is_refused(edits: dict[str, Any], why: str) -> None:
    with pytest.raises(CardRefused, match=why):
        edited(card("email.send", **EMAIL, thread_id=None), edits)


def test_a_replys_subject_stays_so_it_stays_in_its_thread() -> None:
    reply = card("email.send", **{**EMAIL, "subject": "Re: Pilot"}, thread_id="t9")

    with pytest.raises(CardRefused, match="keeps its thread's subject"):
        edited(reply, {"subject": "Pilot, signed"})
    assert edited(reply, {"body": "Thursday works."})["body"] == "Thursday works."


def test_named_addresses_are_kept() -> None:
    to = ["Priya Shah <priya@acme.com>"]

    assert edited(card("email.send", **EMAIL, thread_id=None), {"to": to})["to"] == to


@pytest.mark.parametrize(
    ("edits", "why"),
    [
        ({"start": "Thursday 3pm"}, "isn't a time Atlas can read"),
        ({"start": "2026-10-15T15:00:00"}, "needs its time zone"),
        ({"end": "2026-10-15T13:00:00-07:00"}, "has to end after it starts"),
    ],
)
def test_a_meeting_edit_at_a_time_that_cant_be_is_refused(edits: dict[str, Any], why: str) -> None:
    with pytest.raises(CardRefused, match=why):
        edited(card("calendar.change", **MEETING), edits)


@pytest.mark.parametrize("action", ["cancel", "respond"])
def test_a_cancel_or_an_answer_isnt_edited(action: str) -> None:
    with pytest.raises(CardRefused, match="can't be edited"):
        edited(card("calendar.change", **{**MEETING, "action": action}), {"title": "New"})


def test_notes_atlas_only_has_a_preview_of_arent_changed() -> None:
    outlook = card("calendar.change", **MEETING, notes_cut=True)

    with pytest.raises(CardRefused, match="only part of these notes"):
        edited(outlook, {"description": "Bring the SOC 2 report."})
    assert edited(outlook, {"title": "Pilot review"})["title"] == "Pilot review"


def test_a_line_break_in_a_websites_one_line_field_is_refused() -> None:
    page = card(
        "browser.send",
        fields=[
            {"label": "Subject", "value": "Q3", "one_line": True},
            {"label": "Message", "value": "Hi", "one_line": False},
        ],
    )

    with pytest.raises(CardRefused, match="Subject holds one line"):
        edited(page, {"fields": {"Subject": "Q3\nnumbers"}})
    lines = edited(page, {"fields": {"Message": "Hi\nthere"}})["fields"]
    assert lines[1]["value"] == "Hi\nthere"
