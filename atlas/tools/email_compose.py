"""Email composition helpers shared by `email_send`: reply-all Cc merging, forward payload and
attachment pinning (2 MB cap), and verified sender / alias option resolution."""

from email.utils import formataddr, getaddresses, parseaddr
from typing import cast

import httpx

from atlas import config, mail_times
from atlas.connections import file_sources, mail
from atlas.connections.reach import Reach
from atlas.integrations import email_format
from atlas.integrations.errors import ProviderError
from atlas.integrations.mail_quoted import preview
from atlas.integrations.mail_types import MailMessage, SendAs
from atlas.store import own_addresses
from atlas.tools.connected import reachable_from
from atlas.tools.registry import JsonObject, ToolContext

FORWARD_CAP = 2 * 1024 * 1024
PREVIEW_CHARS = 280


class ComposeRefused(Exception):
    """The requested forward or sender option cannot be composed."""


def merge_reply_all_cc(
    context: ToolContext, reach: Reach, to: list[str], reply_cc: str, explicit_cc: list[str]
) -> list[str]:
    own = own_addresses.of_the_user(context.database) | {reach.account.strip().lower()}
    own_base = {own_addresses.untagged(address) for address in own}
    to_addrs = {parseaddr(entry)[1].strip().lower() for entry in to}
    merged: list[str] = []
    seen: set[str] = set()
    for name, address in getaddresses([reply_cc]):
        low = address.strip().lower()
        if (
            "@" not in low
            or low in to_addrs
            or low in own
            or own_addresses.untagged(low) in own_base
        ):
            continue
        if low not in seen:
            seen.add(low)
            merged.append(formataddr((name, address)))
    for entry in explicit_cc:
        low = parseaddr(entry)[1].strip().lower() or entry.strip().lower()
        if low and low not in seen:
            seen.add(low)
            merged.append(entry)
    return merged


def forward_subject(subject: str | None, orig_subject: str) -> str:
    if subject is not None:
        return subject
    cleaned = orig_subject.strip()
    if cleaned.lower().startswith(("fwd:", "fw:")):
        return cleaned
    return f"Fwd: {cleaned}" if cleaned else "Fwd:"


def forward_attachments(
    reach: Reach, orig: MailMessage, existing: tuple[JsonObject, ...]
) -> tuple[list[JsonObject], list[str]]:
    pinned: list[JsonObject] = []
    skipped: list[str] = []
    existing_keys = {
        (entry.get("message_id"), entry.get("attachment_id"))
        for entry in existing
        if entry.get("source") == "email"
    }
    used = 0
    for att in orig.attachments:
        if not att.attachment_id or (orig.message_id, att.attachment_id) in existing_keys:
            continue
        if used + att.size > FORWARD_CAP:
            skipped.append(att.name)
            continue
        used += att.size
        pinned.append(
            {
                "source": "email",
                "connection_id": reach.connection.id,
                "account": reach.account,
                "message_id": orig.message_id,
                "attachment_id": att.attachment_id,
                "name": att.name,
                "size": att.size,
                "media_type": att.mime_type or file_sources.guessed(att.name),
            }
        )
    return pinned, skipped


def forwarding_payload(orig: MailMessage, skipped: list[str]) -> JsonObject:
    shown_date = mail_times.date_shown(orig.date, config.rep_timezone())
    fwd_plain = _bounded_utf8(
        email_format.forwarded_plain(
            sender=orig.sender,
            date=shown_date,
            subject=orig.subject,
            to=orig.to,
            cc=orig.cc,
            text=orig.text,
        ),
        FORWARD_CAP,
    )
    fwd_html = _bounded_utf8(
        email_format.forwarded_html(
            sender=orig.sender,
            date=shown_date,
            subject=orig.subject,
            to=orig.to,
            cc=orig.cc,
            original_html=orig.html,
            original_text=orig.text,
        ),
        FORWARD_CAP,
    )
    return {
        "message_id": orig.message_id,
        "sender": orig.sender,
        "to": orig.to,
        "cc": orig.cc,
        "date": shown_date,
        "subject": orig.subject,
        "preview": preview(orig, PREVIEW_CHARS),
        "skipped_attachments": skipped,
        "plain": fwd_plain,
        "html": fwd_html,
    }


def skipped_note(forwarding: JsonObject | None) -> str:
    skipped = forwarding.get("skipped_attachments") if forwarding else None
    if not isinstance(skipped, list) or not skipped:
        return ""
    names = ", ".join(str(name) for name in cast(list[object], skipped))
    return f" Skipped forwarding attachments over {FORWARD_CAP // file_sources.MB} MB: {names}."


async def resolve_from(
    context: ToolContext,
    reach: Reach,
    requested_from: str | None,
    *,
    include_other_accounts: bool,
) -> tuple[SendAs, tuple[JsonObject, ...]]:
    try:
        verified = await mail.send_as_options(reach)
    except (ProviderError, httpx.HTTPError):
        verified = []
    if not verified:
        verified = [
            SendAs(email=reach.account, display_name=reach.connection.name, is_primary=True)
        ]
    if requested_from is not None:
        wanted = (parseaddr(requested_from)[1] or requested_from).strip().lower()
        chosen = next((opt for opt in verified if opt.email.lower() == wanted), None)
        if chosen is None:
            allowed = ", ".join(opt.email for opt in verified)
            raise ComposeRefused(
                f"{requested_from} is not a verified sending address on {reach.account}."
                f" Verified addresses: {allowed}."
            )
    else:
        chosen = next(
            (opt for opt in verified if opt.email.lower() == reach.account.lower()),
            verified[0],
        )
    options: list[JsonObject] = [
        _sender_option(
            address=opt.email,
            connection_id=reach.connection.id,
            account=reach.account,
            display_name=opt.display_name or reach.connection.name,
            signature=opt.signature,
        )
        for opt in verified
    ]
    seen_addrs = {(reach.connection.id, opt.email.lower()) for opt in verified}
    if include_other_accounts:
        for other in reachable_from(context, "mail"):
            if other.connection.id == reach.connection.id or not other.allows("mail"):
                continue
            key = (other.connection.id, other.account.lower())
            if key in seen_addrs:
                continue
            seen_addrs.add(key)
            options.append(
                _sender_option(
                    address=other.account,
                    connection_id=other.connection.id,
                    account=other.account,
                    display_name=other.connection.name,
                    signature="",
                )
            )
    return chosen, tuple(options)


def _sender_option(
    *, address: str, connection_id: str, account: str, display_name: str, signature: str
) -> JsonObject:
    label = (
        formataddr((display_name, address))
        if display_name and display_name.lower() != address.lower()
        else address
    )
    return {
        "address": address,
        "connection_id": connection_id,
        "account": account,
        "label": label,
        "display_name": display_name,
        "signature": signature,
    }


def _bounded_utf8(value: str, limit: int) -> str:
    encoded = value.encode("utf-8")
    if len(encoded) <= limit:
        return value
    return encoded[:limit].decode("utf-8", errors="ignore")
