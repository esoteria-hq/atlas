"""Mail threads as the model reads them, whole or as bounded evidence, each of the user's unsent
drafts saying so, each message with its sender check (`sender_check`), each time on the user's
clock and an invitation's event read from its calendar part (`mail_times`); a fingerprint of a
complete source conversation, and a quote as a message says it."""

import hashlib
import json
import re
from dataclasses import asdict
from datetime import datetime, tzinfo
from email.utils import parseaddr

from atlas import mail_times
from atlas.integrations import mail_authentication
from atlas.integrations.mail_types import UNSENT_DRAFT, MailMessage, MailThread


def fingerprint(thread: MailThread) -> str:
    value = [
        [
            m.message_id,
            m.sender,
            m.to,
            m.cc,
            m.date,
            m.text,
            [(a.attachment_id, a.name, a.size) for a in m.attachments],
        ]
        for m in thread.messages
    ]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def words_in(quote: str, text: str) -> str:
    """The quote as `text` says it, its spacing and line breaks as the message has them; "" when
    the message doesn't say it (an empty quote says nothing)."""
    words = quote.split()
    if not words:
        return ""
    if quote in text:
        return quote
    found = re.search(r"\s+".join(re.escape(word) for word in words), text)
    return found.group(0) if found else ""


def sender_check(message: MailMessage, account: str) -> str:
    """Whether the receiving mail server confirmed who sent `message`, read in `account`'s
    mailbox, in the words the model reads (`mail_authentication.verdict`)."""
    domain = parseaddr(message.sender)[1].rpartition("@")[2].lower()
    match mail_authentication.verdict(message.authentication, message.sender, own=account):
        case "passed":
            return f"passed: the receiving mail server confirmed {domain} sent it"
        case "failed":
            return (
                f"failed: the receiving mail server could not confirm {domain} sent it, so its "
                "sender may be forged"
            )
        case "unchecked":
            return (
                f"missing: no receiving mail server checked who sent it, so {domain} is unconfirmed"
            )
        case "own":
            return "the user's own mail"


def whole(
    thread: MailThread, *, account: str, zone: tzinfo | None, now: datetime
) -> dict[str, object]:
    """Every field of the thread and its messages but how each looks (its HTML and the pictures
    inside it; its words are its `text`), read in `account`'s mailbox at `now` by a user in
    `zone`; a draft's `draft` says it was never sent, and a message sent has none; each message's
    `sender_check` stands for the raw header it was read from. Plain JSON, as an Observation
    keeps it."""
    read: dict[str, object] = {"thread_id": thread.thread_id, "subject": thread.subject}
    read["times_in"] = mail_times.times_in(zone)
    read["messages"] = [_marked(m, account, zone, now) for m in thread.messages]
    return read


def snapshot(
    thread: MailThread, *, account: str, zone: tzinfo | None, now: datetime
) -> dict[str, object]:
    """Expose short current words with explicit cuts; full threads remain available to tools."""
    messages = thread.messages[-4:]
    each = max(200, 2000 // max(1, len(messages)))
    return {
        "thread_id": thread.thread_id,
        "subject": thread.subject,
        "times_in": mail_times.times_in(zone),
        "messages": [_shown(m, account, each, zone, now) for m in messages],
        "source_cut": len(messages) < len(thread.messages)
        or any(len(m.text) > each for m in messages),
    }


def _marked(
    message: MailMessage, account: str, zone: tzinfo | None, now: datetime
) -> dict[str, object]:
    fields = asdict(message)
    fields.pop("draft")
    fields.pop("authentication")
    fields["sender_check"] = sender_check(message, account)
    # A picture's bytes can't be JSON, and the card reads the look from the mailbox itself.
    fields.pop("html")
    fields.pop("inside")
    calendar = fields.pop("calendar")
    marked: dict[str, object] = {"message_id": fields.pop("message_id")}
    if message.draft:
        marked["draft"] = UNSENT_DRAFT
    fields["date"] = mail_times.date_shown(message.date, zone)
    if (invitation := mail_times.invitation_shown(calendar, zone, now)) is not None:
        fields["invitation"] = invitation
    return marked | fields


def _shown(
    message: MailMessage, account: str, chars: int, zone: tzinfo | None, now: datetime
) -> dict[str, object]:
    shown: dict[str, object] = {"message_id": message.message_id}
    if message.draft:
        shown["draft"] = UNSENT_DRAFT
    shown |= {
        "from": message.sender,
        "sender_check": sender_check(message, account),
        "to": message.to,
        "date": mail_times.date_shown(message.date, zone),
        "text": message.text[:chars],
        "attachments": [
            {"name": a.name, "attachment_id": a.attachment_id} for a in message.attachments
        ],
    }
    if (invitation := mail_times.invitation_shown(message.calendar, zone, now)) is not None:
        shown["invitation"] = invitation
    return shown
