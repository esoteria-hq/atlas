"""Email draft card upgrades (reply deep-links, remove_signature edit, live attachment sync)
and inbox cleanup info card contract."""

import json
import sqlite3
from contextlib import closing
from typing import Any

from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from atlas.api import card_bodies
from atlas.api.contracts.info_cards import InfoCard
from atlas.store import approvals as approval_store
from atlas.store import sessions
from atlas.store.db import connect
from atlas.store.email_attachment_sync import refresh_pending_email_attachments
from atlas.tools.info_cards import cards_shown, show_info_cards
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail

type Json = dict[str, Any]

GMAIL = "rowan@example.com"


def _base_email_payload(**extra: Any) -> Json:
    return {
        "to": ["priya@acme.com"],
        "cc": [],
        "bcc": [],
        "subject": "Re: Pilot",
        "body": "Sounds good, see you Thursday.",
        "thread_id": "thread-42",
        "signature": "<div>Rowan Holland</div>",
        **extra,
    }


def _wait_settled(rpc: Rpc) -> list[Json]:
    updates: list[Json] = []
    while not updates or updates[-1]["status"] in ("pending", "sending"):
        event = rpc.event()
        if event["type"] == "approval.update":
            updates.append(event["payload"]["card"])
    return updates


def _create_session(database: sqlite3.Connection, session_id: str = "sess-1") -> str:
    sessions.create_session(database, session_id, source="chat", model="test", now=10.0)
    return session_id


def _create_card(
    database: sqlite3.Connection,
    *,
    session_id: str,
    card_id: str,
    attachments: list[Json],
    kind: str = "email.send",
    now: float = 100.0,
) -> approval_store.Card:
    payload: Json = (
        _base_email_payload(attachments=attachments)
        if kind == "email.send"
        else {
            "workspace": "Acme",
            "workspace_address": "acme.slack.com",
            "destination": {},
            "text": "Hi",
            "files": attachments,
        }
    )
    return approval_store.create_card(
        database,
        session_id=session_id,
        tool_call_id=f"call-{card_id}",
        connection_id="conn-1",
        account=GMAIL,
        kind=kind,  # pyright: ignore[reportArgumentType] - test helper exercises email and slack kinds
        payload=payload,
        summary="Test card",
        now=now,
        card_id=card_id,
    )


def test_email_of_derives_reply_links_and_rejects_unsafe_urls() -> None:
    gmail_draft = card_bodies.email_of(_base_email_payload(provider="google"), GMAIL)
    assert gmail_draft.reply_link == (
        "https://mail.google.com/mail/?authuser=rowan%40example.com#all/thread-42"
    )
    assert gmail_draft.signature_removed is False

    explicit = card_bodies.email_of(
        _base_email_payload(
            reply_link="https://outlook.office.com/mail/deeplink/read/AAMk123",
            signature_removed=True,
        ),
        GMAIL,
    )
    assert explicit.reply_link == "https://outlook.office.com/mail/deeplink/read/AAMk123"
    assert explicit.signature_removed is True

    outlook_reply = card_bodies.email_of(
        _base_email_payload(
            provider="microsoft",
            replying_to={
                "sender": "Priya <priya@acme.com>",
                "date": "2026-10-13T15:02:00Z",
                "subject": "Pilot",
                "preview": "Quick check",
                "web_link": "https://outlook.office.com/mail/id/msg-9",
            },
        ),
        "rowan@contoso.com",
    )
    assert outlook_reply.reply_link == "https://outlook.office.com/mail/id/msg-9"

    unsafe = card_bodies.email_of(
        _base_email_payload(reply_link="javascript:alert(1)", web_link="data:text/html,hi"),
        GMAIL,
    )
    assert unsafe.reply_link is None


def test_gmail_reply_card_includes_reply_link_and_remove_signature_omits_signature(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL, name="Rowan Holland")
    mailbox = fake_google.mailbox(GMAIL)
    mailbox.signatures = {GMAIL: "<div>Rowan Holland, Founder</div>"}
    mailbox.add(
        Mail(
            "thread-99",
            "Priya Shah <priya@acme.com>",
            "Pilot",
            "Are we still on for Thursday?",
        )
    )

    fake_openai.reply(
        ToolCall(
            "DraftExternalMessage",
            {
                "platform": "email",
                "account": GMAIL,
                "thread_id": "thread-99",
                "body": "Yes, Thursday at 2 works.",
            },
            call_id="call-1",
        )
    )
    fake_openai.reply("Drafted your reply.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Reply to Priya")

    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    email = card["body"]["email"]
    assert email["reply_link"] == (
        "https://mail.google.com/mail/?authuser=rowan%40example.com#all/thread-99"
    )
    assert "Rowan Holland" in email["signature"]
    assert email["signature_removed"] is False

    rpc.call(
        "approval.decide",
        {
            "approval_id": card["id"],
            "decision": "approve",
            "expected_revision": card["content_revision"],
            "edits": {"remove_signature": True},
        },
    )
    updates = _wait_settled(rpc)
    settled = updates[-1]
    assert settled["status"] == "sent"
    assert settled["body"]["email"]["signature_removed"] is True

    sent = fake_google.sent(GMAIL)[0]
    assert "Thursday at 2 works." in sent.body()
    assert "Rowan Holland, Founder" not in sent.body()


def test_refresh_pending_email_attachments_updates_matching_pending_cards() -> None:
    with closing(connect()) as database:
        session_id = _create_session(database)
        pending_pub = _create_card(
            database,
            session_id=session_id,
            card_id="card-pub",
            attachments=[
                {
                    "source": "published",
                    "published_id": "file-1",
                    "name": "Proposal v1.pdf",
                    "size": 1024,
                    "digest": "old-digest",
                    "drive_state": "stale",
                }
            ],
        )
        pending_drive = _create_card(
            database,
            session_id=session_id,
            card_id="card-drive",
            attachments=[
                {
                    "source": "file",
                    "file_id": "file-1",
                    "name": "Proposal v1.pdf",
                    "size": 1024,
                    "digest": "old-digest",
                }
            ],
        )

        refreshed = refresh_pending_email_attachments(
            database,
            file_id="file-1",
            new_name="Proposal v2.pdf",
            new_size=2048,
            new_digest="new-digest",
            now=200.0,
        )

        assert refreshed == [pending_pub.id, pending_drive.id]
        updated_pub = approval_store.find_card(database, pending_pub.id)
        assert updated_pub is not None
        assert updated_pub.content_revision == pending_pub.content_revision + 1
        assert updated_pub.edited is False
        att = updated_pub.payload["attachments"][0]
        assert att["name"] == "Proposal v2.pdf"
        assert att["size"] == 2048
        assert att["digest"] == "new-digest"
        assert att["drive_state"] == "current"
        assert att["refreshed_at"] == 200.0

        updated_drive = approval_store.find_card(database, pending_drive.id)
        assert updated_drive is not None
        assert updated_drive.content_revision == pending_drive.content_revision + 1


def test_refresh_pending_email_attachments_is_idempotent_and_skips_non_pending() -> None:
    with closing(connect()) as database:
        session_id = _create_session(database)
        pending_same = _create_card(
            database,
            session_id=session_id,
            card_id="card-same",
            attachments=[
                {
                    "source": "published",
                    "published_id": "file-1",
                    "name": "Proposal v2.pdf",
                    "size": 2048,
                    "digest": "new-digest",
                }
            ],
        )
        pending_other = _create_card(
            database,
            session_id=session_id,
            card_id="card-other",
            attachments=[
                {
                    "source": "published",
                    "published_id": "file-other",
                    "name": "Other.pdf",
                    "size": 500,
                    "digest": "other-digest",
                }
            ],
        )
        dismissed_card = _create_card(
            database,
            session_id=session_id,
            card_id="card-dismissed",
            attachments=[
                {
                    "source": "published",
                    "published_id": "file-1",
                    "name": "Proposal v1.pdf",
                    "size": 1024,
                    "digest": "old-digest",
                }
            ],
        )
        approval_store.dismiss(database, dismissed_card.id, now=110.0, by="pressed")
        _create_card(
            database,
            session_id=session_id,
            card_id="card-slack",
            kind="slack.send",
            attachments=[{"source": "published", "published_id": "file-1", "name": "Old.pdf"}],
        )

        refreshed = refresh_pending_email_attachments(
            database,
            file_id="file-1",
            new_name="Proposal v2.pdf",
            new_size=2048,
            new_digest="new-digest",
            now=250.0,
        )

        assert refreshed == []
        still_same = approval_store.find_card(database, pending_same.id)
        assert still_same is not None
        assert still_same.content_revision == pending_same.content_revision
        still_other = approval_store.find_card(database, pending_other.id)
        assert still_other is not None
        assert still_other.content_revision == pending_other.content_revision
        still_dismissed = approval_store.find_card(database, dismissed_card.id)
        assert still_dismissed is not None
        assert still_dismissed.payload["attachments"][0]["name"] == "Proposal v1.pdf"


def test_inbox_cleanup_info_card_validates_on_wire_and_tool() -> None:
    raw_card: Json = {
        "kind": "inbox_cleanup",
        "title": "Clean up promotional mail",
        "account": GMAIL,
        "senders": [
            {
                "address": "deals@store.example",
                "label": "Daily Deals",
                "email_count": 14,
                "category": "Promotions",
            },
            {
                "address": "digest@news.example",
                "email_count": 7,
                "selected": False,
            },
        ],
    }
    parsed = TypeAdapter(InfoCard).validate_python(raw_card)
    assert parsed.kind == "inbox_cleanup"
    assert len(parsed.senders) == 2

    shown = cards_shown({"cards": [raw_card]})
    assert len(shown) == 1
    assert shown[0]["kind"] == "inbox_cleanup"

    result = json.loads(show_info_cards({"cards": [raw_card]}, None))  # pyright: ignore[reportArgumentType] - unused context in show_info_cards
    assert result["shown"] == 1
