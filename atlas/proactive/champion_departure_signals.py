"""Pure email signal parser for champion departures (hard bounces and departure auto-replies).

Extracts failed recipients from permanent non-delivery reports (ignoring transient soft bounces)
and extracts departure indicators plus optional replacement contacts from auto-replies (ignoring
ordinary vacation out-of-office messages).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from email.utils import getaddresses, parseaddr
from typing import Literal, cast

from atlas.store import observations, rolodex_rules

type SignalKind = Literal["hard_bounce", "departure_auto_reply"]

MAIL_SOURCES: frozenset[str] = frozenset({"mail.changed", "graph.mail"})

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

_BOUNCE_SENDER_LOCAL_RE = re.compile(
    r"^(?:mailer[-_.]?daemon|postmaster|mail[-_.]?delivery[-_.]?subsystem|maildelivery|"
    r"bounces?|ndr|delivery[-_.]?status)(?:[-+_.].*)?$",
    re.IGNORECASE,
)
_BOUNCE_SENDER_NAME_RE = re.compile(
    r"\b(?:mail delivery subsystem|mailer[- ]daemon|postmaster|delivery status)\b",
    re.IGNORECASE,
)
_BOUNCE_SUBJECT_RE = re.compile(
    r"\b(?:delivery status notification|undeliverable|mail delivery failed|returned mail|"
    r"delivery failure|delivery has failed|could not be delivered|mail system error)\b",
    re.IGNORECASE,
)
_SOFT_BOUNCE_PHRASE_RE = re.compile(
    r"\b(?:mailbox full|over quota|quota exceeded|temporarily deferred|temporary failure|"
    r"try again later|delivery delayed|message delayed|will keep trying|soft bounce|"
    r"4\.2\.2|4\.4\.1|4\.7\.0)\b",
    re.IGNORECASE,
)
_SOFT_SMTP_CODE_RE = re.compile(r"\b(?:4[0-9]{2}|4\.[0-9]\.[0-9])\b")
_HARD_BOUNCE_RE = re.compile(
    r"(?:\b550\b|\b5\.1\.10\b|\b5\.1\.1\b|"
    r"\b(?:user unknown|address not found|does not exist|no such user|mailbox unavailable|"
    r"recipient address rejected|account disabled|mailbox not found|unknown user|"
    r"invalid recipient|recipient not found|user not found|disabled or discontinued)\b)",
    re.IGNORECASE,
)

_NDR_RECIPIENT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:Final-Recipient|Original-Recipient)\s*:\s*(?:rfc822\s*;\s*)?<?("
        + _EMAIL_RE.pattern
        + r")>?",
        re.IGNORECASE,
    ),
    re.compile(
        r"X-Failed-Recipients\s*:\s*<?(" + _EMAIL_RE.pattern + r")>?",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:wasn['’]t|was not|could not be|couldn['’]t be|failed to be)\s+delivered\s+to\s+<?("
        + _EMAIL_RE.pattern
        + r")>?",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:recipient|address|user)\s+<?("
        + _EMAIL_RE.pattern
        + r")>?\s+(?:was not found|could not be found|couldn['’]t be found|does not exist|"
        r"is unknown|rejected|unavailable|disabled)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:address not found|user unknown|no such user|recipient not found)\s*[:\-]\s*<?("
        + _EMAIL_RE.pattern
        + r")>?",
        re.IGNORECASE,
    ),
    re.compile(
        r"<("
        + _EMAIL_RE.pattern
        + r")>\s*:\s*(?:550|user unknown|no such user|address not found|does not exist|"
        r"mailbox unavailable|recipient address rejected)",
        re.IGNORECASE,
    ),
)

_DEPARTURE_PHRASE_RE = re.compile(
    r"(?:\bno longer (?:with|at|work(?:s|ing)?|employed)\b|"
    r"\b(?:i\s+have|i['’]ve|has)\s+left\b(?!\s+(?:a\s+|my\s+|the\s+(?:message|voicemail|note|"
    r"comment|document|file|laptop|phone|office\s+for\s+the\s+day)))|"
    r"\bleft\s+the\s+(?:company|organization|organisation|team|firm|business)\b|"
    r"\bmy\s+last\s+day\b|"
    r"\b(?:final|last)\s+day\s+(?:at|with)\b|"
    r"\bmoved\s+on\s+from\b|"
    r"\bdeparted\s+from\b|"
    r"\btransitioned\s+out\s+of\b)",
    re.IGNORECASE,
)

_NAME_TOKEN = r"[A-Z][a-zA-Z'\-]+(?:\s+[A-Z][a-zA-Z'\-]+){1,2}"
_REPLACEMENT_CUE = (
    r"(?i:(?:please\s+)?(?:contact|reach\s+out\s+to|email|write\s+to|connect\s+with|"
    r"handed\s+over\s+to|transitioned\s+to|direct\s+(?:all\s+)?(?:questions|inquiries|"
    r"requests|emails)?\s*to|owned\s+by|taken\s+over\s+by))"
)
_REPLACEMENT_NAME_EMAIL_RE = re.compile(
    _REPLACEMENT_CUE
    + r"\s+(?P<name>"
    + _NAME_TOKEN
    + r")\s*(?:\(\s*|\s*<\s*|\s+at\s+|\s*,\s*|\s*[-:]\s*)(?P<email>"
    + _EMAIL_RE.pattern
    + r")",
)
_REPLACEMENT_NAME_ONLY_RE = re.compile(
    _REPLACEMENT_CUE + r"\s+(?P<name>" + _NAME_TOKEN + r")\b",
)
_REPLACEMENT_EMAIL_ONLY_RE = re.compile(
    _REPLACEMENT_CUE + r"[^.\n]{0,60}?(?P<email>" + _EMAIL_RE.pattern + r")",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ReplacementContact:
    """Optional replacement point of contact extracted from a departure auto-reply."""

    name: str | None = None
    email: str | None = None

    def label(self) -> str:
        if self.name and self.email:
            return f"{self.name} ({self.email})"
        return self.name or self.email or ""


@dataclass(frozen=True)
class DepartureSignal:
    """A high-signal champion departure detected from a single inbound email observation."""

    kind: SignalKind
    departed_email: str
    departed_name: str | None
    evidence: str
    replacement: ReplacementContact | None = None
    subject: str = ""


@dataclass(frozen=True)
class _ParsedMail:
    sender_address: str
    sender_name: str
    subject: str
    body: str
    headers_text: str
    thread_messages: tuple[dict[str, object], ...]


def detect_signal(
    observation: observations.Observation,
    *,
    own_addresses: frozenset[str] = frozenset(),
) -> DepartureSignal | None:
    """Return a DepartureSignal for a hard bounce or departure auto-reply, else None."""
    if observation.source not in MAIL_SOURCES:
        return None
    if observation.context.get("from_user") is True:
        return None
    own = frozenset(addr.strip().lower() for addr in own_addresses if addr)
    parsed = _extract_mail(observation)
    if parsed is None:
        return None
    if _is_bounce_envelope(parsed.sender_address, parsed.sender_name, parsed.subject):
        return _detect_hard_bounce(parsed, own)
    return _detect_departure_auto_reply(parsed, own)


def _extract_mail(observation: observations.Observation) -> _ParsedMail | None:
    context = observation.context
    raw_message = context.get("message")
    message = cast(dict[str, object], raw_message) if isinstance(raw_message, dict) else {}

    thread_messages = _sent_thread_messages(context.get("current_thread"))
    newest = _newest_message(thread_messages, observation.resource)

    sender_address, sender_name = _sender_from(message, newest)
    subject = (
        _clean_line(str(message.get("subject") or ""))
        or _clean_line(str(newest.get("subject") or "") if newest else "")
        or _clean_line(_thread_subject(context.get("current_thread")))
    )
    body = ""
    if newest is not None and isinstance(newest.get("text"), str):
        body = str(newest["text"])
    if not body:
        body = str(message.get("body") or message.get("snippet") or "")
    headers_text = _stringify_headers(message.get("headers"))
    if not sender_address and not subject and not body:
        return None
    return _ParsedMail(
        sender_address=sender_address,
        sender_name=sender_name,
        subject=subject,
        body=body,
        headers_text=headers_text,
        thread_messages=tuple(thread_messages),
    )


def _sent_thread_messages(thread: object) -> list[dict[str, object]]:
    if not isinstance(thread, dict):
        return []
    found = cast(dict[str, object], thread).get("messages")
    if not isinstance(found, list):
        return []
    sent: list[dict[str, object]] = []
    for entry in cast(list[object], found):
        if isinstance(entry, dict):
            msg = cast(dict[str, object], entry)
            if not msg.get("draft"):
                sent.append(msg)
    return sent


def _newest_message(
    messages: Sequence[dict[str, object]], resource: str
) -> dict[str, object] | None:
    if not messages:
        return None
    for msg in reversed(messages):
        if msg.get("message_id") == resource:
            return msg
    return messages[-1]


def _thread_subject(thread: object) -> str:
    if isinstance(thread, dict):
        value = cast(dict[str, object], thread).get("subject")
        return str(value) if isinstance(value, str) else ""
    return ""


def _sender_from(
    message: Mapping[str, object], newest: Mapping[str, object] | None
) -> tuple[str, str]:
    raw_sender = message.get("sender")
    if isinstance(raw_sender, Mapping):
        sender_map = cast(Mapping[str, object], raw_sender)
        addr = _normalize_email(str(sender_map.get("address") or ""))
        name = _clean_line(str(sender_map.get("name") or ""))
        if addr:
            return addr, name
    elif isinstance(raw_sender, str) and raw_sender.strip():
        name, addr = parseaddr(raw_sender)
        norm = _normalize_email(addr)
        if norm:
            return norm, _clean_line(name)
    if newest is not None:
        raw_newest = newest.get("sender") or newest.get("from")
        if isinstance(raw_newest, str) and raw_newest.strip():
            name, addr = parseaddr(raw_newest)
            norm = _normalize_email(addr)
            if norm:
                return norm, _clean_line(name)
    return "", ""


def _stringify_headers(raw: object) -> str:
    if isinstance(raw, str):
        return raw
    if isinstance(raw, Mapping):
        mapping = cast(Mapping[object, object], raw)
        return "\n".join(f"{k}: {v}" for k, v in mapping.items())
    return ""


def _is_bounce_envelope(sender_address: str, sender_name: str, subject: str) -> bool:
    if sender_address:
        local = sender_address.partition("@")[0]
        if _BOUNCE_SENDER_LOCAL_RE.match(local):
            return True
    if sender_name and _BOUNCE_SENDER_NAME_RE.search(sender_name):
        return True
    return bool(subject and _BOUNCE_SUBJECT_RE.search(subject))


def _detect_hard_bounce(parsed: _ParsedMail, own: frozenset[str]) -> DepartureSignal | None:
    combined = "\n".join(
        part for part in (parsed.subject, parsed.headers_text, parsed.body) if part
    )
    if not combined:
        return None
    if _SOFT_BOUNCE_PHRASE_RE.search(combined):
        return None
    hard_match = _HARD_BOUNCE_RE.search(combined)
    if hard_match is None:
        return None
    if _SOFT_SMTP_CODE_RE.search(combined) and "550" not in combined and "5.1.1" not in combined:
        return None

    failed = _extract_failed_recipient(parsed, own)
    if failed is None:
        return None
    evidence = _matching_line(parsed.body or parsed.subject, hard_match.group(0))
    return DepartureSignal(
        kind="hard_bounce",
        departed_email=failed,
        departed_name=None,
        evidence=evidence,
        replacement=None,
        subject=parsed.subject,
    )


def _extract_failed_recipient(parsed: _ParsedMail, own: frozenset[str]) -> str | None:
    excluded = set(own)
    if parsed.sender_address:
        excluded.add(parsed.sender_address)
    searchable = "\n".join(part for part in (parsed.headers_text, parsed.body) if part)
    return (
        _ndr_header_recipient(searchable, excluded)
        or _thread_failed_recipient(parsed.thread_messages, excluded)
        or _body_fallback_recipient(parsed.body, excluded)
    )


def _ndr_header_recipient(searchable: str, excluded: set[str]) -> str | None:
    for pattern in _NDR_RECIPIENT_PATTERNS:
        for match in pattern.finditer(searchable):
            candidate = _normalize_email(match.group(1))
            if _is_candidate_person_email(candidate, excluded):
                return candidate
    return None


def _thread_failed_recipient(
    messages: Sequence[dict[str, object]], excluded: set[str]
) -> str | None:
    for msg in reversed(messages):
        sender_addr = _normalize_email(parseaddr(str(msg.get("sender") or ""))[1])
        if sender_addr and _is_bounce_sender_email(sender_addr):
            continue
        for _, addr in getaddresses([str(msg.get("to") or "")]):
            candidate = _normalize_email(addr)
            if _is_candidate_person_email(candidate, excluded):
                return candidate
    return None


def _body_fallback_recipient(body: str, excluded: set[str]) -> str | None:
    for match in _EMAIL_RE.finditer(body):
        candidate = _normalize_email(match.group(0))
        if _is_candidate_person_email(candidate, excluded):
            return candidate
    return None


def _detect_departure_auto_reply(
    parsed: _ParsedMail, own: frozenset[str]
) -> DepartureSignal | None:
    if not parsed.sender_address or parsed.sender_address in own:
        return None
    if _is_bounce_sender_email(parsed.sender_address):
        return None
    combined = "\n".join(part for part in (parsed.subject, parsed.body) if part)
    match = _DEPARTURE_PHRASE_RE.search(combined)
    if match is None:
        return None
    evidence = _matching_line(parsed.body or parsed.subject, match.group(0))
    replacement = _extract_replacement(parsed.body, own | {parsed.sender_address})
    return DepartureSignal(
        kind="departure_auto_reply",
        departed_email=parsed.sender_address,
        departed_name=parsed.sender_name or None,
        evidence=evidence,
        replacement=replacement,
        subject=parsed.subject,
    )


def _extract_replacement(body: str, excluded: frozenset[str]) -> ReplacementContact | None:
    if not body:
        return None
    for match in _REPLACEMENT_NAME_EMAIL_RE.finditer(body):
        email = _normalize_email(match.group("email"))
        name = _clean_line(match.group("name"))
        if _is_candidate_person_email(email, excluded):
            return ReplacementContact(name=name or None, email=email)
    for match in _REPLACEMENT_EMAIL_ONLY_RE.finditer(body):
        email = _normalize_email(match.group("email"))
        if _is_candidate_person_email(email, excluded):
            return ReplacementContact(name=None, email=email)
    for match in _EMAIL_RE.finditer(body):
        email = _normalize_email(match.group(0))
        if _is_candidate_person_email(email, excluded):
            return ReplacementContact(name=None, email=email)
    for match in _REPLACEMENT_NAME_ONLY_RE.finditer(body):
        name = _clean_line(match.group("name"))
        if name:
            return ReplacementContact(name=name, email=None)
    return None


def _is_bounce_sender_email(address: str) -> bool:
    local = address.partition("@")[0]
    return bool(_BOUNCE_SENDER_LOCAL_RE.match(local)) or rolodex_rules.robot_address(address)


def _is_candidate_person_email(address: str, excluded: set[str] | frozenset[str]) -> bool:
    if not address or "@" not in address or address in excluded:
        return False
    local = address.partition("@")[0]
    return not _BOUNCE_SENDER_LOCAL_RE.match(local)


def _normalize_email(raw: str) -> str:
    cleaned = raw.strip().strip("<>\"'()[].,;:").lower()
    if "@" not in cleaned or " " in cleaned:
        return ""
    return cleaned if _EMAIL_RE.fullmatch(cleaned) else ""


def _clean_line(text: str) -> str:
    return " ".join(text.split()).strip()


def _matching_line(text: str, needle: str) -> str:
    lower_needle = needle.lower()
    for line in text.splitlines():
        cleaned = _clean_line(line)
        if cleaned and lower_needle in cleaned.lower():
            return cleaned[:240]
    return _clean_line(text)[:240]
