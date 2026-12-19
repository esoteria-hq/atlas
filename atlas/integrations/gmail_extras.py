"""Gmail quota-exhaustion classification, spam search/unspam helpers, and relaxed search queries
for historical or unindexed mail."""

import re
from datetime import date, datetime, time, tzinfo
from typing import Any

import httpx

from atlas.integrations.errors import (
    ProblemKind,
    ProviderError,
    provider_error,
    reasons,
    retry_after,
    said_in,
)
from atlas.integrations.mail_types import SearchFields
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]

_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"

GMAIL_QUOTA_REASONS = frozenset(
    {
        "userRateLimitExceeded",
        "rateLimitExceeded",
        "quotaExceeded",
        "dailyLimitExceeded",
    }
)
HARD_QUOTA_REASONS = frozenset({"quotaExceeded", "dailyLimitExceeded"})
_QUOTA_PRIORITY = (
    "dailyLimitExceeded",
    "quotaExceeded",
    "userRateLimitExceeded",
    "rateLimitExceeded",
)

_TOKEN_RE = re.compile(r'(-?[a-zA-Z]+:(?:"[^"]*"|\S+)|"[^"]*"|\S+)')
_SPAM_SCOPE_RE = re.compile(r"(?:^|\s)in:spam(?:\s|$)", re.IGNORECASE)
_EXPLICIT_EXCLUDED_RE = re.compile(
    r"(?:^|\s)(?:in:(?:spam|trash)|label:\S+)(?:\s|$)", re.IGNORECASE
)
_DROP_OPERATORS = frozenset({"in", "category", "is", "has", "to", "cc", "bcc", "filename"})
_UNWRAP_OPERATORS = frozenset({"subject"})


class GmailQuotaExceeded(ProviderError, RuntimeError):
    """Gmail refused the request because its per-user rate limit or daily API quota was exceeded.

    Subclasses both `ProviderError` and `RuntimeError` so callers can distinguish quota exhaustion
    from transient 5xx failures and stop retrying on hard quota limits (`quotaExceeded`,
    `dailyLimitExceeded`).
    """

    def __init__(
        self,
        message: str,
        *,
        status: int,
        reason: str = "",
        retry_after: float | None = None,
    ) -> None:
        hard_limit = reason in HARD_QUOTA_REASONS
        kind: ProblemKind = "failed" if hard_limit else "rate_limited"
        ProviderError.__init__(
            self,
            kind,
            message,
            retry_after=retry_after,
            status=status,
        )
        self.reason = reason
        self.hard_limit = hard_limit


def is_gmail_quota_error(response: httpx.Response) -> bool:
    """Whether `response` is a Gmail 429 or 403 quota/rate-limit refusal (not a transient 5xx)."""
    if response.status_code == 429:
        return True
    return response.status_code == 403 and bool(reasons(response) & GMAIL_QUOTA_REASONS)


def gmail_error(response: httpx.Response) -> ProviderError:
    """Classify a failed Gmail response, raising `GmailQuotaExceeded` on 429 / 403 quota reasons
    and standard `ProviderError` on transient 5xx or other errors."""
    if not is_gmail_quota_error(response):
        return provider_error("Google", response)
    found = reasons(response)
    reason = next((code for code in _QUOTA_PRIORITY if code in found), "rateLimitExceeded")
    message = (
        "Gmail API quota is exhausted for this account. Try again later once Gmail resets its"
        " quota."
        if reason in HARD_QUOTA_REASONS
        else "Google says Atlas is asking too often."
    )
    error = GmailQuotaExceeded(
        message,
        status=response.status_code,
        reason=reason,
        retry_after=retry_after(response),
    )
    error.said = said_in(response)
    return error


def spam_query(query: str = "") -> str:
    """Scope `query` to Gmail's spam folder without duplicating `in:spam`."""
    cleaned = query.strip()
    if not cleaned:
        return "in:spam"
    if _SPAM_SCOPE_RE.search(cleaned):
        return cleaned
    return f"in:spam {cleaned}"


async def search_spam(
    http: httpx.AsyncClient, access_token: str, query: str = "", *, limit: int = 20
) -> list[str]:
    """Thread ids matching `query` inside Gmail's spam folder (`includeSpamTrash=true`,
    `in:spam`). Raises GmailQuotaExceeded or ProviderError."""
    response = await http.get(
        f"{_BASE}/threads",
        params={
            "q": spam_query(query),
            "includeSpamTrash": "true",
            "maxResults": limit,
            "fields": "threads(id)",
        },
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if response.is_error:
        raise gmail_error(response)
    listed: Json = response.json() if response.content else {}
    return [str(thread["id"]) for thread in listed.get("threads", [])]


async def unspam_message(http: httpx.AsyncClient, access_token: str, message_id: str) -> None:
    """Move a Gmail message out of SPAM and back into INBOX. Raises GmailQuotaExceeded or
    ProviderError."""
    response = await http.post(
        f"{_BASE}/messages/{segment(message_id)}/modify",
        params={"fields": "id"},
        json={"removeLabelIds": ["SPAM"], "addLabelIds": ["INBOX"]},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if response.is_error:
        raise gmail_error(response)


def relaxed_search_query(fields: SearchFields, zone: tzinfo) -> str | None:
    """One relaxed fallback Gmail query when a strict query with operators or quoted phrases
    returns zero threads: matches subject/body terms across `in:anywhere -in:trash -in:spam`
    while preserving user-specified `from:` constraints. Returns None when no fallback applies."""
    raw_extra = " ".join(part for part in (fields.words, fields.native) if part)
    if raw_extra and _EXPLICIT_EXCLUDED_RE.search(raw_extra):
        return None
    from_terms: list[str] = [f"from:{_quoted(fields.sender)}"] if fields.sender else []
    body_terms: list[str] = []
    restricted = bool(fields.subject or fields.to or fields.has_attachment or fields.unread)
    if fields.subject and (subject := _strip_quotes(fields.subject)):
        body_terms.append(subject)
    extra_from, extra_body, extra_restricted = _relax_tokens(raw_extra)
    from_terms.extend(extra_from)
    body_terms.extend(extra_body)
    restricted = restricted or extra_restricted
    if not restricted or not body_terms:
        return None
    dates = [
        *([f"after:{_midnight(fields.after, zone)}"] if fields.after else []),
        *([f"before:{_midnight(fields.before, zone)}"] if fields.before else []),
    ]
    parts = list(dict.fromkeys([*from_terms, *body_terms, *dates]))
    return " ".join([*parts, "in:anywhere", "-in:trash", "-in:spam"])


def _relax_tokens(text: str) -> tuple[list[str], list[str], bool]:
    from_terms: list[str] = []
    body_terms: list[str] = []
    restricted = False
    for token in _TOKEN_RE.findall(text):
        op, sep, value = token.partition(":")
        if sep:
            op_key = op.lstrip("-").lower()
            if op_key == "from":
                from_terms.append(token)
            elif op_key in _UNWRAP_OPERATORS:
                restricted = True
                if unwrapped := _strip_quotes(value):
                    body_terms.append(unwrapped)
            elif op_key in _DROP_OPERATORS:
                restricted = True
            else:
                body_terms.append(token)
        elif token.startswith('"') and token.endswith('"') and len(token) >= 2:
            restricted = True
            if unwrapped := _strip_quotes(token):
                body_terms.append(unwrapped)
        else:
            body_terms.append(token)
    return from_terms, body_terms, restricted


def _strip_quotes(value: str) -> str:
    return " ".join(value.replace('"', " ").split())


def _midnight(day: date, zone: tzinfo) -> int:
    return int(datetime.combine(day, time(), tzinfo=zone).timestamp())


def _quoted(value: str) -> str:
    return f'"{value}"' if " " in value else value
