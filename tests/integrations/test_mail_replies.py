"""Whom a reply answers, read through Gmail and Outlook: the newest message's sender, or that
message's recipients when the user sent it, the user told apart by their exact address (jordan@
acme.com is not dan@acme.com)."""

from email.utils import getaddresses

import httpx
import pytest

from atlas.integrations import gmail, outlook
from atlas.integrations.mail_types import ReplyTo
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.google_data import Mail

DAN = "dan@acme.com"
PROVIDERS = ["gmail", "outlook"]


async def reply_after(provider: str, sender: str, to: str) -> ReplyTo:
    """How Dan answers a thread whose newest message `sender` sent to `to`."""
    if provider == "gmail":
        google = FakeGoogle()
        tokens = google.signed_in(DAN)
        google.mailbox(DAN).add(Mail("t1", sender, "Pilot", "Signed?", to=to))
        async with httpx.AsyncClient(transport=google) as http:
            return await gmail.reply_to(http, tokens.access_token, "t1", account=DAN)
    microsoft = FakeMicrosoft()
    tokens = microsoft.signed_in(DAN)
    microsoft.mailbox(DAN).add(OutlookMail("m1", "c1", sender, "Pilot", "Signed?", to=[to]))
    async with httpx.AsyncClient(transport=microsoft) as http:
        return await outlook.reply_to(http, tokens.access_token, "c1", account=DAN)


def addressed(reply: ReplyTo) -> list[str]:
    """The addresses the reply goes to."""
    return [address.lower() for _, address in getaddresses([reply.to])]


@pytest.mark.anyio
@pytest.mark.parametrize("provider", PROVIDERS)
async def test_a_reply_to_someone_whose_address_holds_the_users_goes_to_them(
    provider: str,
) -> None:
    reply = await reply_after(provider, "Jordan Smith <jordan@acme.com>", f"Dan <{DAN}>")

    assert addressed(reply) == ["jordan@acme.com"]


async def reply_after_note(provider: str, note_to: str) -> ReplyTo:
    """How Dan answers a thread where Taylor (via Luma, its Reply-To Taylor's own address) wrote,
    then Dan wrote a note to `note_to` ("" for nobody it names: a Bcc to himself)."""
    luma = "Taylor Kim via Luma <noreply@luma.com>"
    if provider == "gmail":
        google = FakeGoogle()
        tokens = google.signed_in(DAN)
        mailbox = google.mailbox(DAN)
        mailbox.add(Mail("t1", luma, "Run", "Wednesday?", headers={"Reply-To": TAYLOR}, received=1))
        mailbox.add(Mail("t1", f"Dan <{DAN}>", "Re: Run", "noted", to=note_to, received=2))
        async with httpx.AsyncClient(transport=google) as http:
            return await gmail.reply_to(http, tokens.access_token, "t1", account=DAN)
    microsoft = FakeMicrosoft()
    tokens = microsoft.signed_in(DAN)
    mailbox = microsoft.mailbox(DAN)
    # Outlook's message keeps no Reply-To Atlas reads: its sender is who wrote.
    mailbox.add(
        OutlookMail("m1", "c1", TAYLOR, "Run", "Wednesday?", received="2026-10-09T13:30:00Z")
    )
    mailbox.add(
        OutlookMail(
            "m2",
            "c1",
            f"Dan <{DAN}>",
            "Re: Run",
            "noted",
            to=[note_to] if note_to else [],
            received="2026-10-09T14:30:00Z",
            folder="sentitems",
        )
    )
    async with httpx.AsyncClient(transport=microsoft) as http:
        return await outlook.reply_to(http, tokens.access_token, "c1", account=DAN)


TAYLOR = "Taylor Kim <taylor@monk.com>"


@pytest.mark.anyio
@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("note_to", ["", f"Dan <{DAN}>"])
async def test_a_reply_after_the_users_note_to_nobody_else_answers_who_wrote_before(
    provider: str, note_to: str
) -> None:
    reply = await reply_after_note(provider, note_to)

    assert addressed(reply) == ["taylor@monk.com"]


@pytest.mark.anyio
@pytest.mark.parametrize("provider", PROVIDERS)
async def test_a_reply_after_the_users_own_message_goes_to_whom_it_went_to(provider: str) -> None:
    reply = await reply_after(provider, "Dan Brown <DAN@Acme.com>", "Priya <priya@northwind.io>")

    assert addressed(reply) == ["priya@northwind.io"]
