"""The words of a website button that pays, buys or books, which the floor and the passkey both
read from a website send's card (`browser.send`): a leaf of card words, as `card_recipients` is."""

import re
from decimal import Decimal, InvalidOperation
from typing import Any

# The words of a website button that pays, buys or books, by stem ("Start subscription", "Book
# now"): a website send that presses one pays on the site, so it takes the passkey.
_PAYS = re.compile(
    r"\b(pay\w*|buy\w*|purchas\w*|order\w*|checkout\w*|check\s+out|subscri\w*|upgrad\w*|"
    r"donat\w*|book|books|booking|reserv\w*|renew\w*)\b",
    re.IGNORECASE,
)

# The words of a paying button that stops what is paid ("Cancel subscription", "Cancel order"):
# it starts with the cancel, so a button that only mentions one pays ("Pay $50 cancellation fee",
# "Subscribe, cancel anytime").
_CANCELS = re.compile(r"^\W*cancel\w*\b", re.IGNORECASE)

_CODES = r"USD|EUR|GBP|CAD|AUD|NZD|CHF|JPY|INR|SGD|HKD|SEK|NOK|DKK|MXN|BRL|ZAR"
_NUMBER = r"\d(?:[\d,.  ]*\d)?"
# An amount of money as a page writes it: a symbol or code before the number ("$1,200",
# "US$ 49.99", "EUR 20") or after it ("49,00 €", "1.200 EUR").
_MONEY = re.compile(
    rf"(?:\b[A-Z]{{1,2}})?[$€£¥₹]\s?{_NUMBER}|\b(?:{_CODES})\s?{_NUMBER}"
    rf"|{_NUMBER}\s?(?:[€£]|\b(?:{_CODES})\b)"
)


def site_pays(payload: dict[str, Any]) -> bool:
    """Whether a website send's card presses a button that pays, buys or books."""
    return _PAYS.search(str(payload.get("button") or "")) is not None


def site_cancels(payload: dict[str, Any]) -> bool:
    """Whether a website send's paying button cancels what is paid, so no amount is owed: it
    starts with the cancel and names no amount, which a fee for cancelling would."""
    button = str(payload.get("button") or "")
    return _CANCELS.search(button) is not None and _MONEY.search(button) is None


def site_amount(payload: dict[str, Any]) -> str | None:
    """The amount a website send's Pay button pays, as the page writes it: the one the button
    says ("Pay $1,200": "$1,200"), else, for a button that names none ("Pay now"), the one its
    page's total line says; None when that names none, or more than one, so none is guessed. A
    cancel's page total is what was paid, never what it pays."""
    button = str(payload.get("button") or "")
    if _MONEY.search(button) or site_cancels(payload):
        return amount_in(button)
    return amount_in(str(payload.get("total") or ""))


def site_total(payload: dict[str, Any]) -> str | None:
    """The total the page around a website send's Pay button names, when it is another amount
    than the button says (the button "Pay $1,200", the page "Total due today $1,296.00":
    "$1,296.00"); None when the page names none, or the amount paid (`site_amount`), or the
    button cancels, whose page's total is what was paid, never what it pays."""
    total = amount_in(str(payload.get("total") or ""))
    if (
        total is None
        or site_cancels(payload)
        or _value(total) == _value(site_amount(payload) or "")
    ):
        return None
    return total


def _value(amount: str) -> tuple[str, Decimal | None]:
    """An amount as its currency's mark and its number, so "$1,200" and "$1,200.00" are one: a
    separator followed by exactly two digits at the end is the decimal point."""
    mark = re.sub(r"[\d,.\s\u00a0]", "", amount)
    digits = re.sub(r"[^\d,.]", "", amount)
    whole, cents = digits, ""
    if len(digits) > 3 and digits[-3] in ",.":
        whole, cents = digits[:-3], digits[-2:]
    try:
        return mark, Decimal(re.sub(r"[,.]", "", whole) + "." + (cents or "0"))
    except InvalidOperation:
        return mark, None


def number_of(amount: str) -> Decimal | None:
    """The number an amount of money names, whatever its separators ("$1,200.00": 1200)."""
    return _value(amount)[1]


def amount_in(words: str) -> str | None:
    """The one amount of money `words` name, as they write it; None for none or several."""
    found = {" ".join(each.split()) for each in _MONEY.findall(words)}
    return found.pop() if len(found) == 1 else None
