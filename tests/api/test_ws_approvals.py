"""Requested email sends preserve exact payloads, account identity and uncertain outcomes."""

import json
import re
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store.approvals import find_card
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.fakes import email_corpus
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import Mail
from tests.left_out_pages import left_out, person
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"
TO_PRIYA = {"to": ["priya@acme.com"], "subject": "Contract", "body": "Hi Priya,\n\nThursday works."}


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")


def propose(
    fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json, *, tool: str = "email_send"
) -> tuple[str, list[Json]]:
    """A chat run in which the model calls `tool` once; the session and the run's events."""
    fake_openai.reply(ToolCall(tool, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(
        session_id, "Send Priya this requested email: " + json.dumps(arguments)
    )


def card_of(events: list[Json]) -> Json:
    return next(e for e in events if e["type"] == "approval.request")["payload"]["card"]


def tool_output(fake_openai: FakeOpenAI) -> Json:
    item = next(
        item
        for item in conversation(fake_openai.requests[1])
        if item.get("call_id") == "call-1" and item["type"] == "function_call_output"
    )
    return json.loads(item["output"])


def decide(rpc: Rpc, card: Json, decision: str, edits: Json | None = None) -> Json:
    params: Json = {
        "approval_id": card["id"],
        "decision": decision,
        "expected_revision": card.get("content_revision", 1),
    }
    if edits is not None:
        params["edits"] = edits
    return rpc.call("approval.decide", params)["card"]


def updates_until_settled(rpc: Rpc) -> list[Json]:
    """The approval.update events up to the one with a final status: one Atlas is still checking
    (whether a stamped send went) isn't final yet."""
    updates: list[Json] = []
    while (
        not updates
        or updates[-1]["status"] in ("pending", "sending")
        or updates[-1].get("checking")
    ):
        event = rpc.event()
        if event["type"] == "approval.update":
            updates.append(event["payload"]["card"])
    return updates


def test_requested_send_uses_exact_recipients_headers_and_words(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _, events = propose(fake_openai, rpc, {**TO_PRIYA, "cc": ["raj@acme.com"]})
    assert fake_google.sent(ACCOUNT) == []
    decide(rpc, card_of(events), "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.message["From"] == "Rowan Holland <rowan@example.com>"
    assert (sent.message["To"], sent.message["Cc"], sent.message["Subject"]) == (
        "priya@acme.com",
        "raj@acme.com",
        "Contract",
    )
    assert sent.body() == "Hi Priya,\n\nThursday works.\n"
    assert sent.thread_id is None
    assert "approval_id" in tool_output(fake_openai)
    assert rpc.call("approval.list")["cards"] == []


def test_reply_uses_the_selected_account_and_original_thread(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan.k@example.com")
    fake_google.mailbox("rowan.k@example.com").add(
        Mail("t9", "Priya Rao <priya@acme.com>", "Contract", text="Signed?")
    )
    _, events = propose(
        fake_openai,
        rpc,
        {"account": "rowan.k@example.com", "thread_id": "t9", "body": "Yes, signed."},
    )
    decide(rpc, card_of(events), "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [sent] = fake_google.sent("rowan.k@example.com")
    assert sent.thread_id == "t9"
    assert sent.message["To"] == "Priya Rao <priya@acme.com>"
    assert sent.message["Subject"] == "Re: Contract"
    assert sent.message["In-Reply-To"] == "<t9-1@mail.example>"
    assert sent.message["References"] == "<t9-1@mail.example>"
    assert fake_google.sent(ACCOUNT) == []


def test_a_reply_answers_the_newest_email_received_not_the_reps_draft_after_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    # Gmail's thread holds the rep's unsent draft as its newest message, labelled DRAFT.
    fake_google.mailbox(ACCOUNT).add(
        Mail("t9", "Priya Rao <priya@acme.com>", "Contract", text="Signed?"),
        Mail("t9", "Rowan <rowan@example.com>", "Re: Contract", to="", labels=("DRAFT",)),
    )
    _, events = propose(fake_openai, rpc, {"thread_id": "t9", "body": "Yes, signed."})
    from tests.api.action_decisions import commit

    commit(fake_openai, rpc, events)
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.message["To"] == "Priya Rao <priya@acme.com>"
    assert sent.message["In-Reply-To"] == "<t9-1@mail.example>"
    assert sent.message["References"] == "<t9-1@mail.example>"


def test_a_reply_cards_thread_lists_the_reps_unsent_draft_as_a_draft(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.mailbox(ACCOUNT).add(
        Mail("t9", "Priya Rao <priya@acme.com>", "Contract", text="Signed?"),
        Mail("t9", "Rowan <rowan@example.com>", "Re: Contract", to="", labels=("DRAFT",)),
    )
    _, events = propose(fake_openai, rpc, {"thread_id": "t9", "body": "Yes, signed."})
    listed = rpc.call("approval.thread", {"approval_id": card_of(events)["id"]})["messages"]
    assert [(m["mine"], m["draft"]) for m in listed] == [(False, False), (True, True)]


def test_a_follow_up_card_shows_the_reps_last_email_sent_not_their_unsent_draft(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.mailbox(ACCOUNT).add(
        Mail(
            "t9",
            "Rowan <rowan@example.com>",
            "Contract",
            to="Priya Rao <priya@acme.com>",
            text="Did the contract reach you?",
            labels=("SENT",),
        ),
        Mail("t9", "Rowan <rowan@example.com>", "Re: Contract", text="Half-wri", labels=("DRAFT",)),
    )

    _, events = propose(fake_openai, rpc, {"thread_id": "t9", "body": "Just checking in."})

    answered = card_of(events)["email"]["replying_to"]
    assert answered["preview"] == "Did the contract reach you?"


def test_the_email_a_reply_answers_is_dated_on_the_users_clock(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    from atlas import config

    # The draft's tool result shows the model this card, whose time it wrote as "07:41 UTC" to a
    # user in Kolkata on 2026-11-03.
    config.save_rep_timezone("Asia/Kolkata")
    fake_google.mailbox(ACCOUNT).add(
        Mail(
            "t9",
            "buyer@acme.com",
            "ACME-17",
            text="Approved.",
            date="Tue, 03 Nov 2026 07:41:46 +0000",
        )
    )

    _, events = propose(fake_openai, rpc, {"thread_id": "t9", "body": "Thank you."})

    assert card_of(events)["email"]["replying_to"]["date"] == "2026-11-03T13:11:46+05:30"


def test_disconnected_account_cannot_send(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, connected: str
) -> None:
    rpc.call("connection.remove", {"connection_id": connected})
    propose(fake_openai, rpc, TO_PRIYA)
    # No mailbox: the draft asks to connect one (Google or Microsoft here), and nothing is sent.
    assert "can connect" in tool_output(fake_openai)["message"]
    assert fake_google.sent(ACCOUNT) == []


def test_provider_refusal_is_reported_without_success(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.refuse_gmail(ACCOUNT, 403)
    _, events = propose(fake_openai, rpc, TO_PRIYA)
    decide(rpc, card_of(events), "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "failed"
    assert fake_google.sent(ACCOUNT) == []


def test_gmail_failing_on_its_own_side_may_have_sent_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.refuse_gmail(ACCOUNT, 500)
    _, events = propose(fake_openai, rpc, TO_PRIYA)
    decide(rpc, card_of(events), "approve")
    settled = updates_until_settled(rpc)[-1]
    # A 5xx came after Gmail took it: it may have gone, so the card says where to check.
    assert (settled["status"], settled["problem"]) == (
        "unknown",
        "Atlas can't tell whether it went: check your Sent folder.",
    )


def test_a_card_whose_sending_breaks_ends_unknown_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def breaks(*_args: object) -> None:
        raise RuntimeError("a bug in Atlas")

    monkeypatch.setattr("atlas.approvals.approvals.execute", breaks)
    _, events = propose(fake_openai, rpc, TO_PRIYA)
    decide(rpc, card_of(events), "approve")
    database, deadline = connect(), time.monotonic() + HANG_GUARD
    while (found := find_card(database, card_of(events)["id"])) and found.status == "sending":
        assert time.monotonic() < deadline, "the card stayed sending"
        time.sleep(0.02)
    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["problem"]) == (
        "unknown",
        "Atlas can't tell whether it went: check your Sent folder.",
    )


def test_draft_saves_without_sending(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    propose(fake_openai, rpc, TO_PRIYA, tool="SaveEmailDraft")
    [draft] = fake_google.drafts(ACCOUNT)
    assert (draft.message["To"], draft.message["Subject"]) == ("priya@acme.com", "Contract")
    assert fake_google.sent(ACCOUNT) == []
    # What Atlas did keeps it (live 2026-10-20 a saved draft left no record).
    [record] = rpc.call("trail.list", {"words": "draft", "limit": 5})["records"]
    assert record["text"] == "Saved a draft to priya@acme.com: Contract"
    # Something Atlas wrote for the rep: never folded away as housekeeping.
    assert record["kind"] == "made"


def test_two_accounts_require_a_reply_account(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan.k@example.com")
    fake_google.mailbox("rowan.k@example.com").add(Mail("t9", "Priya <priya@acme.com>", "Contract"))
    propose(fake_openai, rpc, {"thread_id": "t9", "body": "Yes."})
    assert tool_output(fake_openai)["error"].startswith("Say which account.")
    assert fake_google.sent(ACCOUNT) == []
    assert fake_google.sent("rowan.k@example.com") == []


def test_sent_action_receipt_is_in_task_history(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session, events = propose(fake_openai, rpc, TO_PRIYA)
    from tests.api.action_decisions import commit

    done = commit(fake_openai, rpc, events)
    # The turn that drafted it; Send then woke Atlas in a turn of its own.
    task = next(
        t
        for t in rpc.call("task.list", {"session_id": session})["tasks"]
        if t["instruction"].startswith("Send Priya")
    )
    assert task["status"] == "completed"
    assert task["steps"][0]["status"] == "completed"
    assert done["status"] == "sent"
    assert done["result_id"]
    assert len(fake_google.sent(ACCOUNT)) == 1


def test_someone_left_out_after_the_card_was_made_is_never_sent_to(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    person("Priya Shah", "priya@acme.com")
    _, events = propose(fake_openai, rpc, {**TO_PRIYA, "to": ["Priya <priya@acme.com>"]})
    left_out("priya@acme.com", by="them", why="Please stop emailing me")

    with pytest.raises(RpcError) as refused:
        decide(rpc, card_of(events), "approve")

    assert refused.value.message == (
        "Atlas leaves Priya Shah (priya@acme.com) out of every draft: they asked not to be"
        " written to (Please stop emailing me)."
    )
    assert fake_google.sent(ACCOUNT) == []


def test_unknown_historical_card_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("approval.decide", {"approval_id": "nope", "decision": "approve"})
    assert refused.value.message == "No approval card 'nope'."


PROMO = (
    "<p>Early-bird tickets end <b>Friday</b>.</p>"
    '<img src="https://cdn.saastr.example/banner.png" alt="banner">'
    '<img src="https://10.0.0.7/inside.png">'
    "<script>track()</script>"
)


def test_a_reply_card_shows_the_email_it_answers_and_opens_it_whole(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64

    import httpx

    from atlas.approvals import email_original
    from atlas.integrations.public_address import PublicOnly

    fake_google.mailbox(ACCOUNT).add(
        Mail("t9", "SaaStr <events@saastr.example>", "SaaStr Annual 2027", html=PROMO)
    )
    _, events = propose(fake_openai, rpc, {"thread_id": "t9", "body": "Is the group rate on?"})
    card = card_of(events)
    answered = card["email"]["replying_to"]
    assert answered["sender"] == "SaaStr <events@saastr.example>"
    assert answered["subject"] == "SaaStr Annual 2027"
    assert answered["preview"].startswith("Early-bird tickets end Friday")

    # Whole, its pictures left out until asked, and nothing of it runs.
    whole = rpc.call("approval.original", {"approval_id": card["id"]})
    assert "Early-bird tickets end <b>Friday</b>" in whole["page"]
    assert "<script>" not in whole["page"]
    assert whole["pictures_left_out"] == 2

    banner = b"\x89PNG banner"
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(200, content=banner, headers={"content-type": "image/png"})

    async def public(_host: str, _port: int) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(
        email_original,
        "picture_transport",
        lambda: PublicOnly(httpx.MockTransport(answer), look_up=public),
    )
    shown = rpc.call("approval.original", {"approval_id": card["id"], "pictures": True})
    assert f"data:image/png;base64,{base64.b64encode(banner).decode()}" in shown["page"]
    # An address inside a private network is never fetched.
    assert asked == ["https://cdn.saastr.example/banner.png"]
    assert shown["pictures_left_out"] == 1


def test_a_reply_card_reads_its_whole_thread_each_message_without_what_it_quotes(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    box = fake_google.mailbox(ACCOUNT)
    for n in range(1, 7):
        sent = ("SENT",) if n in (2, 4) else ()
        box.add(Mail.from_raw("t1", email_corpus.raw(f"gmail-thread-{n}"), labels=sent))
    _, events = propose(fake_openai, rpc, {"thread_id": "t1", "body": "Raj is welcome."})
    card = card_of(events)
    answered = card["email"]["replying_to"]
    assert answered["messages"] == 6
    assert answered["preview"].startswith("One more thing: can Raj join on Thursday?")
    assert "Priya Shah" not in answered["preview"]

    listed = rpc.call("approval.thread", {"approval_id": card["id"]})["messages"]
    assert [m["mine"] for m in listed] == [False, True, False, True, False, False]
    assert listed[0]["preview"].startswith("Hi Rowan, Our security team")

    # The newest answers the first, which it quotes under it: folded away until asked.
    newest = rpc.call("approval.original", {"approval_id": card["id"]})
    assert "can Raj join" in newest["page"]
    assert "Our security team" not in newest["page"]
    assert newest["has_quoted"] is True
    whole = rpc.call("approval.original", {"approval_id": card["id"], "quoted": True})
    assert "Our security team" in whole["page"]
    first = rpc.call(
        "approval.original", {"approval_id": card["id"], "message_id": listed[0]["message_id"]}
    )
    assert "Our security team" in first["page"]
    assert first["has_quoted"] is False


def test_their_email_shows_its_logo_and_its_links_open_in_the_browser(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.mailbox(ACCOUNT).add(
        Mail.from_raw("t2", email_corpus.raw("outlook-reply-logo-disclaimer"))
    )
    _, events = propose(fake_openai, rpc, {"thread_id": "t2", "body": "Form signed."})
    card = card_of(events)

    shown = rpc.call("approval.original", {"approval_id": card["id"]})
    page = shown["page"]
    # The signature's logo comes with the email: in the page from the start, as data.
    assert "cid:" not in page
    assert "data:image/png;base64," in page
    assert shown["pictures_left_out"] == 0
    links = re.findall(r"<a\b[^>]*>", page, re.IGNORECASE)
    assert links and all('target="_blank"' in link for link in links)
    assert "Procurement has signed off" in page and "From:" not in page


def test_an_email_atlas_writes_goes_with_the_reps_own_signature(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.mailbox(ACCOUNT).signatures[ACCOUNT] = (
        '<div dir="ltr">Rowan Holland<br>Founder, Esoteria<br>'
        '<img src="https://esoteria.ai/logo.png" alt="Esoteria"></div>'
    )
    _, events = propose(fake_openai, rpc, {**TO_PRIYA, "body": "Hi Priya,\n\nBest,\nRowan"})
    card = card_of(events)
    assert card["email"]["signature"] == "Rowan Holland\nFounder, Esoteria"

    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.body().endswith("Best,\nRowan\n\n-- \nRowan Holland\nFounder, Esoteria\n")
    html = sent.message.get_body(preferencelist=("html",))
    assert html is not None
    assert '<img src="https://esoteria.ai/logo.png" alt="Esoteria">' in html.get_content()


def test_a_card_leads_with_the_heading_atlas_wrote_of_what_it_does_and_why(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _, events = propose(
        fake_openai,
        rpc,
        {
            **TO_PRIYA,
            "body": "Hi Priya,\n\nThe $30,000 pilot is ready to sign.",
            "heading": "**Send Priya the $30k pilot to sign**.",
        },
    )
    card = card_of(events)

    assert card["heading"] == "Send Priya the $30k pilot to sign"
    # The heading is the card's, never the email's.
    assert "heading" not in json.dumps(card["email"])
    stored = rpc.call("session.history", {"session_id": card["session_id"]})
    assert "Send Priya the $30k pilot to sign" in json.dumps(stored)


def test_a_heading_with_a_figure_written_nowhere_gives_way_to_what_the_card_does(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_openai.reply(
        ToolCall("email_send", {**TO_PRIYA, "heading": "Close the $90k Acme deal"}, call_id="c1")
    )
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Tell Priya Thursday works for the contract.")

    assert card_of(events)["heading"] == "Email priya@acme.com"


def test_a_reply_without_a_heading_says_whom_it_answers(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.mailbox(ACCOUNT).add(Mail("t3", "Priya Shah <priya@acme.com>", "Pilot", text="Hi"))
    _, events = propose(fake_openai, rpc, {"thread_id": "t3", "body": "Thursday works."})

    card = card_of(events)
    assert card["heading"] == "Reply to Priya Shah"
    assert card["email"]["replying_to"]["mine"] is False


def test_a_follow_up_on_the_users_own_email_names_whom_it_goes_to(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    # The user sent Priya a quote and she never answered: the thread's only email is their own.
    fake_google.mailbox(ACCOUNT).add(
        Mail(
            "t4",
            ACCOUNT,
            "Acme renewal quote",
            text="Here is the quote.",
            to="Priya Shah <priya@acme.com>",
            labels=("SENT",),
        )
    )
    _, events = propose(
        fake_openai,
        rpc,
        {"thread_id": "t4", "to": ["Priya Shah <priya@acme.com>"], "body": "Any thoughts?"},
    )
    card = card_of(events)

    assert card["email"]["replying_to"]["sender"] == ACCOUNT
    # The card says it follows up on the user's own email, not that it replies to them (ESO-287).
    assert card["email"]["replying_to"]["mine"] is True
    assert card["heading"] == card["row_title"] == "Reply to Priya Shah"


def test_the_account_a_card_acts_from_is_named_only_when_the_rep_has_more_than_one(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    _, events = propose(fake_openai, rpc, TO_PRIYA)
    assert card_of(events)["acts_from"] is None

    connect_google(rpc, browser, fake_google, "rowan.k@example.com")
    listed = rpc.call("approval.list", {})["cards"]
    assert [c["acts_from"] for c in listed] == [ACCOUNT]


def test_an_email_cards_attachment_shows_its_size_and_opens(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    import base64

    fake_google.mailbox(ACCOUNT).add(
        Mail(
            "t9",
            "Priya Rao <priya@acme.com>",
            "Pricing",
            text="Here.",
            attachments=[("pricing.pdf", 12)],
            files={"pricing.pdf": b"%PDF pricing"},
        )
    )
    attachment = {"message_id": "t9-1", "attachment_id": "att-pricing.pdf"}
    _, events = propose(
        fake_openai,
        rpc,
        {
            "to": ["raj@acme.com"],
            "subject": "Pricing",
            "body": "Here.",
            "attachments": [attachment],
        },
    )
    card = card_of(events)
    assert card["email"]["attached"] == [{"name": "pricing.pdf", "size": 12, "source": "email"}]
    read = rpc.call("approval.card_file", {"approval_id": card["id"], "index": 0})
    assert base64.b64decode(read["data"]) == b"%PDF pricing" and read["eof"] is True


def test_an_email_sent_after_the_reps_edits_keeps_how_atlas_wrote_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, events = propose(fake_openai, rpc, TO_PRIYA)
    card = card_of(events)
    decide(rpc, card, "approve", {"body": "Shorter."})
    sent = updates_until_settled(rpc)[-1]
    assert sent["edited"] is True
    assert sent["email"]["body"] == "Shorter."
    assert sent["email_before"]["body"] == TO_PRIYA["body"]


def test_a_card_says_when_the_users_yes_sent_it_on_its_way(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, events = propose(fake_openai, rpc, TO_PRIYA)
    waiting = card_of(events)
    assert waiting["decided_at"] is None

    approved = decide(rpc, waiting, "approve")
    sent = updates_until_settled(rpc)[-1]

    assert sent["status"] == "sent"
    assert sent["decided_at"] == approved["decided_at"] is not None
