"""From account and verified Gmail Send-As alias picker: verified sendAs filtering, drafting from
an alias, switching alias or account on approve/save_draft, and permission/reply guards."""

import json
from contextlib import closing
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.integrations import gmail
from atlas.store import permission_levels
from atlas.store.db import connect
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import Mail

type Json = dict[str, Any]

GMAIL = "rowan@example.com"
ALIAS = "sales@example.com"
PENDING_ALIAS = "unverified@example.com"
OUTLOOK = "rowan@contoso.com"


def _propose(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> tuple[list[Json], Json]:
    fake_openai.reply(
        ToolCall("DraftExternalMessage", {"platform": "email", **arguments}, call_id="call-1")
    )
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Draft this email")
    item = next(
        i
        for i in conversation(fake_openai.requests[-1])
        if i.get("call_id") == "call-1" and i["type"] == "function_call_output"
    )
    return events, json.loads(item["output"])


def _card(events: list[Json]) -> Json:
    return next(e for e in events if e["type"] == "approval.request")["payload"]["card"]


def _decide(rpc: Rpc, card: Json, decision: str, edits: Json | None = None) -> Json:
    params: Json = {
        "approval_id": card["id"],
        "decision": decision,
        "expected_revision": card.get("content_revision", 1),
    }
    if edits is not None:
        params["edits"] = edits
    return rpc.call("approval.decide", params)["card"]


def _wait_settled(rpc: Rpc) -> list[Json]:
    updates: list[Json] = []
    while not updates or updates[-1]["status"] in ("pending", "sending"):
        event = rpc.event()
        if event["type"] == "approval.update":
            updates.append(event["payload"]["card"])
    return updates


@pytest.mark.anyio
async def test_gmail_send_as_options_keeps_only_primary_and_accepted_primary_first() -> None:
    google = FakeGoogle()
    tokens = google.signed_in(GMAIL)
    mailbox = google.mailbox(GMAIL)
    mailbox.send_as = [ALIAS, PENDING_ALIAS]
    mailbox.send_as_display_names = {GMAIL: "Rowan Holland", ALIAS: "Sales Team"}
    mailbox.send_as_statuses = {ALIAS: "accepted", PENDING_ALIAS: "pending"}
    mailbox.signatures = {GMAIL: "<div>Rowan</div>", ALIAS: "<div>Sales</div>"}

    async with httpx.AsyncClient(transport=google) as http:
        options = await gmail.send_as_options(http, tokens.access_token)

    assert [opt.email for opt in options] == [GMAIL, ALIAS]
    assert options[0].is_primary is True
    assert options[0].display_name == "Rowan Holland"
    assert options[1].display_name == "Sales Team"
    assert options[1].signature == "<div>Sales</div>"


def test_drafting_directly_from_verified_alias_uses_alias_name_and_signature_and_refuses_unverified(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL, name="Rowan Holland")
    mailbox = fake_google.mailbox(GMAIL)
    mailbox.send_as = [ALIAS, PENDING_ALIAS]
    mailbox.send_as_display_names = {ALIAS: "Sales Team"}
    mailbox.send_as_statuses = {ALIAS: "accepted", PENDING_ALIAS: "pending"}
    mailbox.signatures = {GMAIL: "<div>Rowan</div>", ALIAS: "<div>Sales Team Sig</div>"}

    _, refused = _propose(
        fake_openai,
        rpc,
        {"to": ["priya@acme.com"], "subject": "Hi", "body": "Hello", "from": PENDING_ALIAS},
    )
    assert "error" in refused

    events, _ = _propose(
        fake_openai,
        rpc,
        {"to": ["priya@acme.com"], "subject": "Quote", "body": "Here you go.", "from": ALIAS},
    )
    card = _card(events)
    email = card["body"]["email"]
    assert email["from_address"] == ALIAS
    assert [opt["address"] for opt in email["from_options"]] == [GMAIL, ALIAS]
    assert "Sales Team Sig" in email["signature"]

    _decide(rpc, card, "approve")
    updates = _wait_settled(rpc)
    assert updates[-1]["status"] == "sent"
    sent = fake_google.sent(GMAIL)[0]
    assert sent.message["From"] == f"Sales Team <{ALIAS}>"
    assert "Sales Team Sig" in sent.body()


def test_editing_from_address_to_alias_sends_from_alias_and_refuses_unknown(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL, name="Rowan Holland")
    mailbox = fake_google.mailbox(GMAIL)
    mailbox.send_as = [ALIAS]
    mailbox.send_as_display_names = {ALIAS: "Sales Desk"}
    mailbox.signatures = {GMAIL: "<div>Rowan</div>", ALIAS: "<div>Sales Desk Sig</div>"}

    events, _ = _propose(
        fake_openai,
        rpc,
        {"to": ["priya@acme.com"], "subject": "Follow-up", "body": "Checking in."},
    )
    card = _card(events)

    with pytest.raises(RpcError):
        _decide(rpc, card, "approve", edits={"from_address": "spoofed@evil.com"})

    _decide(rpc, card, "approve", edits={"from_address": ALIAS})
    updates = _wait_settled(rpc)
    assert updates[-1]["status"] == "sent"
    sent = fake_google.sent(GMAIL)[0]
    assert sent.message["From"] == f"Sales Desk <{ALIAS}>"
    assert "Sales Desk Sig" in sent.body()


def test_switching_from_account_on_new_email_sends_and_saves_draft_through_target_account(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL, name="Rowan Gmail")
    outlook_conn_id = connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK, name="Rowan Outlook")

    events, _ = _propose(
        fake_openai,
        rpc,
        {"account": GMAIL, "to": ["priya@acme.com"], "subject": "Hello", "body": "Switching."},
    )
    card = _card(events)
    options = card["body"]["email"]["from_options"]
    assert [opt["address"] for opt in options] == [GMAIL, OUTLOOK]

    _decide(rpc, card, "approve", edits={"from_address": OUTLOOK})
    updates = _wait_settled(rpc)
    assert updates[-1]["status"] == "sent"
    assert updates[-1]["account"] == OUTLOOK
    assert len(fake_google.sent(GMAIL)) == 0
    assert len(fake_microsoft.mailbox(OUTLOOK).sent) == 1

    # Save to drafts on another new email switched to Outlook
    events2, _ = _propose(
        fake_openai,
        rpc,
        {"account": GMAIL, "to": ["sam@acme.com"], "subject": "Draft switch", "body": "Draft."},
    )
    card2 = _card(events2)
    saved = _decide(rpc, card2, "save_draft", edits={"from_address": OUTLOOK})
    assert saved["account"] == OUTLOOK
    assert len(fake_microsoft.mailbox(OUTLOOK).saved) == 1
    assert len(fake_google.drafts(GMAIL)) == 0

    # When SendEmail is switched off on the target account, switching to it is refused
    with closing(connect()) as db:
        permission_levels.set_permission(db, outlook_conn_id, "SendEmail", enabled=False, now=1.0)
    events3, _ = _propose(
        fake_openai,
        rpc,
        {"account": GMAIL, "to": ["alex@acme.com"], "subject": "Blocked", "body": "Nope."},
    )
    card3 = _card(events3)
    with pytest.raises(RpcError):
        _decide(rpc, card3, "approve", edits={"from_address": OUTLOOK})


def test_reply_and_forward_only_allow_same_account_aliases_not_other_accounts(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL, name="Rowan Gmail")
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK, name="Rowan Outlook")
    mailbox = fake_google.mailbox(GMAIL)
    mailbox.send_as = [ALIAS]
    mailbox.add(Mail("t1", "Priya <priya@acme.com>", "Pilot", "Checking in."))

    reply_events, _ = _propose(
        fake_openai,
        rpc,
        {"account": GMAIL, "thread_id": "t1", "body": "Replying."},
    )
    reply_card = _card(reply_events)
    assert [opt["address"] for opt in reply_card["body"]["email"]["from_options"]] == [GMAIL, ALIAS]
    with pytest.raises(RpcError):
        _decide(rpc, reply_card, "approve", edits={"from_address": OUTLOOK})

    fwd_events, _ = _propose(
        fake_openai,
        rpc,
        {
            "account": GMAIL,
            "forward_message_id": "t1-1",
            "to": ["alex@acme.com"],
            "body": "FYI.",
        },
    )
    fwd_card = _card(fwd_events)
    assert [opt["address"] for opt in fwd_card["body"]["email"]["from_options"]] == [GMAIL, ALIAS]
    with pytest.raises(RpcError):
        _decide(rpc, fwd_card, "approve", edits={"from_address": OUTLOOK})
