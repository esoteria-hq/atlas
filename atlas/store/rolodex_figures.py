"""The figures a Rolodex page's words state, the same however each is spelled ("40000", "40,000",
"40k" are one figure)."""

import re
from decimal import Decimal, InvalidOperation

from atlas.store.rolodex_page_checks import QUOTE
from atlas.store.rolodex_top_block import split_page

FIGURE = re.compile(r"(\d[\d,.:/-]*\d|\d)([kKmM]\b)?")
LINK_TARGET = re.compile(r"\]\([^)]*\)|\[\[[^\]]*\]\]")
_SCALE = {"k": 1_000, "m": 1_000_000}
_MARK_BEFORE = re.compile(r"(?:\b[A-Z]{1,3})?[$€£¥₹]\s?$|\b(?P<code>[A-Z]{3})\s$")
_MARK_AFTER = re.compile(r"\s?(?P<code>[A-Z]{3})\b")
# The ISO 4217 codes in use, so three capitals that name no currency make no sum of money.
_CURRENCIES = frozenset((
    "AED", "AFN", "ALL", "AMD", "ANG", "AOA", "ARS", "AUD", "AWG", "AZN", "BAM", "BBD", "BDT",
    "BGN", "BHD", "BIF", "BMD", "BND", "BOB", "BRL", "BSD", "BTN", "BWP", "BYN", "BZD", "CAD",
    "CDF", "CHF", "CLP", "CNY", "COP", "CRC", "CUP", "CVE", "CZK", "DJF", "DKK", "DOP", "DZD",
    "EGP", "ERN", "ETB", "EUR", "FJD", "FKP", "GBP", "GEL", "GHS", "GIP", "GMD", "GNF", "GTQ",
    "GYD", "HKD", "HNL", "HTG", "HUF", "IDR", "ILS", "INR", "IQD", "IRR", "ISK", "JMD", "JOD",
    "JPY", "KES", "KGS", "KHR", "KMF", "KPW", "KRW", "KWD", "KYD", "KZT", "LAK", "LBP", "LKR",
    "LRD", "LSL", "LYD", "MAD", "MDL", "MGA", "MKD", "MMK", "MNT", "MOP", "MRU", "MUR", "MVR",
    "MWK", "MXN", "MYR", "MZN", "NAD", "NGN", "NIO", "NOK", "NPR", "NZD", "OMR", "PAB", "PEN",
    "PGK", "PHP", "PKR", "PLN", "PYG", "QAR", "RON", "RSD", "RUB", "RWF", "SAR", "SBD", "SCR",
    "SDG", "SEK", "SGD", "SHP", "SLE", "SOS", "SRD", "SSP", "STN", "SVC", "SYP", "SZL", "THB",
    "TJS", "TMT", "TND", "TOP", "TRY", "TTD", "TWD", "TZS", "UAH", "UGX", "USD", "UYU", "UZS",
    "VES", "VND", "VUV", "WST", "XAF", "XCD", "XCG", "XOF", "XPF", "YER", "ZAR", "ZMW", "ZWG",
))  # fmt: skip
_WORD_AFTER = re.compile(r"\s?([A-Za-z]+)")
_MONEY_WORDS = frozenset({"dollars", "euros", "pounds", "bucks"})
_COUNT_WORDS = frozenset({"people", "staff"})


def figures(text: str) -> dict[str, str]:
    """The figures a page's body states, each by its value and as the page spells it, never where
    its links point."""
    words = LINK_TARGET.sub(" ", split_page(text)[1])
    found: dict[str, str] = {}
    for match in FIGURE.finditer(words):
        spelled = match.group(0).rstrip(".,:/-")
        found.setdefault(value(match.group(1).rstrip(".,:/-"), match.group(2)), spelled)
    return found


def value(digits: str, scale: str | None) -> str:
    """A figure's value, the same however it is spelled: thousands marks dropped, and a k or m
    multiplied out ("40,000", "40.000,00", "40000" and "40k" are one figure; a date stays as
    written)."""
    marks = _marks(digits)
    if marks is None:
        return digits
    thousands, decimal = marks
    plain = digits.replace(thousands, "").replace(decimal, ".") if thousands else digits
    number = float(plain) * _SCALE.get((scale or "").lower(), 1)
    return f"{number:.2f}".rstrip("0").rstrip(".")


def respelled(body: str, was: object, now: object, currency: str | None = None) -> str:
    """`body` with each sum of money that states the amount `was` saying `now` instead, spelled
    as it was ("US$40,000" reads "US$30,000"); with `currency`, the sum reads as the new figure
    and that code. A count, a date or a quote that happens to match stays."""
    old, new = _decimal(was), _decimal(now)
    if old is None or new is None or old == new:
        return body
    target = value(str(old), None)
    kept = [match.span() for match in (*LINK_TARGET.finditer(body), *QUOTE.finditer(body))]
    parts: list[str] = []
    at = 0
    for match in FIGURE.finditer(body):
        (start, end), (digits, scale) = match.span(), match.groups()
        if value(digits, scale) != target or any(a <= start < b for a, b in kept):
            continue
        before = _currency_mark(_MARK_BEFORE.search(body, at, start))
        after = _currency_mark(_MARK_AFTER.match(body, end))
        if not (before or after or (scale and not _counts(body, end))):
            continue
        if currency is None:
            parts += [body[at:start], _spelled_like(digits, scale, new)]
            at = end
        else:
            said = _spelled_like("0,000", None, new)
            parts += [body[at : before.start() if before else start], f"{said} {currency}"]
            at = after.end() if after else end
    return "".join([*parts, body[at:]])


def _currency_mark(mark: re.Match[str] | None) -> re.Match[str] | None:
    if mark is None:
        return None
    code = mark.group("code")
    return mark if code is None or code in _CURRENCIES else None


def _counts(body: str, end: int) -> bool:
    word = _WORD_AFTER.match(body, end)
    said = word.group(1).lower() if word else ""
    plural = len(said) > 3 and said.endswith("s") and not said.endswith(("ss", "us", "is"))
    return said in _COUNT_WORDS or (plural and said not in _MONEY_WORDS)


def _marks(digits: str) -> tuple[str, str] | None:
    if re.fullmatch(r"\d+(\.\d+)?", digits):
        return "", "."
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", digits):
        return ",", "."
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", digits):
        return ".", ","
    return None


def _spelled_like(digits: str, scale: str | None, amount: Decimal) -> str:
    if scale:
        shown = (amount / _SCALE[scale.lower()]).normalize()
        return f"{shown:f}{scale}"
    thousands, decimal = _marks(digits) or ("", ".")
    places = len(digits.rsplit(decimal, 1)[1]) if decimal in digits else 0
    _, _, fraction = f"{amount.normalize():f}".partition(".")
    cents = max(len(fraction), 2) if fraction else 0
    exact = amount.quantize(Decimal(1).scaleb(-max(places, cents)))
    said = f"{exact:,f}" if thousands else f"{exact:f}"
    return said.translate(str.maketrans(",.", ".,")) if thousands == "." else said


def _decimal(amount: object) -> Decimal | None:
    if isinstance(amount, bool) or not isinstance(amount, int | float | str):
        return None
    try:
        return Decimal(str(amount))
    except InvalidOperation:
        return None
