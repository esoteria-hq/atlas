"""The wake after the user's decision on a chat draft names what they decided, as the card's own
key says it (Book, Update, Cancel meeting, Decline, Accept, Send), and how: pressed, said or
typed."""

from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.card_kinds import CardKind
from atlas.harness.card_wakes import after_send
from atlas.store.approvals import Card, DecidedBy

NOW = datetime(2026, 11, 3, 9, 30, tzinfo=UTC)
MEETING = {
    "title": "Acme call",
    "start": "2026-11-04T15:00:00+00:00",
    "end": "2026-11-04T15:30:00+00:00",
    "attendees": ["sam@acme.com"],
    "response": None,
}


def _card(
    kind: CardKind, payload: dict[str, Any], *, decided_by: DecidedBy | None = "pressed"
) -> Card:
    return Card(
        id="card-7",
        session_id="s",
        tool_call_id="call-1",
        connection_id="google-1",
        account="dana@acme.com",
        kind=kind,
        payload=payload,
        proposed_payload=None,
        summary="Acme call",
        status="sent",
        problem=None,
        result_id="evt-1",
        result_link=None,
        outcome=None,
        created_at=NOW.timestamp(),
        decided_at=NOW.timestamp(),
        decided_by=decided_by,
    )


@pytest.mark.parametrize(
    ("change", "pressed"),
    [
        ({"action": "create"}, "pressed Book on"),
        ({"action": "update"}, "pressed Update on"),
        ({"action": "cancel"}, "pressed Cancel meeting on"),
        ({"action": "cancel", "declines": True}, "pressed Decline on"),
        ({"action": "respond", "response": "accepted"}, "pressed Accept on"),
        ({"action": "respond", "response": "declined"}, "pressed Decline on"),
    ],
)
def test_a_calendar_card_s_wake_names_the_decision_its_key_made(
    change: dict[str, Any], pressed: str
) -> None:
    told = after_send(_card("calendar.change", {**MEETING, **change}), provider="Google")

    assert f"The user {pressed} your calendar card" in told
    assert "Send" not in told.split("]")[0]


def test_a_spoken_decision_is_told_as_said() -> None:
    card = _card(
        "calendar.change",
        {**MEETING, "action": "respond", "response": "accepted"},
        decided_by="spoken",
    )

    told = after_send(card, provider="Google")

    assert 'The user said "Accept" to your calendar card' in told


def test_an_email_draft_s_wake_still_says_send() -> None:
    email = {"to": ["sam@acme.com"], "subject": "Hi", "body": "Hello"}

    told = after_send(_card("email.send", email), provider="Gmail")

    assert "The user pressed Send on your email draft card as you wrote it." in told
