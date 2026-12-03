"""Mail as real senders make it, read through Gmail and Outlook the way a reply card shows it: each
message's preview a clean line of what it newly says, the earlier mail it quotes found and folded
(a forward kept whole), the pictures it carries inside itself told apart from its files."""

import httpx
import pytest

from atlas.integrations import gmail, outlook
from atlas.integrations.mail_quoted import new_html, new_text, own_words, preview
from atlas.integrations.mail_text import html_to_text
from atlas.integrations.mail_types import MailMessage
from tests.fakes import email_corpus
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.google_data import Mail

REP = "rowan@example.com"  # allow-word: rep
PROVIDERS = ["gmail", "outlook"]


async def read(provider: str, name: str) -> MailMessage:
    """The sample `name` as the engine reads it from `provider`."""
    raw = email_corpus.raw(name)
    if provider == "gmail":
        google = FakeGoogle()
        tokens = google.signed_in(REP)
        google.mailbox(REP).add(Mail.from_raw("t1", raw))
        async with httpx.AsyncClient(transport=google) as http:
            return (await gmail.read_thread(http, tokens.access_token, "t1")).messages[0]
    microsoft = FakeMicrosoft()
    tokens = microsoft.signed_in(REP)
    microsoft.mailbox(REP).add(OutlookMail.from_raw("m1", "c1", raw))
    async with httpx.AsyncClient(transport=microsoft) as http:
        return (await outlook.read_thread(http, tokens.access_token, "c1")).messages[0]


def newly(message: MailMessage) -> str:
    """What the message newly says, as words."""
    return html_to_text(new_html(message.html)[0]) if message.html else new_text(message.text)[0]


@pytest.mark.anyio
@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("name", email_corpus.names())
async def test_every_preview_is_a_clean_line_of_words(provider: str, name: str) -> None:
    line = preview(await read(provider, name), 160)

    assert line and len(line) <= 160
    assert "\n" not in line
    for left_out in ("http", "www.", "mailto:", "‌", "͏", "*|", "View this email"):
        assert left_out not in line, (name, line)
    # Not the mail it quotes, nor the signature under "-- ", nor a phone's sign-off.
    for left_out in (" wrote:", "VP Operations", "Sent from my iPhone"):
        assert left_out not in line, (name, line)


@pytest.mark.anyio
@pytest.mark.parametrize("provider", PROVIDERS)
async def test_promotions_preview_their_words_not_their_tracking(provider: str) -> None:
    mailchimp = preview(await read(provider, "promo-mailchimp"), 160)
    hubspot = preview(await read(provider, "promo-hubspot"), 160)

    assert mailchimp.startswith("Save 40% on every pass.")
    assert "Early-bird" in mailchimp
    assert hubspot.startswith("Five plays our best customers run before year end.")


@pytest.mark.anyio
@pytest.mark.parametrize("provider", PROVIDERS)
async def test_each_reply_in_a_back_and_forth_is_only_what_it_newly_says(provider: str) -> None:
    first = newly(await read(provider, "gmail-thread-1"))
    for n in range(2, 7):
        message = await read(provider, f"gmail-thread-{n}")
        folded = new_html(message.html)[1] if message.html else new_text(message.text)[1]
        assert folded, n
        # The first message's words are only in its own, not quoted under each answer.
        assert "Our security team would like" not in newly(message), n
    assert "Our security team would like" in first


@pytest.mark.anyio
@pytest.mark.parametrize("provider", PROVIDERS)
async def test_the_mail_an_outlook_reply_or_an_iphone_reply_quotes_folds_away(
    provider: str,
) -> None:
    outlook_reply = await read(provider, "outlook-reply-logo-disclaimer")
    iphone = await read(provider, "iphone-reply")

    assert "Procurement has signed off" in newly(outlook_reply)
    assert "From:" not in newly(outlook_reply)
    assert newly(iphone).startswith("Looks good. Send it")
    assert "wrote:" not in newly(iphone)


@pytest.mark.anyio
@pytest.mark.parametrize("provider", PROVIDERS)
async def test_a_forward_is_the_message_and_stays_whole(provider: str) -> None:
    forward = await read(provider, "forwarded")

    assert not (new_html(forward.html)[1] if forward.html else new_text(forward.text)[1])
    assert "Rosa Diaz" in newly(forward)


@pytest.mark.anyio
@pytest.mark.parametrize("provider", PROVIDERS)
async def test_a_senders_own_words_leave_out_what_they_quote_and_what_they_forward(
    provider: str,
) -> None:
    forward = own_words(await read(provider, "forwarded"))
    reply = own_words(await read(provider, "gmail-thread-2"))
    outlook_reply = own_words(await read(provider, "outlook-reply-logo-disclaimer"))

    assert "FYI - see below from Wingtip" in forward
    assert "40 seats" not in forward and "Rosa" not in forward
    assert reply and "Our security team would like" not in reply
    assert "Procurement has signed off" in outlook_reply and "From:" not in outlook_reply


@pytest.mark.anyio
@pytest.mark.parametrize("provider", PROVIDERS)
async def test_a_signature_logo_is_a_picture_inside_not_a_file(provider: str) -> None:
    reply = await read(provider, "outlook-reply-logo-disclaimer")
    photo = await read(provider, "apple-mail-inline-photo")

    assert [a.name for a in reply.attachments] == ["Acme Vendor Onboarding Form 2026.pdf"]
    assert [p.content_id for p in reply.inside] == ["image001.png@01DB3D2A.5E8F1C40"]
    # A photo attached inline but never shown by the HTML is a file the rep should see.
    assert [a.name for a in photo.attachments] == ["IMG_0412.jpeg"]
    assert photo.inside == []


@pytest.mark.anyio
async def test_an_outlook_message_reads_as_its_sender_made_it_with_its_links() -> None:
    newsletter = await read("outlook", "newsletter-links")

    assert newsletter.html
    # The words the model reads keep each link's address.
    assert "https://" in newsletter.text


@pytest.mark.anyio
@pytest.mark.parametrize("provider", PROVIDERS)
async def test_german_and_emoji_read_as_written(provider: str) -> None:
    message = await read(provider, "non-english-emoji")

    assert "vielen Dank für das Gespräch gestern! 🎉" in preview(message, 160)
