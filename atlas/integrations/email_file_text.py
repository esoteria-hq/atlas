"""An email file (`.eml` from Mail, `.msg` from Outlook) as the words a reader sees: From, To, Cc,
Date and Subject, its words (HTML turned to text), then its attachments' names and sizes; an
attachment inside is named, and taken out whole by its name (`attachment`) for the common reader
to read by its own kind. `.eml` through the standard library's `email`, `.msg` through
python-oxmsg. Runs only in `file_parse`'s disposable process."""

import email
import email.utils
from email import policy
from email.message import EmailMessage, Message, MIMEPart

from oxmsg import Message as OutlookMessage
from oxmsg.domain import constants

from atlas.integrations.mail_text import html_to_text

_HEADER = ("From", "To", "Cc", "Date", "Subject")
# What an Outlook recipient is to the email (PidTagRecipientType's MAPI_TO and MAPI_CC).
_TO, _CC = 1, 2


def eml_text(content: bytes) -> str:
    message = email.message_from_bytes(content, policy=policy.default)
    assert isinstance(message, EmailMessage)
    header = {field: str(message.get(field) or "") for field in _HEADER}
    body = message.get_body(preferencelist=("plain", "html"))
    words = ""
    if body is not None:
        words = _decoded(body)
        if body.get_content_type() == "text/html":
            words = html_to_text(words)
    attachments = [
        (part.get_filename() or f"an attachment ({part.get_content_type()})", _size(part))
        for part in message.iter_attachments()
    ]
    return _shown(header, words, attachments)


def msg_text(content: bytes) -> str:
    """Raises ValueError for a file that isn't an Outlook email file."""
    try:
        message = OutlookMessage.load(content)
    except ValueError as error:
        raise ValueError("This isn't an Outlook email file.") from error
    # A received email keeps its internet header; one saved from Drafts or Sent only Outlook's.
    received = {field.lower(): value for field, value in message.message_headers.items()}
    sent = message.sent_date
    header = {
        "From": message.sender or "",
        "To": received.get("to") or _recipients(message, _TO),
        "Cc": received.get("cc") or _recipients(message, _CC),
        # Outlook's empty date is the first moment it can count from, in 1601.
        "Date": received.get("date")
        or (email.utils.format_datetime(sent) if sent and sent.year > 1601 else ""),
        "Subject": message.subject,
    }
    words = message.body or html_to_text(message.html_body or "")
    attachments = [
        (
            attachment.file_name
            or attachment.properties.str_prop_value(constants.PID_ATTACH_FILENAME)
            or attachment.properties.str_prop_value(constants.PID_DISPLAY_NAME)
            or "an attachment",
            attachment.size,
        )
        for attachment in message.attachments
    ]
    return _shown(header, words, attachments)


def eml_attachment(content: bytes, name: str) -> tuple[str, str, bytes]:
    """The file attached inside an `.eml` named `name` (its case aside): its name, media type and
    bytes. Raises ValueError naming the files it holds when none is named so."""
    message = email.message_from_bytes(content, policy=policy.default)
    assert isinstance(message, EmailMessage)
    held: list[str] = []
    for part in message.iter_attachments():
        found = part.get_filename() or ""
        held.append(found)
        if found.lower() == name.lower():
            return found, part.get_content_type(), _bytes_of(part)
    raise ValueError(_not_inside(name, held))


def _bytes_of(part: Message) -> bytes:
    """An attached part's bytes: an email attached in the email as the email file it is."""
    if part.get_content_type() == "message/rfc822":
        inner: object = part.get_payload()
        found = inner[0] if isinstance(inner, list) and inner else None  # pyright: ignore[reportUnknownVariableType] - isinstance narrows an `object` to list[Unknown]
        return found.as_bytes() if isinstance(found, Message) else b""
    payload = part.get_payload(decode=True)
    return payload if isinstance(payload, bytes) else b""


def msg_attachment(content: bytes, name: str) -> tuple[str, str, bytes]:
    """The file attached inside an `.msg` named `name` (its case aside): its name, media type and
    bytes. Raises ValueError naming the files it holds when none is named so."""
    try:
        message = OutlookMessage.load(content)
    except ValueError as error:
        raise ValueError("This isn't an Outlook email file.") from error
    held: list[str] = []
    for attachment in message.attachments:
        found = attachment.file_name or ""
        held.append(found)
        if found.lower() == name.lower():
            kept = attachment.mime_type or "application/octet-stream"
            return found, kept, attachment.file_bytes or b""
    raise ValueError(_not_inside(name, held))


def _not_inside(name: str, held: list[str]) -> str:
    named = ", ".join(found for found in held if found) or "no named files"
    return f"No file named {name} is attached inside it. It holds: {named}."


def _recipients(message: OutlookMessage, kind: int) -> str:
    named: list[str] = []
    for recipient in message.recipients:
        if recipient.properties.int_prop_value(constants.PID_RECIPIENT_TYPE) != kind:
            continue
        name, address = recipient.name, recipient.email_address
        both = name and address and name != address
        named.append(f"{name} <{address}>" if both else name or address)
    return ", ".join(found for found in named if found)


def _decoded(part: MIMEPart) -> str:
    try:
        return str(part.get_content())
    except (LookupError, ValueError):
        # A charset Python doesn't know: the bytes as UTF-8, what can't be read replaced.
        payload = part.get_payload(decode=True)
        return payload.decode("utf-8", "replace") if isinstance(payload, bytes) else ""


def _size(part: Message) -> int:
    payload = part.get_payload(decode=True)
    return len(payload) if isinstance(payload, bytes) else len(part.as_bytes())


def _shown(header: dict[str, str], words: str, attachments: list[tuple[str, int]]) -> str:
    lines = [f"{field}: {' '.join(value.split())}" for field, value in header.items() if value]
    parts = ["\n".join(lines), words.replace("\r\n", "\n").strip()]
    if attachments:
        named = "\n".join(f"- {name} ({_size_words(size)})" for name, size in attachments)
        parts.append(f"Attachments (each read by its name with inside):\n{named}")
    return "\n\n".join(part for part in parts if part)


def _size_words(size: int) -> str:
    if size < 1024:
        return f"{size} bytes"
    if size < 1024 * 1024:
        return f"{round(size / 1024)} KB"
    return f"{size / (1024 * 1024):.1f} MB"
