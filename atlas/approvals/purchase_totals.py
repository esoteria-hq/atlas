"""Checkout verification and post-charge total check: verify the live checkout page's store,
total, shipping address, and item prices before paying, and parse the charged total from a
confirmation page afterwards."""

import re
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import urlsplit

from publicsuffixlist import PublicSuffixList

from atlas.integrations import money
from atlas.integrations.cloud_computer_checkout import (
    HandedBackCause,
    handed_back_explanation,
)

type Json = dict[str, Any]

_PUBLIC_SUFFIXES = PublicSuffixList()
_SHIPPING_LINE = re.compile(
    r"(?:ship(?:ping)?\s+(?:to|address)|deliver(?:y)?\s+(?:to|address))\s*[:\-]?\s*(.+)",
    re.IGNORECASE,
)
_ITEM_PRICE_LABEL = re.compile(
    r"(?:item\s+price|unit\s+price)",
    re.IGNORECASE,
)
_TOKEN = re.compile(r"[a-z0-9]+")
_ADDRESS_STOPWORDS = frozenset(
    {
        "apt",
        "ave",
        "avenue",
        "blvd",
        "boulevard",
        "dr",
        "drive",
        "fl",
        "floor",
        "ln",
        "lane",
        "rd",
        "road",
        "st",
        "ste",
        "street",
        "suite",
        "unit",
        "us",
        "usa",
    }
)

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
_CURRENCY_ALT = "|".join(sorted(_CURRENCIES))
_INLINE_AMOUNT = re.compile(
    r"(?P<neg>-[ \t]*)?"
    r"(?:"
    rf"\b(?P<lead_code>{_CURRENCY_ALT})[ \t]*(?P<lead_sym>{_SYM})?[ \t]*(?P<lead_num>\d[\d,.]*)"
    rf"|(?P<sym>{_SYM})[ \t]*(?P<sym_num>\d[\d,.]*)(?:[ \t]+(?P<sym_trail>[A-Za-z]{{3}})\b)?"
    r"|(?P<bare_num>\d[\d,.]*)[ \t]+(?P<trail_code>[A-Za-z]{3})\b"
    r")"
    r"(?![.,\d])"
    rf"(?!(?:[ \t]*[-–][ \t]*(?:{_SYM}|\d)))",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CheckoutCheckFailure:
    """Why a live checkout verification handed control back to the user before paying."""

    cause: HandedBackCause
    detail: str
    explanation: str

    def problem(self, *, suffix: str = "Nothing was charged.") -> str:
        text = self.detail.rstrip(".")
        reason = f"{text}: {self.explanation}." if self.explanation not in text else f"{text}."
        return f"{reason} {suffix}".strip()


def store_domain(url: str) -> str:
    """Normalize an http(s) URL to its store domain (`www.fellow.com` and `checkout.fellow.com`
    both become `fellow.com`, while `shop-a.myshopify.com` keeps its shop subdomain). Empty string
    when `url` has no http(s) host."""
    written = url.strip()
    if not written:
        return ""
    try:
        parts = urlsplit(written)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ""
    host = parts.hostname.strip().lower().rstrip(".")
    if not host:
        return ""
    registrable = _PUBLIC_SUFFIXES.privatesuffix(host)
    return registrable or host.removeprefix("www.")


def verify_checkout_page(
    payload: Json,
    *,
    page_url: str,
    snapshot: str,
    title: str = "",
    require_all: bool = False,
) -> CheckoutCheckFailure | None:
    """Verify the live checkout page's store, total, shipping address, and item prices against
    `payload`. Returns the first `CheckoutCheckFailure` found, or None when clear."""
    if failure := _check_store(payload, page_url):
        return failure
    if failure := _check_total(payload, snapshot, title, require_present=require_all):
        return failure
    if failure := _check_shipping_address(payload, snapshot, require_present=require_all):
        return failure
    if failure := _check_item_prices(payload, snapshot, require_present=require_all):
        return failure
    return None


def _failure(cause: HandedBackCause, detail: str) -> CheckoutCheckFailure:
    return CheckoutCheckFailure(
        cause=cause, detail=detail, explanation=handed_back_explanation(cause)
    )


def _check_store(payload: Json, page_url: str) -> CheckoutCheckFailure | None:
    page_domain = store_domain(page_url)
    if not page_domain:
        return None
    expected: list[str] = []
    merchant_domain = store_domain(str(payload.get("merchant_url") or ""))
    if merchant_domain:
        expected.append(merchant_domain)
    checkout = payload.get("checkout")
    if isinstance(checkout, dict):
        checkout_domain = store_domain(str(cast(Json, checkout).get("url") or ""))
        if checkout_domain and checkout_domain not in expected:
            expected.append(checkout_domain)
    if not expected or page_domain in expected:
        return None
    return _failure(
        "store",
        f"Checkout page is on {page_domain}, not {expected[0]}",
    )


def _check_total(
    payload: Json, snapshot: str, title: str, *, require_present: bool
) -> CheckoutCheckFailure | None:
    approved = cast(Json, payload["amount"])
    approved_currency = str(approved["currency"]).upper()
    approved_minor = int(approved["amount_minor"])
    live = charged_total(snapshot, default_currency=approved_currency)
    if live is None and title:
        live = charged_total(title, default_currency=approved_currency)
    if live is None:
        if require_present:
            return _failure("checkout_total", "Checkout total is not visible on the page")
        return None
    live_currency = str(live["currency"]).upper()
    live_minor = int(live["amount_minor"])
    if live_currency != approved_currency:
        return _failure(
            "checkout_total",
            f"Checkout currency changed from {approved_currency} to {live_currency} "
            f"({live['display']})",
        )
    if live_minor > approved_minor:
        return _failure(
            "checkout_total",
            f"Checkout total rose from {approved['display']} to {live['display']} before payment",
        )
    return None


def _check_shipping_address(
    payload: Json, snapshot: str, *, require_present: bool
) -> CheckoutCheckFailure | None:
    expected = str(payload.get("ship_to") or "").strip()
    if not expected:
        return None
    shown_lines = [match.group(1).strip() for match in _SHIPPING_LINE.finditer(snapshot)]
    if not shown_lines:
        if require_present:
            return _failure(
                "checkout_address",
                f"Shipping address for {expected} is not shown on the checkout page",
            )
        return None
    combined = " ".join(shown_lines)
    if not _address_matches(expected, combined):
        return _failure(
            "checkout_address",
            f"Checkout shipping address didn't match {expected}",
        )
    return None


def _address_matches(expected: str, shown: str) -> bool:
    expected_tokens = _address_tokens(expected)
    if not expected_tokens:
        return True
    shown_tokens = _address_tokens(shown)
    if not shown_tokens:
        return False
    expected_numbers = {tok for tok in expected_tokens if any(ch.isdigit() for ch in tok)}
    if expected_numbers and not expected_numbers.issubset(shown_tokens):
        return False
    overlap = len(expected_tokens & shown_tokens)
    return overlap >= min(2, len(expected_tokens))


def _address_tokens(text: str) -> set[str]:
    return {
        token
        for token in _TOKEN.findall(text.casefold())
        if len(token) >= 2 and token not in _ADDRESS_STOPWORDS
    }


def _check_item_prices(
    payload: Json, snapshot: str, *, require_present: bool
) -> CheckoutCheckFailure | None:
    raw_items = payload.get("line_items")
    if not isinstance(raw_items, list):
        return None
    approved_amount = cast(Json, payload["amount"])
    default_currency = str(approved_amount["currency"]).upper()
    allowed = _CURRENCIES | {default_currency}
    lines = snapshot.splitlines()
    for raw in cast(list[object], raw_items):
        if not isinstance(raw, dict):
            continue
        item = cast(Json, raw)
        name = str(item.get("name") or "").strip()
        unit = item.get("unit_amount")
        if not name or not isinstance(unit, dict):
            continue
        unit_obj = cast(Json, unit)
        unit_currency = str(unit_obj["currency"]).upper()
        unit_minor = int(unit_obj["amount_minor"])
        live_price = _item_price_on_page(lines, name, unit_currency, allowed)
        if live_price is None:
            if require_present:
                return _failure(
                    "checkout_item",
                    f"Item price for {name} is not visible on the checkout page",
                )
            continue
        live_currency = str(live_price["currency"]).upper()
        live_minor = int(live_price["amount_minor"])
        if live_currency != unit_currency:
            return _failure(
                "checkout_item",
                f"Item currency for {name} changed from {unit_currency} to {live_currency}",
            )
        if live_minor > unit_minor:
            return _failure(
                "checkout_item",
                f"Item price for {name} rose from {unit_obj['display']} to {live_price['display']}",
            )
    return None


def _item_price_on_page(
    lines: list[str], item_name: str, default_currency: str, allowed: frozenset[str]
) -> Json | None:
    needle = item_name.casefold()
    for index, line in enumerate(lines):
        if needle not in line.casefold() and not _ITEM_PRICE_LABEL.search(line):
            continue
        candidates = _inline_amounts(line, default_currency, allowed)
        if not candidates and index + 1 < len(lines) and needle in line.casefold():
            next_line = lines[index + 1]
            if not _STANDALONE_TOTAL.search(next_line) and not _EXPLICIT_LABEL.search(next_line):
                candidates = _inline_amounts(next_line, default_currency, allowed)
        if candidates:
            return candidates[-1]
    return None


def _inline_amounts(text: str, default_currency: str, allowed: frozenset[str]) -> list[Json]:
    parsed: list[Json] = []
    for match in _INLINE_AMOUNT.finditer(text):
        amount = _parse_inline_match(match, default_currency, allowed)
        if amount is not None:
            parsed.append(amount)
    return parsed


def _parse_inline_match(
    match: re.Match[str], default_currency: str, allowed: frozenset[str]
) -> Json | None:
    raw_number = match.group("lead_num") or match.group("sym_num") or match.group("bare_num")
    if match.group("neg") or not raw_number:
        return None
    currency: str | None = None
    for group in ("lead_code", "sym_trail", "trail_code"):
        raw = match.group(group)
        if raw and raw.upper() in allowed:
            currency = raw.upper()
            break
    if currency is None:
        if match.group("lead_code") or match.group("trail_code"):
            return None
        symbol = match.group("lead_sym") or match.group("sym")
        if not symbol:
            return None
        currency = (
            default_currency
            if symbol == "$" and default_currency in _DOLLAR_CURRENCIES
            else ("USD" if symbol == "$" else _PREFIX_SYMBOLS.get(symbol.upper()))
        )
    checked = _NUMBER.fullmatch(raw_number) if currency else None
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
