"""What work is worth, worked out from the deals on the Rolodex's company pages and never by the
model (.scratch/brand-v5/spec.md, Worth; .scratch/rolodex-wiki/spec.md, Features that read the
Rolodex): a deal's book, Save for keeping a customer (a renewal or an expansion by its name or the
CRM's stage, or a deal with a company that has a won deal on its page) and Grow for new business;
and the worth of reaching some people, their largest open deal with an amount (a dollar deal first;
amounts compared only within one currency), with how it was worked out and where the amount was
read. No open deal with an amount is worth nothing: the work is an answer. A deal keeps its own
currency; nothing here converts or adds currencies. No network and no model."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from typing import Literal, cast

from atlas.store import rolodex_history, rolodex_pages, rolodex_people
from atlas.store.rolodex_people import Deal

type Book = Literal["grow", "save"]


def book_named(word: object) -> Book | None:
    """The book a stored or spoken word names ("grow" or "save"); None for any other."""
    return "grow" if word == "grow" else "save" if word == "save" else None


# Whose figure it is: Atlas's, worked out from a deal, or the rep's own word (approval.value).
type SaidBy = Literal["atlas", "rep"]

# The words in a deal's name or its CRM stage that make it the keeping of a customer.
_KEEPING = re.compile(
    r"renew|expan|upsell|up-sell|upgrade|cross-?sell|retention|retain|existing customer|add-?on",
    re.IGNORECASE,
)
_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£"}
# The rep's main currency, whose deals a card's worth prefers to any other's.
_MAIN_CURRENCY = "USD"
# The longest a source note's name runs in a worth's words.
_SOURCE_CHARS = 80


@dataclass(frozen=True)
class Worth:
    """What some work is worth: the deal behind it (its key, `companies/<slug>.md#<deal name>`;
    None for the user's figure on work no deal is behind), its amount in whole cents of its
    currency (ISO 4217), its book, what it rests on in a few words ("Acme pilot"), how it was
    worked out in one sentence, where the amount was read (None when Atlas can't say), and whose
    figure it is."""

    deal_id: str | None
    amount_cents: int
    currency: str
    book: Book
    basis: str
    how: str
    source: str | None
    by: SaidBy = "atlas"


def book_of(name: str, crm_stage: str | None, *, customer: bool) -> Book:
    """Save when the deal keeps a customer (its name or the CRM's stage says renewal, expansion,
    upsell and the like, or `customer`: Atlas saw one won with them before); Grow otherwise."""
    if customer or _KEEPING.search(name) or (crm_stage and _KEEPING.search(crm_stage)):
        return "save"
    return "grow"


def book_of_deal(deal: Deal, every: Sequence[Deal]) -> Book:
    """The book `deal` is in, among `every` deal on the pages: Save when another deal with its
    company was won (`book_of`)."""
    customer = any(
        other.company == deal.company and other.key != deal.key and other.stage == "won"
        for other in every
    )
    return book_of(deal.name, deal.crm_stage, customer=customer)


def worth_of_people(person_paths: Sequence[str], *, zone: tzinfo = UTC) -> Worth | None:
    """What reaching these people (their pages' paths) is worth: the largest open deal with an
    amount any of them is on (`rolodex_people.deals_of`; the newest of equals); None when none is.
    Amounts are compared only within one currency, never across: the user's main currency (USD)
    when any of the deals is in it, else the currency of the newest deal. `zone` dates where the
    amount was read."""
    every = rolodex_people.deals()
    reached = {deal.key: deal for path in person_paths for deal in rolodex_people.deals_of(path)}
    priced = [deal for deal in reached.values() if _in_play(deal)]
    if not priced:
        return None
    newest = _newest_first(priced, every)
    currencies = {deal.currency for deal in priced}
    currency = _MAIN_CURRENCY if _MAIN_CURRENCY in currencies else newest[0].currency
    largest = max(
        (deal for deal in newest if deal.currency == currency),
        key=lambda deal: deal.amount or 0,
    )
    return _worth(largest, every, zone)


def worth_of_deal(key: str, *, zone: tzinfo = UTC) -> Worth | None:
    """What work on the deal `key` names is worth: the deal, while it is open with an amount;
    else None (an old `d_…` id names no deal on the pages)."""
    every = rolodex_people.deals()
    deal = next((deal for deal in every if deal.key == key), None)
    return _worth(deal, every, zone) if deal is not None and _in_play(deal) else None


def people_reached(handles: Sequence[str]) -> list[str]:
    """The person pages behind these email addresses and phone numbers (a phone also by its last
    ten digits), each once, in the order given; anything else (a name) reaches nobody."""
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


def _newest_first(chosen: list[Deal], every: list[Deal]) -> list[Deal]:
    """`chosen`, newest first: a page has no deal's opening date, so the newest is the one on the
    company page written last, and on one page the one listed last."""
    updated = {page.path: page.updated for page in rolodex_pages.listed("company")}
    order = {deal.key: i for i, deal in enumerate(every)}
    return sorted(
        chosen,
        key=lambda deal: (updated.get(deal.company, ""), order.get(deal.key, 0)),
        reverse=True,
    )


def _worth(deal: Deal, every: list[Deal], zone: tzinfo) -> Worth:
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
    """Where the deal's amount was read: its source note by the note's first line, with the day
    Atlas wrote the note; else "your CRM" for a deal linked to one; else nowhere Atlas can say."""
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
    """The source note `source` names; None for another source (the chat, a provider's word)."""
    if not source.startswith("raw/"):
        return None
    try:
        return rolodex_pages.read(source)
    except rolodex_pages.Refused:
        return None


def _with_phone(handle: str) -> str | None:
    """The person page holding a phone that ends in the same ten digits as `handle`."""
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
    """A page's handle as a phone number: a bare number or a WhatsApp one; None for any other."""
    if not isinstance(handle, str) or "@" in handle:
        return None
    if handle.lower().startswith("whatsapp:"):
        return handle.split(":", 1)[1]
    return None if ":" in handle else handle
