"""Permanent campaign bounces keep an address out of one-off emails too: SendEmail, SaveEmailDraft,
DraftExternalMessage(platform="email"), and approving, editing, or carrying out an existing email
card all refuse bounced recipients."""

import asyncio
import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.approvals import approvals
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations.providers import Providers
from atlas.store import approvals as cards
from atlas.store import campaign_bounces
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")


def _mark_bounced(*addresses: str) -> None:
    with closing(connect()) as database:
        database.execute("PRAGMA foreign_keys=OFF")
        for idx, address in enumerate(addresses, start=1):
            database.execute(
                "INSERT OR IGNORE INTO campaign_bounced_addresses VALUES (?, ?, ?)",
                (address.casefold(), f"bounce-event-{idx}", float(idx)),
            )
        database.commit()


def _run(fake_openai: FakeOpenAI, rpc: Rpc, tool: str, arguments: Json) -> tuple[Json, list[Json]]:
    fake_openai.reply(ToolCall(tool, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Send that email")
    output = next(
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item.get("call_id") == "call-1" and item["type"] == "function_call_output"
    )
    return json.loads(output), events


def _card(events: list[Json]) -> Json:
    return next(e for e in events if e["type"] == "approval.request")["payload"]["card"]


def test_bounced_among_parses_display_names_lists_and_deduplicates_case_insensitively() -> None:
    _mark_bounced("priya@acme.com", "dan@acme.com")

    with closing(connect()) as database:
        found = campaign_bounces.bounced_among(
            database,
            [
                "Priya Shah <PRIYA@ACME.COM>",
                "alex@acme.com; Dan Okafor <dan@acme.com>, priya@acme.com",
            ],
        )

    assert found == ["priya@acme.com", "dan@acme.com"]
    assert "priya@acme.com, dan@acme.com" in campaign_bounces.refusal(found)
    assert "these addresses" in campaign_bounces.refusal(found)
    assert "this address" in campaign_bounces.refusal(["priya@acme.com"])


def test_send_email_refuses_bounced_recipient_with_display_name_and_mixed_case(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _mark_bounced("priya@acme.com")

    result, events = _run(
        fake_openai,
        rpc,
        "SendEmail",
        {
            "to": ["Priya Shah <PRIYA@ACME.COM>"],
            "subject": "Follow-up",
            "body": "Hi Priya,\n\nChecking in.",
        },
    )

    assert result == {"error": campaign_bounces.refusal(["priya@acme.com"])}
    assert "approval.request" not in [e["type"] for e in events]
    assert fake_google.sent(ACCOUNT) == []


def test_send_email_refuses_bounced_recipient_in_cc_or_bcc(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _mark_bounced("dan@acme.com", "mia@acme.com")

    cc_result, cc_events = _run(
        fake_openai,
        rpc,
        "SendEmail",
        {
            "to": ["alex@acme.com"],
            "cc": ["Dan <DAN@acme.com>"],
            "subject": "Contract",
            "body": "Hi Alex,\n\nLooping in Dan.",
        },
    )
    bcc_result, bcc_events = _run(
        fake_openai,
        rpc,
        "SendEmail",
        {
            "to": ["alex@acme.com"],
            "bcc": ["other@acme.com; Mia <mia@acme.com>"],
            "subject": "Contract",
            "body": "Hi Alex,\n\nSending this over.",
        },
    )

    assert cc_result == {"error": campaign_bounces.refusal(["dan@acme.com"])}
    assert bcc_result == {"error": campaign_bounces.refusal(["mia@acme.com"])}
    assert "approval.request" not in [e["type"] for e in cc_events]
    assert "approval.request" not in [e["type"] for e in bcc_events]
    assert fake_google.sent(ACCOUNT) == []


def test_save_email_draft_refuses_bounced_recipient_without_saving_in_mailbox(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _mark_bounced("priya@acme.com")

    result, _ = _run(
        fake_openai,
        rpc,
        "SaveEmailDraft",
        {
            "to": ["Priya <priya@acme.com>"],
            "subject": "Contract",
            "body": "Hi Priya,\n\nDrafting this now.",
        },
    )

    assert result == {"error": campaign_bounces.refusal(["priya@acme.com"])}
    assert fake_google.drafts(ACCOUNT) == []


def test_draft_external_message_email_refuses_bounced_recipient_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _mark_bounced("priya@acme.com")

    result, events = _run(
        fake_openai,
        rpc,
        "DraftExternalMessage",
        {
            "platform": "email",
            "to": ["priya@acme.com"],
            "subject": "Contract",
            "body": "Hi Priya,\n\nThursday works.",
        },
    )

    assert result == {"error": campaign_bounces.refusal(["priya@acme.com"])}
    assert "approval.request" not in [e["type"] for e in events]
    assert fake_google.sent(ACCOUNT) == []


def test_approving_existing_email_card_after_bounce_is_refused_and_sends_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _, events = _run(
        fake_openai,
        rpc,
        "DraftExternalMessage",
        {
            "platform": "email",
            "to": ["priya@acme.com"],
            "subject": "Contract",
            "body": "Hi Priya,\n\nThursday works.",
        },
    )
    card = _card(events)
    _mark_bounced("priya@acme.com")

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "approval.decide",
            {
                "approval_id": card["id"],
                "decision": "approve",
                "expected_revision": card.get("content_revision", 1),
            },
        )

    assert "priya@acme.com" in str(refused.value)
    assert "bounced permanently" in str(refused.value)
    assert fake_google.sent(ACCOUNT) == []


def test_editing_email_card_to_add_bounced_recipient_on_approve_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _, events = _run(
        fake_openai,
        rpc,
        "DraftExternalMessage",
        {
            "platform": "email",
            "to": ["alex@acme.com"],
            "subject": "Contract",
            "body": "Hi Alex,\n\nThursday works.",
        },
    )
    card = _card(events)
    _mark_bounced("dan@acme.com")

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "approval.decide",
            {
                "approval_id": card["id"],
                "decision": "approve",
                "expected_revision": card.get("content_revision", 1),
                "edits": {"cc": ["Dan <DAN@acme.com>"]},
            },
        )

    assert "dan@acme.com" in str(refused.value)
    assert "bounced permanently" in str(refused.value)
    assert fake_google.sent(ACCOUNT) == []


def test_executing_already_approved_email_card_after_bounce_fails_without_sending(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _, events = _run(
        fake_openai,
        rpc,
        "DraftExternalMessage",
        {
            "platform": "email",
            "to": ["priya@acme.com"],
            "subject": "Contract",
            "body": "Hi Priya,\n\nThursday works.",
        },
    )
    card_id = _card(events)["id"]

    with closing(connect()) as database:
        approved = approvals.approve(database, card_id, {}, now=10.0)
        database.execute("PRAGMA foreign_keys=OFF")
        database.execute(
            "INSERT OR IGNORE INTO campaign_bounced_addresses VALUES (?, ?, ?)",
            ("priya@acme.com", "bounce-after-approve", 11.0),
        )
        database.commit()
        using = Using(database, Providers(), clock=lambda: datetime.fromtimestamp(12.0, UTC))
        done = asyncio.run(approvals.execute(approved, using, Devices(database)))
        stored = cards.find_card(database, card_id)

    assert done.status == "failed"
    assert done.problem == campaign_bounces.refusal(["priya@acme.com"])
    assert stored is not None and stored.status == "failed"
    assert fake_google.sent(ACCOUNT) == []


def test_non_bounced_recipient_still_proposes_card_when_another_address_bounced(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _mark_bounced("priya@acme.com")

    result, events = _run(
        fake_openai,
        rpc,
        "DraftExternalMessage",
        {
            "platform": "email",
            "to": ["alex@acme.com"],
            "subject": "Contract",
            "body": "Hi Alex,\n\nThursday works.",
        },
    )

    assert "approval_id" in result
    assert _card(events)["status"] == "pending"
