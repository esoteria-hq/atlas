"""Deterministic high-severity signal tagger for inbound event snapshots.

Prevents smaller or fast reasoning models from overlooking critical security, billing, or
infrastructure alerts when competing Open items are open, while ignoring marketing promos and
one-time verification codes."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import cast

_OTP_RE = re.compile(
    r"\b(?:verification code|one[- ]time (?:code|passcode|password)|otp\b|2fa code|login code)\b",
    re.IGNORECASE,
)
_PROMO_HEADER_RE = re.compile(r"\blist-unsubscribe\b", re.IGNORECASE)

_SIGNAL_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "security alert",
        (
            "security alert",
            "new mac sign-in",
            "new sign-in",
            "new device sign-in",
            "passkey added",
            "unauthorized access",
            "suspicious sign-in",
            "account compromise",
            "password was changed",
        ),
    ),
    (
        "billing or payment failure",
        (
            "payment attempt declined",
            "payment declined",
            "autopay failed",
            "auto-pay failed",
            "account suspension",
            "will be suspended",
            "unable to complete refund",
            "plan has been cancelled",
            "plan has been canceled",
            "subscription was canceled",
            "subscription was cancelled",
            "subscription has been canceled",
            "subscription has been cancelled",
            "payment failed",
            "renewal failed",
            "refund failed",
            "card was declined",
        ),
    ),
    (
        "infrastructure outage or server alarm",
        (
            "cloudwatch alarm",
            "alarm:",
            "metrics stopped reporting",
            "server silent",
            "cancellation scheduled",
            "dedicated server",
            "api key expiring",
            "certificate expiring",
            "service outage",
        ),
    ),
)


def reason(snapshot: Mapping[str, object]) -> str | None:
    """Return a concise high-severity signal reason for `snapshot`, or None."""
    subject, snippet, headers = _extract_fields(snapshot)
    combined = f"{subject}\n{snippet}".strip()
    if not combined:
        return None
    if _OTP_RE.search(combined):
        return None
    lower = combined.lower()
    is_promo = bool(_PROMO_HEADER_RE.search(headers))
    for label, needles in _SIGNAL_RULES:
        if is_promo and label != "security alert":
            continue
        if any(needle in lower for needle in needles):
            return label
    return None


def prompt_line(snapshot: Mapping[str, object]) -> str:
    """Trusted wake-up priority hint when `snapshot` carries a high-severity signal; "" else."""
    matched = reason(snapshot)
    if matched is None:
        return ""
    return (
        f"\n[URGENT_SIGNAL: {matched}] High-severity security, billing, or infrastructure signal — "
        "inspect carefully and do not let unrelated Open items crowd it out. When publishing a "
        "verified alert card, set urgent with the specific reason so it reaches Needs you."
    )


def _extract_fields(snapshot: Mapping[str, object]) -> tuple[str, str, str]:
    message = snapshot.get("message")
    if isinstance(message, Mapping):
        msg = cast(Mapping[str, object], message)
        return (
            str(msg.get("subject") or ""),
            str(msg.get("snippet") or msg.get("body") or ""),
            str(msg.get("headers") or ""),
        )
    return (
        str(snapshot.get("subject") or snapshot.get("title") or ""),
        str(snapshot.get("snippet") or snapshot.get("body") or ""),
        str(snapshot.get("headers") or ""),
    )
