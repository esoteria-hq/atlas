"""Email forward: reads message on Gmail and Outlook, prefixes Fwd:, auto-pins attachments up to
2 MB, notes skipped attachments, renders card forwarding metadata, and sends forwarded content."""

import base64
import json
from typing import Any

from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import Mail

type Json = dict[str, Any]

GMAIL = "rowan@example.com"
OUTLOOK = "rowan@contoso.com"


def _propose(
    fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json, *, tool: str = "DraftExternalMessage"
) -> tuple[list[Json], Json]:
    payload = {"platform": "email", **arguments} if tool == "DraftExternalMessage" else arguments
    fake_openai.reply(ToolCall(tool, payload, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Forward this email as asked")
    item = next(
        i
        for i in conversation(fake_openai.requests[-1])
        if i.get("call_id") == "call-1" and i["type"] == "function_call_output"
    )
    return events, json.loads(item["output"])


def _card(events: list[Json]) -> Json:
    return next(e for e in events if e["type"] == "approval.request")["payload"]["card"]


def _approve_and_wait(rpc: Rpc, card: Json) -> list[Json]:
    rpc.call(
        "approval.decide",
        {
            "approval_id": card["id"],
            "decision": "approve",
            "expected_revision": card.get("content_revision", 1),
        },
    )
    updates: list[Json] = []
    while not updates or updates[-1]["status"] in ("pending", "sending"):
        event = rpc.event()
        if event["type"] == "approval.update":
            updates.append(event["payload"]["card"])
    return updates


def test_forward_gmail_auto_pins_under_2mb_skips_oversized_and_sends_forwarded_body(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL, name="Rowan Holland")
    mailbox = fake_google.mailbox(GMAIL)
    mailbox.signatures[GMAIL] = "<div>Rowan Holland</div>"
    mailbox.add(
        Mail(
            "t1",
            sender="Priya Shah <priya@acme.com>",
            subject="Q3 Plan",
            text="Please review the attached deck.",
            html="<p>Please review the <b>attached</b> deck.</p>",
            to="Rowan <rowan@example.com>",
            cc="Sam <sam@acme.com>",
            attachments=[("deck.pdf", 120_000), ("huge-video.mp4", 3 * 1024 * 1024)],
            files={"deck.pdf": b"%PDF-deck", "huge-video.mp4": b"x" * 10},
        )
    )

    events, output = _propose(
        fake_openai,
        rpc,
        {"forward_message_id": "t1-1", "to": ["alex@northwind.io"], "body": "FYI — see below."},
    )

    assert "huge-video.mp4" in output["message"]
    card = _card(events)
    assert card["heading"] == "Forward to alex@northwind.io"
    email = card["body"]["email"]
    assert email["subject"] == "Fwd: Q3 Plan"
    assert email["thread_id"] is None
    assert [f["name"] for f in email["attached"]] == ["deck.pdf"]
    assert email["forwarding"]["sender"] == "Priya Shah <priya@acme.com>"
    assert email["forwarding"]["subject"] == "Q3 Plan"
    assert email["forwarding"]["skipped_attachments"] == ["huge-video.mp4"]

    updates = _approve_and_wait(rpc, card)
    assert updates[-1]["status"] == "sent"
    sent = fake_google.sent(GMAIL)[0]
    assert sent.thread_id is None
    assert sent.message["Subject"] == "Fwd: Q3 Plan"
    plain = sent.body()
    assert "FYI — see below." in plain
    assert "Forwarded message" in plain
    assert "Please review the attached deck." in plain
    html_part = sent.message.get_body(preferencelist=("html",))
    assert html_part is not None
    html_text = html_part.get_content()
    assert "<b>attached</b>" in html_text
    assert "Rowan Holland" in html_text
    attached = [
        (part.get_filename(), part.get_payload(decode=True))
        for part in sent.message.iter_attachments()
    ]
    assert attached == [("deck.pdf", b"%PDF-deck")]


def test_forward_keeps_existing_fwd_prefix_and_allows_empty_body(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    fake_google.mailbox(GMAIL).add(
        Mail("t2", sender="Priya <priya@acme.com>", subject="FW: Renewal", text="Signed copy.")
    )

    events, _ = _propose(
        fake_openai, rpc, {"forward_message_id": "t2-1", "to": ["alex@northwind.io"]}
    )

    email = _card(events)["body"]["email"]
    assert email["subject"] == "FW: Renewal"
    assert email["body"] == ""


def test_forward_outlook_message_sends_forwarded_html_and_attachments(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK, name="Rowan")
    fake_microsoft.mailbox(OUTLOOK).add(
        OutlookMail(
            "m-fwd",
            "conv-9",
            "Priya <priya@acme.com>",
            "Invoice #42",
            "Total is $5,000.",
            to=[OUTLOOK],
            files={"invoice.pdf": b"%PDF-inv"},
        )
    )

    events, _ = _propose(
        fake_openai,
        rpc,
        {"forward_message_id": "m-fwd", "to": ["finance@northwind.io"], "body": "For payment."},
    )

    card = _card(events)
    assert card["body"]["email"]["subject"] == "Fwd: Invoice #42"
    assert [f["name"] for f in card["body"]["email"]["attached"]] == ["invoice.pdf"]

    updates = _approve_and_wait(rpc, card)
    assert updates[-1]["status"] == "sent"
    sent = fake_microsoft.mailbox(OUTLOOK).sent[0]
    assert sent.reply_to is None
    assert sent.body["subject"] == "Fwd: Invoice #42"
    assert "Forwarded message" in sent.body["body"]["content"]
    assert "Total is $5,000." in sent.body["body"]["content"]
    assert len(sent.attachments) == 1
    assert sent.attachments[0]["name"] == "invoice.pdf"
    assert base64.b64decode(sent.attachments[0]["contentBytes"]) == b"%PDF-inv"


def test_forward_validation_refuses_conflicts_missing_to_and_ambiguous_account(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    connect_google(rpc, browser, fake_google, "rowan.personal@example.com")
    fake_google.mailbox(GMAIL).add(Mail("t1", "Priya <priya@acme.com>", "Hello", "Body"))

    _, conflict = _propose(
        fake_openai,
        rpc,
        {
            "account": GMAIL,
            "thread_id": "t1",
            "forward_message_id": "t1-1",
            "to": ["alex@acme.com"],
            "body": "Hi",
        },
    )
    assert "error" in conflict and "not both" in conflict["error"]

    _, reply_all_conflict = _propose(
        fake_openai,
        rpc,
        {
            "account": GMAIL,
            "forward_message_id": "t1-1",
            "reply_all": True,
            "to": ["alex@acme.com"],
            "body": "Hi",
        },
    )
    assert "error" in reply_all_conflict and "reply_all" in reply_all_conflict["error"]

    _, missing_to = _propose(
        fake_openai,
        rpc,
        {"account": GMAIL, "forward_message_id": "t1-1", "body": "Hi"},
    )
    assert "error" in missing_to and "to" in missing_to["error"].lower()

    _, ambiguous = _propose(
        fake_openai,
        rpc,
        {"forward_message_id": "t1-1", "to": ["alex@acme.com"], "body": "Hi"},
    )
    assert "error" in ambiguous
    assert "account" in ambiguous["error"].lower()
