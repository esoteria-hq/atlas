"""What work is worth, worked out from the deals on the Rolodex's company pages and never by the
model."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from typing import Literal, cast

from atlas.store import rolodex_history, rolodex_pages, rolodex_people
from atlas.store.rolodex_people import Deal, Listing

type Book = Literal["grow", "save"]


def book_named(word: object) -> Book | None:
    return "grow" if word == "grow" else "save" if word == "save" else None


type SaidBy = Literal["atlas", "rep"]

_GROWING = re.compile(
    r"expan|upsell|up-sell|upgrade|cross-?sell|add-?on",
    re.IGNORECASE,
)
_KEEPING = re.compile(
    r"renew|retention|retain|existing customer",
    re.IGNORECASE,
)
_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£"}
_MAIN_CURRENCY = "USD"
_SOURCE_CHARS = 80


@dataclass(frozen=True)
class Worth:
    """What some work is worth. `deal_id` is a key like `companies/<slug>.md#<deal name>`, None
    for the user's own figure; the amount is whole cents of its currency (ISO 4217)."""

    deal_id: str | None
    amount_cents: int
    currency: str
    book: Book
    basis: str
    how: str
    source: str | None
    by: SaidBy = "atlas"


def book_of(name: str, crm_stage: str | None, *, customer: bool) -> Book:
    if _GROWING.search(name) or (crm_stage and _GROWING.search(crm_stage)):
        return "grow"
    if customer or _KEEPING.search(name) or (crm_stage and _KEEPING.search(crm_stage)):
        return "save"
    return "grow"


def book_of_deal(deal: Deal, every: Sequence[Deal]) -> Book:
    """The book `deal` is in among `every` deal: Save when another deal with its company was
    won."""
    customer = any(
        other.company == deal.company and other.key != deal.key and other.stage == "won"
        for other in every
    )
    return book_of(deal.name, deal.crm_stage, customer=customer)


def worth_of_people(
    person_paths: Sequence[str],
    *,
    zone: tzinfo = UTC,
    listing: Listing | None = None,
) -> Worth | None:
    """The largest open deal with an amount any of these people is on; None when none is.
    Amounts compare only within one currency: USD when any deal is in it, else the newest deal's.
    `listing` is the caller's own, when it has read one."""
    listing = listing or Listing()
    every = listing.deals
    reached = rolodex_people.deals_of(person_paths, every)
    updated = {page.path: page.updated for page in listing.companies}
    order = {deal.key: i for i, deal in enumerate(every)}
    newest = sorted(
        reached,
        key=lambda deal: (updated.get(deal.company, ""), order.get(deal.key, 0)),
        reverse=True,
    )
    return largest_worth(newest, every, zone=zone)


def worth_of_deal(key: str, *, zone: tzinfo = UTC) -> Worth | None:
    """The worth of the deal `key` names while it is open with an amount; else None."""
    every = rolodex_people.deals()
    deal = next((deal for deal in every if deal.key == key), None)
    return _worth(deal, every, zone) if deal is not None and _in_play(deal) else None


def largest_worth(
    deals: Iterable[Deal], every: Sequence[Deal], *, zone: tzinfo = UTC
) -> Worth | None:
    """The worth of the largest of `deals` that is open with an amount, among `every` deal; None
    when none is. Amounts compare only within one currency: USD when any is in it, else the
    first's."""
    priced = [deal for deal in deals if _in_play(deal)]
    if not priced:
        return None
    currencies = {deal.currency for deal in priced}
    currency = _MAIN_CURRENCY if _MAIN_CURRENCY in currencies else priced[0].currency
    largest = max(
        (deal for deal in priced if deal.currency == currency), key=lambda deal: deal.amount or 0
    )
    return _worth(largest, every, zone)


def people_reached(handles: Sequence[str]) -> list[str]:
    """The person pages behind these emails and phones (a phone also by its last ten digits),
    each once, in the order given; anything else reaches nobody."""
    found: list[str] = []
    for handle in handles:
        page = rolodex_people.page_for_address(handle)
        path = page.path if page is not None and page.kind == "person" else _with_phone(handle)
        if path is not None and path not in found:
            found.append(path)
    return found


def amount_words(cents: int, currency: str) -> str:
    """ "$40,000", "€12,000", "9,500 CHF": whole units, as the app shows them."""
    whole = f"{round(cents / 100):,}"
    symbol = _SYMBOLS.get(currency)
    return f"{symbol}{whole}" if symbol else f"{whole} {currency}"


def _in_play(deal: Deal) -> bool:
    return deal.open and deal.amount is not None and deal.amount > 0 and deal.currency is not None


def _worth(deal: Deal, every: Sequence[Deal], zone: tzinfo) -> Worth:
    code = (deal.currency or _MAIN_CURRENCY).upper()
    cents = round((deal.amount or 0) * 100)
    at = deal.crm_stage or deal.stage.capitalize()
    how = f"{deal.company_name}'s open deal, {amount_words(cents, code)} at {at}"
    source, day = _read_where(deal, zone)
    if source is not None:
        how += f", read from {source}" + (f" on {day.day} {day:%b}" if day else "")
    return Worth(
        deal_id=deal.key,
        amount_cents=cents,
        currency=code,
        book=book_of_deal(deal, every),
        basis=deal.name,
        how=how,
        source=source,
    )


def _read_where(deal: Deal, zone: tzinfo) -> tuple[str | None, datetime | None]:
    note = _note(deal.source) if deal.source else None
    if note is not None:
        first = next((each for each in note.text.splitlines() if each.strip("# \t")), "")
        named = first.strip("# \t")[:_SOURCE_CHARS] or deal.source
        written = rolodex_history.history(note.path, limit=1)
        day = datetime.fromisoformat(written[0].at).astimezone(zone) if written else None
        return named, day
    if deal.crm is not None:
        return "your CRM", None
    return None, None


def _note(source: str) -> rolodex_pages.Page | None:
    if not source.startswith("raw/"):
        return None
    try:
        return rolodex_pages.read(source)
    except rolodex_pages.Refused:
        return None


def _with_phone(handle: str) -> str | None:
    digits = re.sub(r"\D", "", handle)
    if "@" in handle or len(digits) < 10:
        return None
    for page in rolodex_pages.listed("person"):
        for held in cast("list[object]", page.top.get("handles") or []):
            phone = _phone_of(held)
            if phone is not None and re.sub(r"\D", "", phone)[-10:] == digits[-10:]:
                return page.path
    return None


def _phone_of(handle: object) -> str | None:
    if not isinstance(handle, str) or "@" in handle:
        return None
    if handle.lower().startswith("whatsapp:"):
        return handle.split(":", 1)[1]
    return None if ":" in handle else handle
