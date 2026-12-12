"""Email as Atlas handles it from any provider: a search's fields, threads and messages as read
(the user's unsent drafts marked as drafts), whether the user sent a message (`sent_by`), how to
answer a thread, an email to send, a draft Atlas saved, and the headers reading takes into the
Rolodex."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from email.utils import formataddr, getaddresses, parseaddr


@dataclass(frozen=True)
class SearchFields:
    """What the user is looking for; every field given must match."""

    sender: str | None = None
    to: str | None = None
    subject: str | None = None
    words: str | None = None
    after: date | None = None
    before: date | None = None
    unread: bool = False
    has_attachment: bool = False
    # More search words in the provider's own syntax.
    native: str | None = None


@dataclass(frozen=True)
class ThreadSummary:
    thread_id: str
    subject: str
    # The newest message's sender and Date header.
    sender: str
    date: str
    messages: int
    unread: bool
    # The newest message's opening words.
    snippet: str
    # Unix seconds the newest message arrived, for sorting across accounts.
    received: float


@dataclass(frozen=True)
class Attachment:
    name: str
    size: int
    attachment_id: str
    mime_type: str


@dataclass(frozen=True)
class InsidePicture:
    """A picture an HTML email carries inside itself and shows where its HTML says (`cid:`), such
    as its signature's logo: part of how it looks, not one of its files."""

    # Its Content-ID, without the angle brackets, as the HTML names it after `cid:`.
    content_id: str
    mime_type: str
    # Where its bytes are fetched; or its bytes, when the provider gave them with the message.
    attachment_id: str = ""
    data: bytes = b""


@dataclass(frozen=True)
class MailMessage:
    # The provider's id for it in this mailbox.
    message_id: str
    sender: str
    to: str
    cc: str
    date: str
    subject: str
    text: str
    attachments: list[Attachment]
    # Its RFC Message-ID ("" when it has none), which keys its touch in the Rolodex.
    rfc_message_id: str = ""
    # Its HTML as sent ("" for a plain-text email), for the user to see it as its sender made it.
    html: str = ""
    # The pictures its HTML shows from inside itself; never among `attachments`.
    inside: list[InsidePicture] = field(default_factory=list[InsidePicture])
    # The user's unsent draft, saved in the mailbox: nobody has received it, so it is never a
    # reply or a touch.
    draft: bool = False
    # Its topmost Authentication-Results header: the receiving mailbox's own word on whether the
    # sender's domain signed it (DKIM) and passed DMARC; "" when it has none. Headers below it
    # came with the message and could say anything.
    authentication: str = ""
    # The iCalendar text an invitation carries in a text/calendar part ("" for none): its event's
    # dated times, which `mail_times.invitation_shown` reads.
    calendar: str = ""


# How a message read to the model says it is an unsent draft, in place of nothing at all, which
# reads as mail the user sent.
UNSENT_DRAFT = "Unsent draft, saved in the user's mailbox: nobody has received it."


@dataclass(frozen=True)
class MailThread:
    thread_id: str
    subject: str
    # Every message, oldest first, the user's unsent drafts among them.
    messages: list[MailMessage]

    def sent(self) -> list[MailMessage]:
        """Its messages that went to someone, from anyone: every one but the user's drafts."""
        return [message for message in self.messages if not message.draft]


def sent_by(sender: str, account: str) -> bool:
    """Whether `sender` (a From header, "Name <address>" or a bare address) is `account` itself:
    the same address, in any case. jordan@acme.com is not dan@acme.com."""
    return parseaddr(sender)[1].strip().lower() == account.strip().lower()


def answering(written: list[tuple[str, str, str]], account: str) -> str:
    """Whom `account` answers in a thread whose messages, oldest first, are `written`, each as its
    sender, its Reply-To ("" for none) and its recipients: whoever wrote last, by their Reply-To
    when they gave one; or, when `account` wrote last, everyone else it wrote to. A message of the
    account's own naming nobody else (a note Bcc'd or sent to itself) answers whoever wrote
    before it. "" when nobody else is in the thread."""
    for sender, reply_to, to in reversed(written):
        if not sent_by(sender, account):
            return reply_to or sender
        others = [
            formataddr((name, address))
            for name, address in getaddresses([to])
            if "@" in address and not sent_by(address, account)
        ]
        if others:
            return ", ".join(others)
    return ""


def reply_all_cc(
    written: list[tuple[str, str, str, str]],
    account: str,
    *,
    to: str = "",
    exclude: Iterable[str] = (),
) -> str:
    """Cc recipients for replying to everyone on the message `answering` picks: its To and Cc
    minus whoever `to` already addresses, `account`, and `exclude` (case-insensitive, deduped)."""
    chosen: tuple[str, str, str] | None = None
    for sender, reply_to, msg_to, msg_cc in reversed(written):
        if not sent_by(sender, account):
            chosen = (reply_to or sender, msg_to, msg_cc)
            break
        others = [
            formataddr((name, address))
            for name, address in getaddresses([msg_to])
            if "@" in address and not sent_by(address, account)
        ]
        if others:
            chosen = (", ".join(others), msg_to, msg_cc)
            break
    if chosen is None:
        return ""
    default_to, msg_to, msg_cc = chosen
    effective_to = to or default_to
    excluded = {account.strip().lower()}
    for item in [effective_to, *exclude]:
        for _, addr in getaddresses([item]):
            if "@" in addr:
                excluded.add(addr.strip().lower())
    kept: list[str] = []
    seen = set(excluded)
    for name, addr in getaddresses([msg_to, msg_cc]):
        low = addr.strip().lower()
        if "@" not in low or low in seen:
            continue
        seen.add(low)
        kept.append(formataddr((name, addr)))
    return ", ".join(kept)


@dataclass(frozen=True)
class SendAs:
    """One verified address a mailbox can send from, with its display name and signature."""

    email: str
    display_name: str = ""
    is_primary: bool = False
    signature: str = ""


@dataclass(frozen=True)
class ReplyTo:
    """How to answer a thread: to whom, under what subject, and the headers that thread it."""

    to: str
    subject: str
    in_reply_to: str
    references: str
    cc: str = ""


@dataclass(frozen=True)
class Outgoing:
    """An email to send or save as a draft, exactly as the user approved it (or will see it)."""

    sender_name: str
    sender: str
    to: list[str]
    cc: list[str]
    bcc: list[str]
    subject: str
    body: str
    # The thread it answers, and the headers that put it there; None for a new email.
    thread_id: str | None = None
    in_reply_to: str | None = None
    references: str | None = None
    # Each attachment as (name, MIME type, bytes).
    attachments: list[tuple[str, str, bytes]] = field(default_factory=list[tuple[str, str, bytes]])
    # The user's signature as their mail service keeps it (HTML), under the body; "" for none.
    signature: str = ""
    # Optional footer after the signature; "" for none.
    footer: str = ""
    # The approval card's id it carries, so Atlas can find it in Sent when it can't tell whether
    # it went (`atlas.approvals.checked_sends`); None for a draft or an email no card sends.
    stamp: str | None = None
    # A forwarded message's formatted block (plain text and HTML), rendered under the body and
    # signature; "" for an email that isn't a forward.
    forwarded_plain: str = ""
    forwarded_html: str = ""


@dataclass(frozen=True)
class DraftInMail:
    """A draft Atlas saved in the user's mail: its id there, and its version as Atlas left it
    (Gmail's id of the message it holds, Outlook's changeKey), which changes whenever the draft
    does, so a different one later means the user changed it."""

    draft_id: str
    version: str | None


class DraftChanged(Exception):
    """The user changed the draft Atlas saved before since Atlas left it: it is theirs now, and
    nothing was saved over it."""


@dataclass(frozen=True)
class MailAddress:
    """An address as a header wrote it, with the name beside it ("" when none)."""

    address: str
    name: str = ""


# The headers in which a service says why it sent an email, lowercased: GitHub's and GitLab's.
SERVICE_REASONS = ("x-github-reason", "x-gitlab-notificationreason")


def service_reason(headers: dict[str, str]) -> str:
    """The first reason a service gives in `headers` (lowercased names) for sending the email."""
    return next((headers[name] for name in SERVICE_REASONS if headers.get(name)), "")


@dataclass(frozen=True)
class MailHeaders:
    """One email as reading takes it into the Rolodex: who, when and subject, and the headers
    that mark bulk and automatic mail ("" when absent); never its body."""

    # The provider's id for it in this mailbox, and its RFC Message-ID ("" when it has none).
    provider_id: str
    message_id: str
    thread_id: str
    # Unix seconds the mailbox received it.
    received: float
    subject: str
    sender: MailAddress | None
    to: tuple[MailAddress, ...] = ()
    cc: tuple[MailAddress, ...] = ()
    bcc: tuple[MailAddress, ...] = ()
    list_unsubscribe: str = ""
    list_id: str = ""
    precedence: str = ""
    auto_submitted: str = ""
    # Why a service says it sent the email (`SERVICE_REASONS`), such as GitHub's "ci_activity"
    # or "mention": evidence a machine or a person wrote it, "" when it gives none.
    service_reason: str = ""
    # Filed under the mailbox's promotions (Gmail's tab): the Decision model reads it as evidence.
    promotion: bool = False
    # Filed under the mailbox's tabs for what services send (Gmail's Updates, Social and Forums):
    # a person's mail lands there too when a tool of theirs sent it (a CRM's sequence), so the
    # Rolodex reads its sender only when the user wrote to them (`store.rolodex_to_read`).
    services_tab: bool = False
    # The receiving server's sender checks: the first Authentication-Results header, "" for none
    # (`mail_authentication.passes`).
    authentication_results: str = ""

    @property
    def bulk(self) -> bool:
        """Sent to many by a list or a machine; `Auto-Submitted: no` marks a person's own
        message (RFC 3834)."""
        automatic = self.auto_submitted.strip().lower()
        return bool(
            self.list_unsubscribe.strip()
            or self.list_id.strip()
            or self.precedence.strip().lower() in {"bulk", "list", "junk", "auto_reply"}
            or (automatic and automatic != "no")
        )


@dataclass(frozen=True)
class MailPage:
    """One page of a mailbox's messages, newest first."""

    messages: list[MailHeaders]
    # Where the next page starts; None after the last.
    cursor: str | None


@dataclass(frozen=True)
class MailChanges:
    """One page of the messages a mailbox received since a changed-since marker."""

    messages: list[MailHeaders]
    # Where the next page starts; None after the last.
    cursor: str | None
    # The marker to read changes since next time, given by the last page (None on the others).
    marker: str | None
    # Messages it received that the mailbox filed away (spam, the bin), each with which, so
    # reading can record it passed them over; never read further.
    filed_away: list[tuple["MailHeaders", str]] = field(
        default_factory=list[tuple["MailHeaders", str]]
    )
