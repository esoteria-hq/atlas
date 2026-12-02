"""The figures a Rolodex page's words state, the same however each is spelled ("40000", "40,000",
"40k" are one figure): which a change replaced (`rolodex_still_said`), and a deal's amount said
again in the words of its page, its people's pages and the index when code changes it
(`respelled`; live 2026-11-07 Acme's Deals read $30,000 while its words still said "for
US$40,000")."""

import re
from decimal import Decimal, InvalidOperation

from atlas.store.rolodex_page_checks import QUOTE
from atlas.store.rolodex_top_block import split_page

# A figure as a page writes it: digits with the separators an amount or date carries, and a
# thousand or million said as k or m.
FIGURE = re.compile(r"(\d[\d,.:/-]*\d|\d)([kKmM]\b)?")
# Where a link points, which names a file rather than stating a fact.
LINK_TARGET = re.compile(r"\]\([^)]*\)|\[\[[^\]]*\]\]")
_SCALE = {"k": 1_000, "m": 1_000_000}
# A currency said beside a figure: a sign or a code before it ("US$", "$", "USD "), a code after.
_MARK_BEFORE = re.compile(r"(?:\b[A-Z]{1,3})?[$€£¥₹]\s?$|\b(?P<code>[A-Z]{3})\s$")
_MARK_AFTER = re.compile(r"\s?(?P<code>[A-Z]{3})\b")
# The ISO 4217 codes in use, so three capitals that name no currency ("PO 40000 IBM units",
# "ARR 40000") make no sum of money; no dependency carries the list.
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
# The word after a figure, which says what a figure in thousands counts when it counts something.
_WORD_AFTER = re.compile(r"\s?([A-Za-z]+)")
_MONEY_WORDS = frozenset({"dollars", "euros", "pounds", "bucks"})
_COUNT_WORDS = frozenset({"people", "staff"})


def figures(text: str) -> dict[str, str]:
    """The figures a page's words state, each by its value and as the page spells it: its
    body's, never its top block's bookkeeping (when it was updated) or where its links point."""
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
    as it was ("US$40,000" reads "US$30,000", "$40k" "$30k"); with `currency` when the amount's
    currency changed, the sum reads as the new figure and that code ("30,000 EUR"). A sum of
    money is a figure beside a currency (a sign, or an ISO 4217 code), or one said in thousands
    or millions that no unit word follows ("a 40k pilot", "40k at Proposal"): a count ("40000
    staff", "40k seats", "PO 40000 IBM units") or a date that happens to match stays, and so does
    a quote, which keeps what its speaker said."""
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
    """`mark` when it says a currency: a sign, or a code ISO 4217 has."""
    if mark is None:
        return None
    code = mark.group("code")
    return mark if code is None or code in _CURRENCIES else None


def _counts(body: str, end: int) -> bool:
    """Whether the figure ending at `end` counts something: a unit word follows it ("40k seats",
    "45k emails a month", "40k staff"), where a sum stands as the amount ("a 40k pilot", "40k at
    Proposal", "40k ARR", "40k euros")."""
    word = _WORD_AFTER.match(body, end)
    said = word.group(1).lower() if word else ""
    plural = len(said) > 3 and said.endswith("s") and not said.endswith(("ss", "us", "is"))
    return said in _COUNT_WORDS or (plural and said not in _MONEY_WORDS)


def _marks(digits: str) -> tuple[str, str] | None:
    """A figure's thousands mark ("" for none) and decimal mark: "40,000.50" the English way,
    "40.000,50" the European way, a lone "." a decimal mark; None for what is no number (a date,
    a list)."""
    if re.fullmatch(r"\d+(\.\d+)?", digits):
        return "", "."
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", digits):
        return ",", "."
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", digits):
        return ".", ","
    return None


def _spelled_like(digits: str, scale: str | None, amount: Decimal) -> str:
    """`amount` as the page spelled the figure it replaces: in thousands or millions, with its
    thousands and decimal marks, to as many places, or to cents when the amount has cents the
    spelling lacks (the user's $30,500.50 never reads $30,500)."""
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
