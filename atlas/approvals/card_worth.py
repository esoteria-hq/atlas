"""What a card is worth when it is proposed, by the Rolodex's pages: the people it reaches and
their largest open deal, or the deal a CRM change is on."""

import logging
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime

from atlas import config
from atlas.store import (
    card_worth,
    financial_corrections,
    payment_tags,
    rolodex_history,
    rolodex_people,
)
from atlas.store.approvals import Card, find_card
from atlas.store.card_recipients import recipients
from atlas.store.db import transaction
from atlas.store.rolodex_pages import Refused, edit_day
from atlas.store.rolodex_people import Deal
from atlas.store.worth import (
    Book,
    Worth,
    amount_words,
    people_reached,
    worth_of_deal,
    worth_of_people,
)

logger = logging.getLogger(__name__)

_YOU_SAID_ON = "You said on "
_FORGOT_ON_A_CARD = "Forget my figure, on a card"


class FigureRefused(Exception):
    """The card can't take the user's figure; the message says why, for the user."""


def value(database: sqlite3.Connection, card: Card, *, reaching: Sequence[str] = ()) -> None:
    """Work out the card's worth and keep it with the card. `reaching` is who the card reaches when
    its payload doesn't say."""
    worth = worth_of(card, reaching=reaching)
    if worth is not None:
        card_worth.keep(database, card.id, worth, now=card.created_at)


def say(
    database: sqlite3.Connection,
    card: Card,
    amount_cents: int | None,
    *,
    currency: str | None,
    book: Book | None,
    now: float,
) -> Worth | None:
    """Keep the user's own figure for the card in place of Atlas's and return it; None forgets it.
    Raises FigureRefused for a payment, and for a figure with no currency on a card whose figure
    has none."""
    if payment_tags.pays(card.kind, card.payload):
        raise FigureRefused("A payment has no worth to set.")
    if amount_cents is None:
        card_worth.forget_reps(database, card.id)
        return None
    atlas = card_worth.atlas_figure(database, card.id)
    shown = atlas or card_worth.worth_of_cards(database, [card.id]).get(card.id)
    if not (currency or shown):
        raise FigureRefused(
            "Which currency is that in? Say it with the figure, such as “30k euros” or “30k US"
            " dollars”."
        )
    code = (currency or (shown.currency if shown else "")).upper()
    figure = Worth(
        deal_id=atlas.deal_id if atlas else None,
        amount_cents=amount_cents,
        currency=code,
        book=book or (atlas.book if atlas else "grow"),
        basis=atlas.basis if atlas else "your figure",
        how=f"You said it's worth {amount_words(amount_cents, code)}",
        source="You said",
        by="rep",
    )
    card_worth.keep(database, card.id, figure, now=now)
    return figure


def onto_the_deal(database: sqlite3.Connection, figure: Worth, *, now: float) -> None:
    """Put the user's figure on its deal's Rolodex page, one change Undo there puts back, and keep
    that change with the deal for `forget`. A figure on no deal, one the page already says, or a
    page or deal gone since, changes nothing."""
    if figure.deal_id is None:
        return
    whole, cents = divmod(figure.amount_cents, 100)
    day = datetime.fromtimestamp(now, config.rep_timezone() or UTC).date()
    said = _worth_words(figure)
    try:
        change = rolodex_people.update_deal(
            figure.deal_id,
            why=f"The user said {said}",
            today=edit_day(now),
            by="user",
            amount=figure.amount_cents / 100 if cents else whole,
            currency=figure.currency,
            source=f"{_YOU_SAID_ON}{day.isoformat()}",
        )
    except Refused as refused:
        logger.warning("The user's figure stays off %s: %s", figure.deal_id, refused)
        return
    if change is not None:
        card_worth.keep_deal_change(database, figure.deal_id, change, said)


def forget(database: sqlite3.Connection, card: Card, *, now: float) -> list[Card]:
    """Forget the user's figure for the card and its financial correction. Its deal's page and
    money then say the figure of the newest waiting card that still carries one the user gave for
    that deal; once none does, each change `onto_the_deal` made for it is put back, newest first
    as Undo in History does, but one Undo refuses (the page changed after it some other way).
    Returns the other card whose figure the deal took again, if one did. Raises FigureRefused for
    a payment."""
    figure = card_worth.users_figure(database, card.id)
    _off_the_card(database, card, now=now)
    if figure is None or figure.deal_id is None:
        return []
    remaining = card_worth.users_figures(database, figure.deal_id, waiting=True)
    if remaining:
        return _the_deal_says(database, figure, *remaining[0], now=now)
    for change, said in card_worth.deal_changes(database, figure.deal_id):
        try:
            rolodex_history.undo(
                change,
                by="user",
                why=f"The user took back saying {said}",
                users_word=_FORGOT_ON_A_CARD,
            )
        except Refused as refused:
            logger.warning("The user's figure stays on its deal at %s: %s", change[:7], refused)
    card_worth.drop_deals_changes(database, figure.deal_id)
    decided = card_worth.users_figures(database, figure.deal_id, waiting=False)
    return _money_says(database, *decided[0], now=now) if decided else []


def _the_deal_says(
    database: sqlite3.Connection, forgotten: Worth, card_id: str, figure: Worth, *, now: float
) -> list[Card]:
    """The deal's page takes `figure` in place of the `forgotten` one it still says; a page saying
    anything else (the user's own edit) is left as it is."""
    if figure.deal_id is None:
        return []
    deal = rolodex_people.deal_by_key(figure.deal_id)
    said = (round(deal.amount * 100), deal.currency) if deal and deal.amount is not None else None
    if (
        said
        == (forgotten.amount_cents, forgotten.currency)
        != (figure.amount_cents, figure.currency)
    ):
        onto_the_deal(database, figure, now=now)
    return _money_says(database, card_id, figure, now=now)


def _money_says(
    database: sqlite3.Connection, card_id: str, figure: Worth, *, now: float
) -> list[Card]:
    """The money the card shares with other cards says its figure again."""
    card = find_card(database, card_id)
    if card is None:
        return []
    financial_corrections.say(
        database, "approval:" + card.id, figure.amount_cents, figure.currency, figure.book, now
    )
    return [card]


def undone_in_history(database: sqlite3.Connection, change: str) -> None:
    """History undid `change`: forgetting a card's figure never tries it again."""
    card_worth.drop_deal_changes(database, rolodex_history.undone_with(change))


def _worth_words(figure: Worth) -> str:
    deal = (figure.deal_id or "").partition("#")[2]
    return f"the {deal} is worth {amount_words(figure.amount_cents, figure.currency)}"


def off_the_cards(
    database: sqlite3.Connection, before: Sequence[Deal], *, now: float
) -> list[Card]:
    """Undoing `onto_the_deal`'s change takes the figure off every card that carries it, unless the
    deal still says it as the user's word (an earlier saying of it); returns those cards. `before`:
    every deal as it was before the undo."""
    after = {deal.key: deal for deal in rolodex_people.deals()}
    taken: list[Card] = []
    for deal in before:
        if deal.amount is None or not (deal.source or "").startswith(_YOU_SAID_ON):
            continue
        still = after.get(deal.key)
        if (
            still is not None
            and still.amount == deal.amount
            and (still.source or "").startswith(_YOU_SAID_ON)
        ):
            continue
        for card_id in card_worth.said_on(database, deal.key, round(deal.amount * 100)):
            card = find_card(database, card_id)
            if card is None:
                continue
            _off_the_card(database, card, now=now)
            taken.append(card)
    return taken


def _off_the_card(database: sqlite3.Connection, card: Card, *, now: float) -> None:
    with transaction(database):
        say(database, card, None, currency=None, book=None, now=now)
        financial_corrections.say(database, "approval:" + card.id, None, None, None, now)


def worth_of(card: Card, *, reaching: Sequence[str] = ()) -> Worth | None:
    zone = config.rep_timezone() or UTC
    payload = card.payload
    if card.kind == "crm.change":
        if payload.get("subject") == "deal":
            return worth_of_deal(str(payload["subject_id"]), zone=zone)
        return worth_of_people([str(payload["subject_id"])], zone=zone)
    handles = [*recipients(card.kind, payload, card.account), *reaching]
    if not handles:
        return None
    return worth_of_people(people_reached(handles), zone=zone)
