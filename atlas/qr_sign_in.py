"""QR-only sign-in URL validation and Google phone verification classification."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import ParseResult, urlparse

type QrSignInKind = Literal["link", "google_phone"]

_GOOGLE_QR_HOSTS = frozenset({"accounts.google.com", "g.co", "myaccount.google.com"})
_URL_IN_TEXT = re.compile(r"https://[^\s\"'<>]{6,1024}")
_DISALLOWED_URL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True)
class QrSignInInfo:
    kind: QrSignInKind
    url: str
    domain: str
    label: str


def _parse_safe_https(raw_value: str | None) -> tuple[str, ParseResult, str] | None:
    if not isinstance(raw_value, str):
        return None
    cleaned = raw_value.strip()
    if not cleaned or len(cleaned) > 1024 or _DISALLOWED_URL_CHARS.search(cleaned):
        return None
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None
    host = (parsed.hostname or "").strip().lower()
    valid = (
        parsed.scheme.lower() == "https"
        and bool(parsed.netloc)
        and not parsed.username
        and not parsed.password
        and "." in host
    )
    return (cleaned, parsed, host) if valid else None


def classify_qr_sign_in(
    raw_value: str | None, *, page_url: str | None = None
) -> QrSignInInfo | None:
    """Validate an extracted QR sign-in payload and classify Google phone verification prompts."""
    safe = _parse_safe_https(raw_value)
    if safe is None:
        return None
    cleaned, parsed, host = safe
    page_host = ((urlparse(page_url).hostname or "") if page_url else "").strip().lower()
    path_and_query = f"{parsed.path or ''}?{parsed.query or ''}".lower()
    is_google_phone = host in _GOOGLE_QR_HOSTS and (
        any(tok in path_and_query for tok in ("qr", "verify", "signin", "challenge"))
        or page_host in _GOOGLE_QR_HOSTS
    )
    if is_google_phone:
        return QrSignInInfo("google_phone", cleaned, host, "Verify sign-in on your phone")
    return QrSignInInfo("link", cleaned, host, f"Sign in to {host}")


def extract_qr_from_text(text: str, *, page_url: str | None = None) -> QrSignInInfo | None:
    """Extract the first valid HTTPS sign-in URL from a QR payload or DOM text snippet."""
    if not text:
        return None
    if direct := classify_qr_sign_in(text, page_url=page_url):
        return direct
    for match in _URL_IN_TEXT.finditer(text):
        if info := classify_qr_sign_in(match.group(0).rstrip(".,);]"), page_url=page_url):
            return info
    return None
