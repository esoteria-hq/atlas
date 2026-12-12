"""Post-charge total check: parse the charged total from a confirmation page and flag any
discrepancy against the amount the user approved."""

import re
from typing import Any

from atlas.integrations import money

type Json = dict[str, Any]

_DOLLAR_CURRENCIES = frozenset({"USD", "CAD", "AUD", "NZD", "SGD", "HKD", "MXN"})
_PREFIX_SYMBOLS: dict[str, str] = {
    "US$": "USD",
    "CA$": "CAD",
    "C$": "CAD",
    "AU$": "AUD",
    "A$": "AUD",
    "NZ$": "NZD",
    "HK$": "HKD",
    "S$": "SGD",
    "€": "EUR",
    "£": "GBP",
    "¥": "JPY",
}
_CURRENCIES = frozenset(
    {
        "AED",
        "ARS",
        "AUD",
        "BHD",
        "BIF",
        "BRL",
        "CAD",
        "CHF",
        "CLP",
        "CNY",
        "COP",
        "CZK",
        "DJF",
        "DKK",
        "EUR",
        "GBP",
        "GNF",
        "HKD",
        "HUF",
        "IDR",
        "ILS",
        "INR",
        "IQD",
        "ISK",
        "JOD",
        "JPY",
        "KMF",
        "KRW",
        "KWD",
        "LYD",
        "MXN",
        "MYR",
        "NOK",
        "NZD",
        "OMR",
        "PHP",
        "PLN",
        "PYG",
        "QAR",
        "RON",
        "RWF",
        "SAR",
        "SEK",
        "SGD",
        "THB",
        "TND",
        "TRY",
        "TWD",
        "UGX",
        "USD",
        "VND",
        "VUV",
        "XAF",
        "XOF",
        "XPF",
        "ZAR",
    }
)
_ZERO_DECIMALS = frozenset(
    {
        "BIF",
        "CLP",
        "DJF",
        "GNF",
        "ISK",
        "JPY",
        "KMF",
        "KRW",
        "PYG",
        "RWF",
        "UGX",
        "VND",
        "VUV",
        "XAF",
        "XOF",
        "XPF",
    }
)
_THREE_DECIMALS = frozenset({"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"})

_SYM = r"US\$|CA\$|C\$|AU\$|A\$|NZ\$|HK\$|S\$|[$€£¥]"
_AMOUNT = (
    r"(?:[ \t]*\(\s*(?P<paren>[A-Za-z]{3})\s*\))?"
    r"(?:[ \t]*[:=]?[ \t]*|[ \t]*\n[ \t]*)"
    r"(?P<neg>-[ \t]*)?"
    r"(?:"
    rf"(?P<lead_code>[A-Za-z]{{3}})[ \t]*(?P<lead_sym>{_SYM})?[ \t]*(?P<lead_num>\d[\d,.]*)"
    rf"|(?P<sym>{_SYM})[ \t]*(?P<sym_num>\d[\d,.]*)(?:[ \t]+(?P<sym_trail>[A-Za-z]{{3}})\b)?"
    r"|(?P<bare_num>\d[\d,.]*)[ \t]+(?P<trail_code>[A-Za-z]{3})\b"
    r")"
    r"(?![.,\d])"
    rf"(?!(?:[ \t]*[-–][ \t]*(?:{_SYM}|\d)))"
)
_EXPLICIT_LABEL = re.compile(
    r"(?<![A-Za-z-])\b(?:grand\s+total|order\s+total|amount\s+charged|amount\s+paid"
    r"|total\s+charged|total\s+paid)\b" + _AMOUNT,
    re.IGNORECASE,
)
_STANDALONE_TOTAL = re.compile(
    r"(?<![A-Za-z-])(?<!sub\s)(?<!sub-)\btotal\b" + _AMOUNT,
    re.IGNORECASE,
)
_NUMBER = re.compile(r"^(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<frac>\d{1,3}))?$")
_REFUND_NOTE = (
    "You can ask the merchant for a refund of the difference, cancel the order, or dispute "
    "the charge."
)


def charged_total(text: str, *, default_currency: str) -> Json | None:
    """Parse the charged total from confirmation page `text`; None when missing or ambiguous."""
    if not text:
        return None
    allowed = _CURRENCIES | {default_currency.upper()}
    for pattern in (_EXPLICIT_LABEL, _STANDALONE_TOTAL):
        parsed = _matches(pattern, text, default_currency.upper(), allowed)
        if not parsed:
            continue
        keys = {(int(each["amount_minor"]), str(each["currency"])) for each in parsed}
        return parsed[0] if len(keys) == 1 else None
    return None


def mismatch(approved: Json, snapshot: str, *, title: str = "") -> tuple[Json, str] | None:
    """When confirmation page text names a charged total that differs from `approved`, return
    `(charged_amount, warning_text)`; None when it matches or cannot be parsed."""
    approved_currency = str(approved["currency"]).upper()
    approved_minor = int(approved["amount_minor"])
    charged = charged_total(snapshot, default_currency=approved_currency)
    if charged is None and title:
        charged = charged_total(title, default_currency=approved_currency)
    if charged is None:
        return None
    charged_currency = str(charged["currency"]).upper()
    charged_minor = int(charged["amount_minor"])
    if charged_minor == approved_minor and charged_currency == approved_currency:
        return None
    if charged_currency == approved_currency:
        diff_minor = charged_minor - approved_minor
        diff = money.money(abs(diff_minor), charged_currency)["display"]
        direction = "more" if diff_minor > 0 else "less"
        warning = (
            f"Warning: the confirmation page shows {charged['display']}, which is {diff} "
            f"{direction} than the approved {approved['display']}. {_REFUND_NOTE}"
        )
    else:
        warning = (
            f"Warning: the confirmation page shows {charged['display']} ({charged_currency}), "
            f"which differs from the approved {approved['display']} ({approved_currency}). "
            f"{_REFUND_NOTE}"
        )
    return charged, warning


def _matches(
    pattern: re.Pattern[str], text: str, default_currency: str, allowed: frozenset[str]
) -> list[Json]:
    parsed: list[Json] = []
    for match in pattern.finditer(text):
        amount = _parse_match(match, default_currency, allowed)
        if amount is not None:
            parsed.append(amount)
    return parsed


def _parse_match(
    match: re.Match[str], default_currency: str, allowed: frozenset[str]
) -> Json | None:
    raw_number = match.group("lead_num") or match.group("sym_num") or match.group("bare_num")
    currency = None if match.group("neg") else _currency(match, default_currency, allowed)
    checked = _NUMBER.fullmatch(raw_number) if raw_number and currency else None
    if (
        checked is None
        or currency is None
        or len(checked.group("frac") or "") > _decimals(currency)
    ):
        return None
    try:
        return money.from_major(raw_number.replace(",", ""), currency)
    except ArithmeticError:
        return None


def _currency(match: re.Match[str], default_currency: str, allowed: frozenset[str]) -> str | None:
    for group in ("lead_code", "sym_trail", "trail_code", "paren"):
        raw = match.group(group)
        if raw and raw.upper() in allowed:
            return raw.upper()
    if match.group("lead_code") or match.group("trail_code"):
        return None
    symbol = match.group("lead_sym") or match.group("sym")
    if not symbol:
        return None
    if symbol == "$":
        return default_currency if default_currency in _DOLLAR_CURRENCIES else "USD"
    return _PREFIX_SYMBOLS.get(symbol.upper())


def _decimals(currency: str) -> int:
    if currency in _ZERO_DECIMALS:
        return 0
    if currency in _THREE_DECIMALS:
        return 3
    return 2
