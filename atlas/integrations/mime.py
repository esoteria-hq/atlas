"""An email as the bytes a mail API sends: its words as HTML and as plain text, threading
headers when it is a reply, attachments, and the approval card stamp when a card sends it."""

from collections.abc import Sequence
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formataddr

from atlas.integrations.email_format import to_html, to_plain

# The header an email a card sends carries its card stamp in. Gmail may give a sent email a
# Message-ID of its own but keeps this header, so it is what finds the email then. Recipients
# and spam filters see it, so its name and value (a random id) say nothing about the user or
# how the email was sent
# (docs/adr/2026-10-26-a-card-stamps-what-it-sends-and-atlas-looks-before-asking.md).
STAMP_HEADER = "X-Ref"


def message_id(stamp: str, sender: str) -> str:
    """The Message-ID of the email the card `stamp` sends from `sender`: the same on every try, so
    the email can be looked for by it."""
    return f"<{stamp}@{sender.rpartition('@')[2] or 'mail.invalid'}>"


def email_bytes(
    *,
    sender_name: str,
    sender: str,
    to: Sequence[str],
    cc: Sequence[str] = (),
    bcc: Sequence[str] = (),
    subject: str,
    body: str,
    in_reply_to: str | None = None,
    references: str | None = None,
    attachments: Sequence[tuple[str, str, bytes]] = (),
    signature: str = "",
    footer: str = "",
    stamp: str | None = None,
) -> bytes:
    """The RFC 5322 message, with each attachment as (name, MIME type, bytes), the rep's
    signature (HTML) under the body and a campaign footer after it. Bcc is in it for the API to
    deliver and strip, as Gmail does. With `stamp` (the card's id) its Message-ID is made from the
    stamp (`message_id`) and it carries the stamp as STAMP_HEADER too, which survives a mail service
    that gives the email a Message-ID of its own."""
    message = EmailMessage()
    message["From"] = formataddr((sender_name, sender)) if sender_name else sender
    message["To"] = ", ".join(to)
    if cc:
        message["Cc"] = ", ".join(cc)
    if bcc:
        message["Bcc"] = ", ".join(bcc)
    message["Subject"] = subject
    if stamp:
        message["Message-ID"] = message_id(stamp, sender)
        message[STAMP_HEADER] = stamp
    if in_reply_to:
        message["In-Reply-To"] = in_reply_to
        message["References"] = references or in_reply_to
    # As the card shows it: HTML where its marks show, and the plain words beside for a mail app
    # that shows no HTML.
    message.set_content(to_plain(body, signature, footer))
    message.add_alternative(to_html(body, signature, footer), subtype="html")
    for name, mime_type, content in attachments:
        main, _, sub = mime_type.partition("/")
        message.add_attachment(
            content, maintype=main or "application", subtype=sub or "octet-stream", filename=name
        )
    return message.as_bytes(policy=SMTP)
