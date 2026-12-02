"""Ordinary action kinds seeded at the store boundary for spoken-admission API cases."""

from contextlib import closing
from uuid import uuid4

from atlas.card_kinds import CardKind
from atlas.store import approvals, sessions
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc

CASES: dict[CardKind, Json] = {
    "email.send": {"to": ["priya@example.test"], "subject": "V7", "body": "Reviewed words."},
    "slack.send": {
        "workspace": "Acme",
        "workspace_address": "acme",
        "text": "Reviewed words.",
        "destination": {
            "channel_id": "C1",
            "label": "#deals",
            "kind": "channel",
            "shared": False,
            "members": 3,
        },
    },
    "imessage.send": {
        "conversation": "Priya",
        "group": False,
        "people": ["priya@example.test"],
        "text": "Reviewed words.",
    },
    "calendar.change": {
        "action": "create",
        "title": "Acme kickoff",
        "start": "2026-10-20T15:00:00Z",
        "end": "2026-10-20T15:30:00Z",
        "attendees": ["priya@example.test"],
    },
    "browser.send": {
        "url": "https://example.test/contact",
        "title": "Contact Acme",
        "button": "Send",
        "fields": [{"label": "Message", "value": "Hello"}],
    },
    "crm.change": {
        "crm": "HubSpot",
        "subject": "deal",
        "word": "deal",
        "crm_id": "42",
        "name": "Acme pilot",
        "old": {"next_step": "Intro"},
        "next_step": "Kickoff",
        "note": None,
        "stages": [],
        "currency": "USD",
    },
}


def seeded(
    rpc: Rpc,
    connection: str,
    kind: CardKind,
    *,
    payload: Json | None = None,
    heading: str | None = None,
    summary: str = "An action whose words the user reviewed",
) -> Json:
    session = uuid4().hex
    with closing(connect()) as database:
        sessions.create_session(database, session, source="job", model="gpt-6-luna", now=1791558000)
        card = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="reviewed-call",
            connection_id=connection,
            account="vivek@esoteria.ai",
            kind=kind,
            payload=payload if payload is not None else CASES[kind],
            summary=summary,
            now=1791558000,
        )
        if heading:
            approvals.set_heading(database, card.id, heading)
    return next(c for c in rpc.call("approval.list")["cards"] if c["id"] == card.id)
