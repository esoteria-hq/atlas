"""A raw RFC 822 email (one of `tests.fakes.email_corpus`'s samples, say) read the way the fake
mail services give it: its headers and bodies for `Mail` and `OutlookMail`, each file it carries
(an attachment, or a picture inside it with a Content-ID), and Gmail's `payload` tree of it, as
`messages.get` answers: each part's type, headers and filename, a text body's decoded bytes as
base64url `data`, and a file's `attachmentId`, which the fake's attachment download answers from
the `files` it reads here (`raw<n>`, in the order the files sit in the email)."""

import base64
import email
import email.policy
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any

type Json = dict[str, Any]


@dataclass(frozen=True)
class RawFile:
    """A part with a filename: an attachment, or a picture shown inside the email."""

    key: str
    name: str
    content_type: str
    # Its Content-ID without the angle brackets; "" when it has none.
    content_id: str
    # Content-Disposition: inline, as Outlook marks a picture inside the email.
    inline: bool
    data: bytes


@dataclass(frozen=True)
class RawMail:
    message: EmailMessage
    sender: str
    to: str
    cc: str
    subject: str
    date: str
    rfc_id: str
    # The first text/plain and text/html bodies that aren't files; "" when it has none.
    plain: str
    html: str
    files: list[RawFile]


def read(raw: bytes) -> RawMail:
    message = email.message_from_bytes(raw, policy=email.policy.default)
    assert isinstance(message, EmailMessage)
    plain = html = ""
    files: list[RawFile] = []
    for part in message.walk():
        if part.is_multipart():
            continue
        name = part.get_filename()
        if name:
            files.append(
                RawFile(
                    key=f"raw{len(files)}",
                    name=name,
                    content_type=part.get_content_type(),
                    content_id=str(part.get("Content-ID", "")).strip().strip("<>"),
                    inline=part.get_content_disposition() == "inline",
                    data=_decoded(part),
                )
            )
        elif part.get_content_type() == "text/plain" and not plain:
            plain = _decoded(part).decode(part.get_content_charset() or "utf-8", "replace")
        elif part.get_content_type() == "text/html" and not html:
            html = _decoded(part).decode(part.get_content_charset() or "utf-8", "replace")
    return RawMail(
        message=message,
        sender=str(message.get("From", "")),
        to=str(message.get("To", "")),
        cc=str(message.get("Cc", "")),
        subject=str(message.get("Subject", "")),
        date=str(message.get("Date", "")),
        rfc_id=str(message.get("Message-ID", "")).strip(),
        plain=plain,
        html=html,
        files=files,
    )


def headers_of(message: EmailMessage) -> list[Json]:
    """Its headers as Gmail lists them: each name and its decoded, unfolded value."""
    return [{"name": name, "value": str(value)} for name, value in message.items()]


def gmail_payload(raw: bytes) -> Json:
    """The email as Gmail's `payload`: a tree of parts mirroring its MIME tree."""
    message = read(raw).message
    keys = iter(f"raw{n}" for n in range(1_000))

    def part_json(part: EmailMessage, part_id: str) -> Json:
        found: Json = {
            "partId": part_id,
            "mimeType": part.get_content_type(),
            "filename": part.get_filename() or "",
            "headers": headers_of(part),
        }
        if part.is_multipart():
            children = [p for p in part.iter_parts() if isinstance(p, EmailMessage)]
            found["body"] = {"size": 0}
            found["parts"] = [
                part_json(child, f"{part_id}.{n}" if part_id else str(n))
                for n, child in enumerate(children)
            ]
            return found
        data = _decoded(part)
        if part.get_filename():
            found["body"] = {"attachmentId": f"att-{next(keys)}", "size": len(data)}
        else:
            found["body"] = {"data": base64.urlsafe_b64encode(data).decode(), "size": len(data)}
        return found

    return part_json(message, "")


def _decoded(part: EmailMessage) -> bytes:
    payload = part.get_payload(decode=True)
    return payload if isinstance(payload, bytes) else b""


def graph_body(raw: bytes, *, text: bool) -> Json:
    """A raw email's body as Graph gives it (its HTML, or its words when text is preferred or it
    has no HTML) and whether it has attachments: Graph doesn't count the pictures inside it."""
    mail = read(raw)
    plain_only = text or not mail.html
    return {
        "hasAttachments": any(not file.inline for file in mail.files),
        "body": {
            "contentType": "text" if plain_only else "html",
            "content": (mail.plain or mail.html) if plain_only else mail.html,
        },
    }


def graph_attachments(raw: bytes, *, data: bool) -> list[Json]:
    """Each file a raw email carries as Graph lists it; a picture inside it is `isInline`."""
    return [
        {
            "@odata.type": "#microsoft.graph.fileAttachment",
            "id": f"att-{file.key}",
            "name": file.name,
            "size": len(file.data),
            "contentType": file.content_type,
            "isInline": file.inline,
            "contentId": file.content_id or None,
            **({"contentBytes": base64.b64encode(file.data).decode()} if data else {}),
        }
        for file in read(raw).files
    ]
