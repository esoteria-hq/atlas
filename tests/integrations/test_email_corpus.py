"""The sample emails (`tests.fakes.email_corpus`) parse, and each reads through Gmail and Outlook
as the engine reads mail: from its sender, with its words or its HTML, its files downloadable,
and as the model reads it (`mail_evidence.whole`), plain JSON however it looks."""

import email
import email.policy
import json
from datetime import UTC, datetime

import httpx
import pytest

from atlas import mail_evidence
from atlas.integrations import gmail, outlook
from tests.fakes import email_corpus
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.google_data import Mail

USER = "vivek@esoteria.ai"
# Who sent each sample.
SENDERS = {
    "apple-mail-inline-photo": "lena.fischer@acme.com",
    "calendar-invite": "priya@acme.com",
    "calendar-invite-updated": "akash@northwind.io",
    "forwarded": "priya@acme.com",
    "gmail-thread-1": "priya@acme.com",
    "gmail-thread-2": USER,
    "gmail-thread-3": "priya@acme.com",
    "gmail-thread-4": USER,
    "gmail-thread-5": "priya@acme.com",
    "gmail-thread-6": "priya@acme.com",
    "html-only": "billing@contoso.example",
    "iphone-reply": "marcus@northwind.io",
    "newsletter-links": "salesnotes@substack.com",
    "non-english-emoji": "juergen.mueller@fabrikam.de",
    "outlook-reply-logo-disclaimer": "raj.mehta@acme.com",
    "plain-text-only": "tbecker@globex.com",
    "promo-hubspot": "hello@northwind.io",
    "promo-mailchimp": "events@saastr.example",
    "signature-remote-logo": "elena@contoso.example",
}
THREAD = [f"gmail-thread-{n}" for n in range(1, 7)]
NOW = datetime(2026, 11, 10, 9, 6, tzinfo=UTC)


def test_every_sample_is_a_whole_email_and_named_here() -> None:
    assert email_corpus.names() == sorted(SENDERS)
    for name in email_corpus.names():
        message = email.message_from_bytes(email_corpus.raw(name), policy=email.policy.default)
        assert not [defect for part in message.walk() for defect in part.defects], name
        assert SENDERS[name] in str(message["From"]), name
        assert message.get_body(preferencelist=("html", "plain")) is not None, name


@pytest.mark.anyio
@pytest.mark.parametrize("name", sorted(SENDERS))
async def test_each_sample_reads_through_gmail(name: str) -> None:
    google = FakeGoogle()
    tokens = google.signed_in(USER)
    sent = SENDERS[name] == USER
    google.mailbox(USER).add(
        Mail.from_raw("t1", email_corpus.raw(name), labels=("SENT",) if sent else ())
    )
    async with httpx.AsyncClient(transport=google) as http:
        thread = await gmail.read_thread(http, tokens.access_token, "t1")
        [message] = thread.messages
        assert SENDERS[name] in message.sender
        model_reads = json.dumps(mail_evidence.whole(thread, account=USER, zone=None, now=NOW))
        assert message.message_id in model_reads
        assert message.text or message.html
        for attached in message.attachments:
            data = await gmail.attachment(
                http, tokens.access_token, message.message_id, attached.attachment_id
            )
            assert len(data) == attached.size > 0


@pytest.mark.anyio
async def test_the_back_and_forth_reads_as_one_gmail_thread_oldest_first() -> None:
    google = FakeGoogle()
    tokens = google.signed_in(USER)
    for name in THREAD:
        sent = SENDERS[name] == USER
        google.mailbox(USER).add(
            Mail.from_raw("t1", email_corpus.raw(name), labels=("SENT",) if sent else ())
        )
    async with httpx.AsyncClient(transport=google) as http:
        thread = await gmail.read_thread(http, tokens.access_token, "t1")
    assert all(SENDERS[name] in m.sender for name, m in zip(THREAD, thread.messages, strict=True))
    assert thread.subject == "Acme pilot: security review"
    assert "gmail_quote" in thread.messages[-1].html


@pytest.mark.anyio
@pytest.mark.parametrize("name", sorted(SENDERS))
async def test_each_sample_reads_through_outlook(name: str) -> None:
    microsoft = FakeMicrosoft()
    tokens = microsoft.signed_in(USER)
    microsoft.mailbox(USER).add(OutlookMail.from_raw("m1", "c1", email_corpus.raw(name)))
    async with httpx.AsyncClient(transport=microsoft) as http:
        thread = await outlook.read_thread(http, tokens.access_token, "c1")
        [message] = thread.messages
        assert SENDERS[name] in message.sender
        model_reads = json.dumps(mail_evidence.whole(thread, account=USER, zone=None, now=NOW))
        assert message.message_id in model_reads
        assert message.text
        for attached in message.attachments:
            data = await outlook.attachment(
                http, tokens.access_token, message.message_id, attached.attachment_id
            )
            assert len(data) == attached.size > 0
