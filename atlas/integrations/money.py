"""Money as Atlas shows it: an amount in the currency's minor units, its ISO 4217 code and a
display string with the currency's own decimals, so $5,000.00 never reads as 500000; and a
provider's answer with every amount it gives put in that shape, whether in minor units with its
currency (`{"amount": 500000, "currency": "USD"}`, as Brex and Stripe write money) or as a number
of whole units in fields the provider names, all in one currency (Mercury's dollars), or as minor
units in fields the provider names beside the object's own `currency` (Stripe's `amount_due` and
`currency: "jpy"`); and an amount written either way (`from_major`, `as_major`: Ramp takes and
gives whole units)."""

from collections.abc import Collection
from decimal import Decimal
from typing import Any, cast

type Json = dict[str, Any]

# ISO 4217 currencies whose minor unit isn't a hundredth.
_DECIMALS = {
    **dict.fromkeys(
        ("BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG", "RWF", "UGX", "VND", "VUV",
         "XAF", "XOF", "XPF"),
        0,
    ),
    **dict.fromkeys(("BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"), 3),
}  # fmt: skip
_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}


def money(amount_minor: int, currency: str) -> Json:
    """`{amount_minor, currency, display}`: 500000 USD displays as "$5,000.00", 1250 CAD as
    "12.50 CAD", -999 USD as "-$9.99"."""
    code = currency.upper()
    decimals = _DECIMALS.get(code, 2)
    whole = f"{abs(amount_minor) / 10**decimals:,.{decimals}f}"
    sign = "-" if amount_minor < 0 else ""
    symbol = _SYMBOLS.get(code)
    display = f"{sign}{symbol}{whole}" if symbol else f"{sign}{whole} {code}"
    return {"amount_minor": amount_minor, "currency": code, "display": display}


def in_minor_units(answer: object) -> Any:
    """`answer` with each object holding exactly an integer `amount` and a `currency` code made
    `money`'s shape, at any depth; everything else as it was."""
    if isinstance(answer, list):
        return [in_minor_units(item) for item in cast(list[object], answer)]
    if not isinstance(answer, dict):
        return answer
    given = cast(Json, answer)
    amount, currency = given.get("amount"), given.get("currency")
    if (
        set(given) == {"amount", "currency"}
        and isinstance(amount, int)
        and not isinstance(amount, bool)
        and isinstance(currency, str)
        and len(currency) == 3
    ):
        return money(amount, currency)
    return {key: in_minor_units(value) for key, value in given.items()}


def in_major_units(answer: object, fields: Collection[str], currency: str) -> Any:
    """`answer` with each number under one of `fields`, at any depth, read as whole units of
    `currency` (25000.5 USD is $25,000.50) and made `money`'s shape; everything else as it was."""
    if isinstance(answer, list):
        return [in_major_units(item, fields, currency) for item in cast(list[object], answer)]
    if not isinstance(answer, dict):
        return answer
    return {
        key: _major(value, currency)
        if key in fields and _is_number(value)
        else in_major_units(value, fields, currency)
        for key, value in cast(Json, answer).items()
    }


def beside_currency(answer: object, fields: Collection[str]) -> Any:
    """`answer` with each integer under one of `fields`, at any depth, read as minor units of the
    `currency` its object names (`{"amount_due": 500, "currency": "jpy"}` is ¥500) and made
    `money`'s shape; everything else, and amounts in an object naming no currency, as it was."""
    if isinstance(answer, list):
        return [beside_currency(item, fields) for item in cast(list[object], answer)]
    if not isinstance(answer, dict):
        return answer
    given = cast(Json, answer)
    currency = given.get("currency")
    named = isinstance(currency, str) and len(currency) == 3
    return {
        key: money(value, cast(str, currency))
        if named and key in fields and isinstance(value, int) and not isinstance(value, bool)
        else beside_currency(value, fields)
        for key, value in given.items()
    }


def _major(value: int | float, currency: str) -> Json:
    return from_major(str(value), currency)


def from_major(value: str, currency: str) -> Json:
    """`money` of an amount written in whole units of `currency`: "42.5" USD is $42.50. Raises
    ArithmeticError when `value` isn't a finite number."""
    decimals = _DECIMALS.get(currency.upper(), 2)
    amount = Decimal(value)
    if not amount.is_finite():
        # int() of a NaN raises ValueError, which no reader of an amount expects.
        raise ArithmeticError(f"{value!r} is no amount.")
    minor = amount.scaleb(decimals).to_integral_value()
    return money(int(minor), currency)


def as_major(amount_minor: int, currency: str) -> str:
    """An amount in minor units written in whole units of `currency`, as a decimal string with the
    currency's own decimals and no symbol: 18150 USD is "181.50", 500 JPY "500"."""
    decimals = _DECIMALS.get(currency.upper(), 2)
    return f"{Decimal(amount_minor).scaleb(-decimals):.{decimals}f}"


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)
