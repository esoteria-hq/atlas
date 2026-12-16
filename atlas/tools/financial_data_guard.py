"""Whether a chat has read private financial data (`read`), and whether an outbound send carries
banking or brokerage account details (`carries_bank_data`).

Read from the session's whole stored history on every call (`session_reads`), every earlier turn
included, never kept on the run, so a restart, a retry or a resumed task preserves the guard
regardless of permission level, Drafts off, direct sends, text allowances or Allow automatically
rules."""

import re
from typing import cast

from atlas.store import session_reads
from atlas.tool_names import current_name
from atlas.tools.tool_context import JsonObject, ToolContext

FINANCIAL_READ_TOOLS = frozenset(
    {
        "RunFinanceRead",
        "ReadFinance",
        "ReadPortfolio",
        "SubmitFinancialFindings",
    }
)

BANK_DATA_GUARD_REASON = (
    "This message may share private banking or financial account details, so it waits for the "
    "user's approval before anything is sent."
)

_EMAIL_TEXT_FIELDS = ("subject", "body", "signature")
_BROWSER_TEXT_FIELDS = ("text", "button")

_ABA_ROUTING = re.compile(
    r"\b(?:aba(?:[\s_-]+routing)?|routing)(?:[\s_-]+(?:number|num|no\.?|code))?"
    r"(?:\s*#|\s*[:=]|\s+is\b|\s+)\s*(?<!\d)\d{9}(?!\d)",
    re.IGNORECASE,
)

_BANK_ACCOUNT_NUMBER = re.compile(
    r"\b(?:"
    r"(?:(?:bank|checking|savings|wire|ach|brokerage)[\s_-]+)?account"
    r"(?:[\s_-]+(?:number|num|no\.?)|\s*#)"
    r"|(?:bank|checking|savings|wire|ach|brokerage)[\s_-]+account\s*[:=]"
    r"|acct\.?(?:[\s_-]+(?:number|num|no\.?))?(?:\s*#|\s*[:=]|\s+)"
    r")\s*(?:[:=#]|is\b)?\s*(?<!\d)\d{6,17}(?!\d)",
    re.IGNORECASE,
)

_IBAN_COUNTRIES = frozenset(
    {
        "AD",
        "AE",
        "AL",
        "AT",
        "AZ",
        "BA",
        "BE",
        "BG",
        "BH",
        "BR",
        "BY",
        "CH",
        "CR",
        "CY",
        "CZ",
        "DE",
        "DK",
        "DO",
        "EE",
        "EG",
        "ES",
        "FI",
        "FO",
        "FR",
        "GB",
        "GE",
        "GI",
        "GL",
        "GR",
        "GT",
        "HR",
        "HU",
        "IE",
        "IL",
        "IQ",
        "IS",
        "IT",
        "JO",
        "KW",
        "KZ",
        "LB",
        "LC",
        "LI",
        "LT",
        "LU",
        "LV",
        "LY",
        "MC",
        "MD",
        "ME",
        "MK",
        "MR",
        "MT",
        "MU",
        "NL",
        "NO",
        "PK",
        "PL",
        "PS",
        "PT",
        "QA",
        "RO",
        "RS",
        "SA",
        "SC",
        "SD",
        "SE",
        "SI",
        "SK",
        "SM",
        "ST",
        "SV",
        "TL",
        "TN",
        "TR",
        "UA",
        "VA",
        "VG",
        "XK",
    }
)

_IBAN_LABELED = re.compile(
    r"\biban\s*(?:[:=#]|is\b)?\s*([A-Z]{2}\d{2}(?:[\s-]?[A-Z0-9]){11,30})\b",
    re.IGNORECASE,
)

_IBAN_CANDIDATE = re.compile(
    r"(?<![A-Za-z0-9/])([A-Z]{2}\d{2}(?:[A-Z0-9]{11,30}|(?: [A-Z0-9]{4}){2,7}(?: [A-Z0-9]{1,4})?))"
    r"(?![A-Za-z0-9])"
)

_SWIFT_BIC = re.compile(
    r"(?i:\b(?:swift(?:[\s/_-]+bic|[\s_-]+code)|bic(?:[\s_-]+code)?|\bswift\s*[:=#]))"
    r"\s*(?:[:=#]|is\b)?\s*([A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\b"
)

_FINANCIAL_CREDENTIAL = re.compile(
    r"\b(?:access-(?:production|sandbox|development)-[A-Za-z0-9-]{4,}"
    r"|plaid_secret|mercury_token|mercury_(?:production|sandbox)_[\w-]+)\b",
    re.IGNORECASE,
)


def read(context: ToolContext) -> bool:
    """Whether the call's chat has read private financial data in its stored history
    (`session_reads`), across every earlier turn, restart, retry or resume."""
    answered = session_reads.tools_answered(context.database, context.session_id)
    return any(current_name(name) in FINANCIAL_READ_TOOLS for name in answered)


def carries_bank_data(kind: str, payload: JsonObject) -> bool:
    """Whether an outbound send payload (`email.send`, `slack.send`, `imessage.send`,
    `browser.send`) contains high-confidence banking or brokerage account details or tokens."""
    texts = _outbound_texts(kind, payload)
    return any(_matches_bank_data(segment) for segment in texts)


def _outbound_texts(kind: str, payload: JsonObject) -> list[str]:
    if kind == "email.send":
        return [str(payload.get(field) or "") for field in _EMAIL_TEXT_FIELDS]
    if kind in {"slack.send", "imessage.send"}:
        return [str(payload.get("text") or "")]
    if kind == "browser.send":
        parts = [str(payload.get(field) or "") for field in _BROWSER_TEXT_FIELDS]
        parts.extend(_field_texts(payload.get("fields")))
        return parts
    return []


def _field_texts(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        collected: list[str] = []
        for item in cast(list[object], value):
            collected.extend(_field_texts(item))
        return collected
    if isinstance(value, dict):
        mapping = cast(JsonObject, value)
        collected = []
        label = mapping.get("label") or mapping.get("name")
        if isinstance(label, str) and "value" in mapping:
            collected.append(f"{label}: {mapping['value']}")
        for key, entry in mapping.items():
            if isinstance(entry, str | int | float):
                collected.append(f"{key}: {entry}")
            else:
                collected.extend(_field_texts(entry))
        return collected
    return []


def _is_iban(candidate: str) -> bool:
    compact = re.sub(r"[\s-]", "", candidate).upper()
    return (
        15 <= len(compact) <= 34
        and compact[:2] in _IBAN_COUNTRIES
        and sum(ch.isdigit() for ch in compact) >= 8
    )


def _matches_bank_data(text: str) -> bool:
    if not text:
        return False
    if (
        _ABA_ROUTING.search(text)
        or _BANK_ACCOUNT_NUMBER.search(text)
        or _IBAN_LABELED.search(text)
        or _SWIFT_BIC.search(text)
        or _FINANCIAL_CREDENTIAL.search(text)
    ):
        return True
    return any(_is_iban(match.group(1)) for match in _IBAN_CANDIDATE.finditer(text))
