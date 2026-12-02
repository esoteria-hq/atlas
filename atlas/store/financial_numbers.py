"""Numeric literals retained in financial source passages, without unit or currency conversion."""

import re
from collections.abc import Iterable
from decimal import Decimal


def numbers_in(passages: Iterable[str]) -> set[Decimal]:
    """Read exact decimal magnitudes; separators are ignored, inferred quantities are excluded."""
    return {
        Decimal(n)
        for passage in passages
        for n in re.findall(r"\d+(?:\.\d+)?", passage.replace(",", ""))
    }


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
