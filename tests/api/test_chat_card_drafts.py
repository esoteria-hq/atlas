"""No double drafts: an email waiting on its card is never also saved to the mailbox's Drafts;
the card's Save to Drafts puts it there."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.connections import mail
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.integrations.mail_types import DraftInMail, Outgoing
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.fakes import google_drafts
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation

type Json = dict[str, Any]

ACCOUNT = "sam@acmecloud.com"
TO_PRIYA = {"to": ["priya@northwind.io"], "subject": "Q1 pricing", "body": "Thursday?"}


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Sam Patel")


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(
        next(
            item["output"]
            for request in fake_openai.requests
            for item in conversation(request)
            if item.get("call_id") == call_id and item["type"] == "function_call_output"
        )
    )


def test_an_email_waiting_on_its_card_is_never_also_saved_to_drafts(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_openai.reply(ToolCall("email_send", TO_PRIYA, call_id="call-1"))
    fake_openai.reply(ToolCall("SaveEmailDraft", TO_PRIYA, call_id="call-2"))
    fake_openai.reply("Here's the email.")
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Draft Priya the Q1 pricing.")

    refused = _output(fake_openai, "call-2")
    assert "waits on its card" in refused["error"]
    assert fake_google.drafts(ACCOUNT) == []


@pytest.mark.parametrize("edits", [{}, {"subject": "Updated pricing", "body": "Friday?"}])
def test_save_to_drafts_on_the_card_puts_it_in_the_mailbox_and_settles_the_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, edits: Json
) -> None:
    fake_openai.reply(ToolCall("email_send", TO_PRIYA, call_id="call-1"))
    fake_openai.reply("Here's the email.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft Priya the Q1 pricing.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    assert card["body"]["email"]["mailbox"] == "Gmail"

    saved = rpc.call(
        "approval.decide", {"approval_id": card["id"], "decision": "save_draft", "edits": edits}
    )

    [draft] = fake_google.drafts(ACCOUNT)
    assert "Atlas" in google_drafts.label_names(fake_google.mailbox(ACCOUNT))[0]
    assert draft.message["To"] == "priya@northwind.io"
    assert draft.message["Subject"] == edits.get("subject", "Q1 pricing")
    bodies: list[str] = []
    for part in draft.message.walk():
        payload = part.get_payload(decode=True)
        if isinstance(payload, bytes):
            bodies.append(payload.decode())
    assert edits.get("body", "Thursday?") in "\n".join(bodies)
    assert saved["card"]["status"] == "dismissed"
    assert saved["card"]["lifecycle"]["problem"] == "Saved to your Gmail Drafts."
    assert fake_google.sent(ACCOUNT) == []


def test_a_draft_saved_to_outlook_says_outlook(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    outlook = "sam@northwind.onmicrosoft.com"
    connect_microsoft(rpc, browser, fake_microsoft, outlook)
    fake_openai.reply(ToolCall("email_send", {**TO_PRIYA, "account": outlook}, call_id="call-1"))
    fake_openai.reply("Here's the email.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft Priya the Q1 pricing from my Outlook.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    assert card["body"]["email"]["mailbox"] == "Outlook"

    saved = rpc.call("approval.decide", {"approval_id": card["id"], "decision": "save_draft"})

    assert [draft.body["subject"] for draft in fake_microsoft.mailbox(outlook).saved] == [
        "Q1 pricing"
    ]
    assert saved["card"]["lifecycle"]["problem"] == "Saved to your Outlook Drafts."
    assert saved["card"]["outcome"]["state"] == "saved"
    assert saved["card"]["outcome"]["reason"] == {"kind": "saved_to_drafts", "mailbox": "Outlook"}
    assert saved["card"]["outcome"]["detail"] == "In your Outlook Drafts."


def test_a_restart_during_a_mailbox_save_keeps_it_unknown_without_sending(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_openai.reply(ToolCall("email_send", TO_PRIYA, call_id="call-1"))
    fake_openai.reply("Here's the email.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft Priya the Q1 pricing.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    hold, save = Hold(), mail.save_draft

    async def held_save(
        reach: Reach, email: Outgoing, *, replacing: DraftInMail | None = None
    ) -> DraftInMail:
        await hold.reach()
        return await save(reach, email, replacing=replacing)

    monkeypatch.setattr(mail, "save_draft", held_save)
    pending = rpc.send("approval.decide", {"approval_id": card["id"], "decision": "save_draft"})
    hold.wait_reached()
    try:
        second = create_app(openai=fake_openai.client(), learn_your_voice=False, run_briefs=False)
        with rep_client(second) as client, client.websocket_connect("/ws") as socket:
            other = Rpc(socket)
            [unknown] = [
                c
                for c in other.call("approval.list", {"include_recent": True})["cards"]
                if c["id"] == card["id"]
            ]
            assert unknown["status"] == "unknown"
            assert "Check your mailbox's Drafts" in unknown["lifecycle"]["problem"]
            with pytest.raises(RpcError):
                other.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    finally:
        hold.release()
        result = rpc.answer(pending)
    assert result["card"]["status"] == "unknown"
    assert len(fake_google.drafts(ACCOUNT)) == 1
    assert fake_google.sent(ACCOUNT) == []


@pytest.mark.parametrize("uncertain", [False, True])
def test_a_refused_save_can_be_retried_but_an_uncertain_save_cannot(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    monkeypatch: pytest.MonkeyPatch,
    uncertain: bool,
) -> None:
    fake_openai.reply(ToolCall("email_send", TO_PRIYA, call_id="call-1"))
    fake_openai.reply("Here's the email.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft Priya the Q1 pricing.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    save = mail.save_draft

    async def refused_save(
        reach: Reach, email: Outgoing, *, replacing: DraftInMail | None = None
    ) -> DraftInMail:
        if uncertain:
            await save(reach, email, replacing=replacing)
        raise ProviderError("failed", "Mailbox refused", uncertain=uncertain)

    monkeypatch.setattr(mail, "save_draft", refused_save)
    result = rpc.call("approval.decide", {"approval_id": card["id"], "decision": "save_draft"})
    assert result["card"]["status"] == ("unknown" if uncertain else "pending")
    monkeypatch.setattr(mail, "save_draft", save)
    if uncertain:
        assert "Check your mailbox's Drafts" in result["card"]["lifecycle"]["problem"]
        with pytest.raises(RpcError):
            rpc.call("approval.decide", {"approval_id": card["id"], "decision": "save_draft"})
        with pytest.raises(RpcError):
            rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    else:
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "save_draft"})
    assert len(fake_google.drafts(ACCOUNT)) == 1
    assert fake_google.sent(ACCOUNT) == []


@pytest.mark.parametrize("decision", ["save_draft", "approve", "dismiss"])
def test_saving_to_drafts_claims_the_card_before_the_mailbox_answers(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    client: TestClient,
    fake_google: FakeGoogle,
    monkeypatch: pytest.MonkeyPatch,
    decision: str,
) -> None:
    fake_openai.reply(ToolCall("email_send", TO_PRIYA, call_id="call-1"))
    fake_openai.reply("Here's the email.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft Priya the Q1 pricing.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    hold, save = Hold(), mail.save_draft

    async def held_save(
        reach: Reach, email: Outgoing, *, replacing: DraftInMail | None = None
    ) -> DraftInMail:
        await hold.reach()
        return await save(reach, email, replacing=replacing)

    monkeypatch.setattr(mail, "save_draft", held_save)
    pending = rpc.send("approval.decide", {"approval_id": card["id"], "decision": "save_draft"})
    hold.wait_reached()
    try:
        with client.websocket_connect("/ws") as socket:
            other = Rpc(socket)
            [saving] = [
                c
                for c in other.call("approval.list", {"include_recent": True})["cards"]
                if c["id"] == card["id"]
            ]
            assert saving["status"] == "sending"
            with pytest.raises(RpcError):
                other.call("approval.decide", {"approval_id": card["id"], "decision": decision})
    finally:
        hold.release()
        saved = rpc.answer(pending)
    assert saved["card"]["status"] == "dismissed"
    assert len(fake_google.drafts(ACCOUNT)) == 1
    assert fake_google.sent(ACCOUNT) == []


def test_gmail_drafts_reuse_existing_atlas_label_cache_it_and_recover_if_deleted(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    mailbox = fake_google.mailbox(ACCOUNT)
    mailbox.label_names_by_id["Label_existing"] = "atlas"

    def save_via_tool(subject: str, call_id: str) -> None:
        fake_openai.reply(
            ToolCall("SaveEmailDraft", {**TO_PRIYA, "subject": subject}, call_id=call_id)
        )
        fake_openai.reply("Saved.")
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, f"Save a draft about {subject}")

    save_via_tool("First note", "call-1")
    assert google_drafts.label_names(mailbox) == [{"DRAFT", "atlas"}]
    assert list(mailbox.label_names_by_id.items()) == [("Label_existing", "atlas")]
    label_calls_after_first = [r for r in fake_google.requests if r.url.path.endswith("/labels")]
    assert [r.method for r in label_calls_after_first] == ["GET"]

    save_via_tool("Second note", "call-2")
    assert google_drafts.label_names(mailbox) == [{"DRAFT", "atlas"}, {"DRAFT", "atlas"}]
    assert [r for r in fake_google.requests if r.url.path.endswith("/labels")] == (
        label_calls_after_first
    )

    del mailbox.label_names_by_id["Label_existing"]
    save_via_tool("Third note", "call-3")
    assert "Atlas" in google_drafts.label_names(mailbox)[2]
    assert any(name == "Atlas" for name in mailbox.label_names_by_id.values())


def test_bringing_back_a_saved_card_and_saving_again_updates_the_same_draft(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_openai.reply(ToolCall("email_send", TO_PRIYA, call_id="call-1"))
    fake_openai.reply("Here's the email.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft Priya the Q1 pricing.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "save_draft"})
    [first_id] = fake_google.mailbox(ACCOUNT).draft_ids

    rpc.call("trail.bring_back", {"card": "approval", "id": card["id"]})
    saved_again = rpc.call(
        "approval.decide",
        {
            "approval_id": card["id"],
            "decision": "save_draft",
            "edits": {"subject": "Updated pricing", "body": "Friday?"},
        },
    )

    assert saved_again["card"]["status"] == "dismissed"
    assert fake_google.mailbox(ACCOUNT).draft_ids == [first_id]
    [draft] = fake_google.drafts(ACCOUNT)
    assert draft.message["Subject"] == "Updated pricing"
    assert "Friday?" in draft.body()
    assert google_drafts.label_names(fake_google.mailbox(ACCOUNT)) == [{"DRAFT", "Atlas"}]


def test_saving_a_brought_back_card_after_the_user_edited_gmail_draft_leaves_the_users_draft(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_openai.reply(ToolCall("email_send", TO_PRIYA, call_id="call-1"))
    fake_openai.reply("Here's the email.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft Priya the Q1 pricing.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "save_draft"})
    [draft_id] = fake_google.mailbox(ACCOUNT).draft_ids
    fake_google.reword_draft(ACCOUNT, draft_id, "My own wording.")

    rpc.call("trail.bring_back", {"card": "approval", "id": card["id"]})
    resaved = rpc.call(
        "approval.decide",
        {"approval_id": card["id"], "decision": "save_draft", "edits": {"body": "Friday?"}},
    )

    assert resaved["card"]["status"] == "pending"
    assert "changed" in resaved["card"]["lifecycle"]["problem"]
    [draft] = fake_google.drafts(ACCOUNT)
    assert draft.body() == "My own wording.\n"


def test_card_save_and_save_email_draft_update_the_same_thread_draft_in_place(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    from tests.fakes.google_data import Mail

    fake_google.mailbox(ACCOUNT).add(
        Mail("t9", "Priya <priya@northwind.io>", "Q1 pricing", text="Can we meet?")
    )
    fake_openai.reply(
        ToolCall("SaveEmailDraft", {"thread_id": "t9", "body": "Tuesday?"}, call_id="call-1")
    )
    fake_openai.reply("Saved.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Save a reply to Priya.")
    [draft_id] = fake_google.mailbox(ACCOUNT).draft_ids

    fake_openai.reply(
        ToolCall("email_send", {"thread_id": "t9", "body": "Wednesday?"}, call_id="call-2")
    )
    fake_openai.reply("Drafted.")
    events = rpc.submit(session, "Draft a new reply to Priya.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "save_draft"})

    assert fake_google.mailbox(ACCOUNT).draft_ids == [draft_id]
    [draft] = fake_google.drafts(ACCOUNT)
    assert "Wednesday?" in draft.body()

    fake_openai.reply(
        ToolCall("SaveEmailDraft", {"thread_id": "t9", "body": "Thursday?"}, call_id="call-3")
    )
    fake_openai.reply("Updated.")
    rpc.submit(session, "Update the draft to Thursday.")

    assert fake_google.mailbox(ACCOUNT).draft_ids == [draft_id]
    [draft] = fake_google.drafts(ACCOUNT)
    assert "Thursday?" in draft.body()
    assert google_drafts.label_names(fake_google.mailbox(ACCOUNT)) == [{"DRAFT", "Atlas"}]


def test_bringing_back_a_saved_card_and_discarding_it_reads_dismissed_not_saved(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_openai.reply(ToolCall("email_send", TO_PRIYA, call_id="call-1"))
    fake_openai.reply("Here's the email.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft Priya the Q1 pricing.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "save_draft"})
    rpc.call("trail.bring_back", {"card": "approval", "id": card["id"]})
    discarded = rpc.call("approval.decide", {"approval_id": card["id"], "decision": "dismiss"})

    assert discarded["card"]["status"] == "dismissed"
    assert discarded["card"]["outcome"]["state"] == "dismissed"
    assert discarded["card"]["outcome"]["reason"] is None


def test_a_restart_during_a_send_of_a_brought_back_saved_card_does_not_claim_nothing_was_sent(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_openai.reply(ToolCall("email_send", TO_PRIYA, call_id="call-1"))
    fake_openai.reply("Here's the email.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft Priya the Q1 pricing.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "save_draft"})
    rpc.call("trail.bring_back", {"card": "approval", "id": card["id"]})

    hold, send = Hold(), mail.send

    async def held_send(reach: Reach, email: Outgoing) -> str:
        await hold.reach()
        return await send(reach, email)

    monkeypatch.setattr(mail, "send", held_send)
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    hold.wait_reached()
    try:
        second = create_app(openai=fake_openai.client(), learn_your_voice=False, run_briefs=False)
        with rep_client(second) as client, client.websocket_connect("/ws") as socket:
            other = Rpc(socket)
            [unknown] = [
                c
                for c in other.call("approval.list", {"include_recent": True})["cards"]
                if c["id"] == card["id"]
            ]
            assert unknown["status"] == "unknown"
            assert "Nothing was sent." not in (unknown["lifecycle"]["problem"] or "")
            assert unknown["outcome"]["state"] == "cant_tell"
            assert unknown["outcome"]["reason"] is None
    finally:
        hold.release()


def test_bringing_back_a_thread_card_after_save_email_draft_updated_it_saves_without_conflict(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    from tests.fakes.google_data import Mail

    fake_google.mailbox(ACCOUNT).add(
        Mail("t11", "Priya <priya@northwind.io>", "Q1 pricing", text="Can we meet?")
    )
    fake_openai.reply(
        ToolCall("email_send", {"thread_id": "t11", "body": "Tuesday?"}, call_id="call-1")
    )
    fake_openai.reply("Drafted.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft a reply to Priya.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "save_draft"})
    [draft_id] = fake_google.mailbox(ACCOUNT).draft_ids

    fake_openai.reply(
        ToolCall("SaveEmailDraft", {"thread_id": "t11", "body": "Wednesday?"}, call_id="call-2")
    )
    fake_openai.reply("Updated.")
    rpc.submit(session, "Update the draft to Wednesday.")
    assert fake_google.mailbox(ACCOUNT).draft_ids == [draft_id]

    rpc.call("trail.bring_back", {"card": "approval", "id": card["id"]})
    resaved = rpc.call(
        "approval.decide",
        {"approval_id": card["id"], "decision": "save_draft", "edits": {"body": "Thursday?"}},
    )

    assert resaved["card"]["status"] == "dismissed"
    assert fake_google.mailbox(ACCOUNT).draft_ids == [draft_id]
    [draft] = fake_google.drafts(ACCOUNT)
    assert "Thursday?" in draft.body()


def test_bringing_back_a_new_email_card_after_save_email_draft_updated_it_saves_without_conflict(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_openai.reply(ToolCall("email_send", TO_PRIYA, call_id="call-1"))
    fake_openai.reply("Drafted.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft Priya the Q1 pricing.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "save_draft"})
    [draft_id] = fake_google.mailbox(ACCOUNT).draft_ids

    fake_openai.reply(
        ToolCall("SaveEmailDraft", {**TO_PRIYA, "body": "Wednesday?"}, call_id="call-2")
    )
    fake_openai.reply("Updated.")
    rpc.submit(session, "Update the draft to Wednesday.")
    assert fake_google.mailbox(ACCOUNT).draft_ids == [draft_id]

    rpc.call("trail.bring_back", {"card": "approval", "id": card["id"]})
    resaved = rpc.call(
        "approval.decide",
        {
            "approval_id": card["id"],
            "decision": "save_draft",
            "edits": {"subject": "Updated pricing", "body": "Friday?"},
        },
    )

    assert resaved["card"]["status"] == "dismissed"
    assert fake_google.mailbox(ACCOUNT).draft_ids == [draft_id]
    [draft] = fake_google.drafts(ACCOUNT)
    assert draft.message["Subject"] == "Updated pricing"
    assert "Friday?" in draft.body()
