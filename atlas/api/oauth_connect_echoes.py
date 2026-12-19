"""Matched self-reconnect Google and GitHub OAuth access-granted emails are echoes of the user's
own connect action, not external security incidents."""

import re
import sqlite3
from email.utils import parseaddr

from atlas.integrations import mail_authentication
from atlas.integrations.mail_types import MailHeaders, MailThread
from atlas.store import connections

OAUTH_CONNECT_ECHO_WINDOW = 900.0

_OAUTH_ALERT_SENDERS = {
    "no-reply@accounts.google.com": "google",
    "noreply@github.com": "github",
}

_NON_OAUTH_SECURITY_RE = re.compile(
    r"\b(?:"
    r"new\s+sign-?in|"
    r"passkey|"
    r"password\s+(?:was\s+)?(?:changed|reset)|"
    r"2-?step\s+verification|"
    r"two-?factor|"
    r"recovery\s+(?:email|phone)|"
    r"ssh\s+key|"
    r"public\s+key|"
    r"personal\s+access\s+token"
    r")\b",
    re.IGNORECASE,
)

_GOOGLE_ATLAS_GRANT_PATTERNS = (
    re.compile(
        r"""(?:^|[\n.!?:("']\s*)atlas\s+(?:was\s+granted|now\s+has)\s+access\s+to\s+your\s+google\s+account\b""",
        re.IGNORECASE,
    ),
    re.compile(
        r"\byou\s+(?:allowed|granted)\s+atlas\s+access\s+to\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"""\bthird-party\s+app\s+(?:or\s+service\s+)?[("']?atlas[)"']?\s+(?:was\s+granted|now\s+has)\s+access\b""",
        re.IGNORECASE,
    ),
)

_GITHUB_ATLAS_GRANT_PATTERNS = (
    re.compile(
        r"\b(?:third-party\s+)?(?:oauth|github)\s+application\s*\(\s*atlas\s*\)"
        r"[^.\n]{0,160}\b(?:authorized|added|granted)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"""(?:^|[\n.!?:("']\s*)atlas\s+(?:was\s+(?:recently\s+)?(?:authorized|granted)|"""
        r"has\s+been\s+(?:added|authorized|granted))\b[^.\n]{0,120}\b(?:account|access)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\byou\s+(?:recently\s+)?(?:authorized|granted)\s+atlas\s+(?:to\s+access|access\s+to)\b",
        re.IGNORECASE,
    ),
)


def is_oauth_connect_alert(
    database: sqlite3.Connection,
    mailbox_connection: connections.Connection,
    header: MailHeaders,
    thread: MailThread,
) -> bool:
    """True when `header`/`thread` is a Google or GitHub OAuth access-granted notice specifically
    for Atlas whose matching connection was connected within `OAUTH_CONNECT_ECHO_WINDOW`."""
    message = next(
        (m for m in thread.messages if m.message_id == header.provider_id),
        thread.messages[-1] if thread.messages else None,
    )
    sender = (
        header.sender.address.strip().lower()
        if header.sender is not None and header.sender.address
        else parseaddr(message.sender)[1].strip().lower()
        if message is not None
        else ""
    )
    provider = _OAUTH_ALERT_SENDERS.get(sender)
    if provider is None:
        return False
    auth = (
        message.authentication
        if message is not None and message.authentication
        else header.authentication_results
    )
    if (
        auth
        and mail_authentication.verdict(
            auth, message.sender if message is not None else sender, own=mailbox_connection.address
        )
        == "failed"
    ):
        return False
    subject = header.subject or (message.subject if message is not None else "") or thread.subject
    body = message.text if message is not None else ""
    combined = f"{subject}\n{body}"
    if _NON_OAUTH_SECURITY_RE.search(combined):
        return False
    patterns = (
        _GOOGLE_ATLAS_GRANT_PATTERNS if provider == "google" else _GITHUB_ATLAS_GRANT_PATTERNS
    )
    if not any(pattern.search(combined) for pattern in patterns):
        return False
    google_targets = {mailbox_connection.address.strip().lower()} | {
        recipient.address.strip().lower() for recipient in header.to if recipient.address
    }
    for conn in connections.list_connections(database):
        if conn.provider != provider:
            continue
        if provider == "google" and conn.address.strip().lower() not in google_targets:
            continue
        if abs(header.received - conn.connected_at) <= OAUTH_CONNECT_ECHO_WINDOW:
            return True
    return False
