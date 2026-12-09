"""Numeric literals retained in financial source passages, without unit or currency conversion."""

import re
from collections.abc import Iterable
from decimal import Decimal

_CURRENCY_PREFIX = r"[$€£¥₹]"
_CURRENCY_WORD = r"(?:USD|EUR|GBP|JPY|INR|CAD|AUD|CHF|dollars?|euros?|pounds?|rupees?|yen|francs?)"
_SCALED = (
    (re.compile(r"(?<!\w)(\d+(?:\.\d+)?)\s*(?:k|thousand)\b", re.IGNORECASE), Decimal(1_000)),
    (
        re.compile(
            rf"(?:{_CURRENCY_PREFIX}\s*(\d+(?:\.\d+)?)\s*m\b"
            rf"|(?<!\w)(\d+(?:\.\d+)?)\s*m\s+{_CURRENCY_WORD}\b"
            r"|(?<!\w)(\d+(?:\.\d+)?)\s*million\b)",
            re.IGNORECASE,
        ),
        Decimal(1_000_000),
    ),
    (
        re.compile(
            rf"(?:{_CURRENCY_PREFIX}\s*(\d+(?:\.\d+)?)\s*(?:bn|b)\b"
            rf"|(?<!\w)(\d+(?:\.\d+)?)\s*(?:bn|b)\s+{_CURRENCY_WORD}\b"
            r"|(?<!\w)(\d+(?:\.\d+)?)\s*(?:bn|billion)\b)",
            re.IGNORECASE,
        ),
        Decimal(1_000_000_000),
    ),
)


def numbers_in(passages: Iterable[str]) -> set[Decimal]:
    """Read exact decimal magnitudes (including k/thousand, million, billion shorthand); separators
    are ignored, inferred quantities are excluded."""
    found: set[Decimal] = set()
    for passage in passages:
        clean = passage.replace(",", "")
        for n in re.findall(r"\d+(?:\.\d+)?", clean):
            found.add(Decimal(n))
        for pattern, factor in _SCALED:
            for match in pattern.finditer(clean):
                number = next((group for group in match.groups() if group is not None), None)
                if number is not None:
                    found.add(Decimal(number) * factor)
    return found


def minor_units_in(passages: Iterable[str], value: Decimal) -> bool:
    """Bind hundredths to this literal, either adjacent units or a denominated JSON field."""
    literal = r"(\d+(?:\.\d+)?)"
    units = r"(?:cents?\b|minor[_ -]?units?\b)"
    patterns = (
        literal + r"\s*" + units,
        r'["\']?\b[\w-]*(?:_cents|minor[_ -]?units?)["\']?\s*[:=]\s*["\']?' + literal,
    )
    return any(
        Decimal(matched) == value
        for passage in passages
        for pattern in patterns
        for matched in re.findall(pattern, passage.replace(",", ""), re.IGNORECASE)
    )
