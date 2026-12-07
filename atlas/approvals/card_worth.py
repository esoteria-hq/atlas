"""What a card is worth when it is proposed, by the Rolodex's pages: the people it reaches and
their largest open deal, or the deal a CRM change is on."""

import logging
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime

from atlas import config
from atlas.store import card_worth, financial_corrections, payment_tags, rolodex_people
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


def onto_the_deal(figure: Worth, *, now: float) -> None:
    """Put the user's figure on its deal's Rolodex page, one change Undo there puts back. A figure
    on no deal, or a page or deal gone since, changes nothing."""
    if figure.deal_id is None:
        return
    said = amount_words(figure.amount_cents, figure.currency)
    whole, cents = divmod(figure.amount_cents, 100)
    day = datetime.fromtimestamp(now, config.rep_timezone() or UTC).date()
    try:
        rolodex_people.update_deal(
            figure.deal_id,
            why=f"The user said the {figure.deal_id.partition('#')[2]} is worth {said}",
            today=edit_day(now),
            by="user",
            amount=figure.amount_cents / 100 if cents else whole,
            currency=figure.currency,
            source=f"{_YOU_SAID_ON}{day.isoformat()}",
        )
    except Refused as refused:
        logger.warning("The user's figure stays off %s: %s", figure.deal_id, refused)


def off_the_cards(
    database: sqlite3.Connection, before: Sequence[Deal], *, now: float
) -> list[Card]:
    """Undoing `onto_the_deal`'s change takes the figure off every card that carries it; returns
    those cards. `before`: every deal as it was before the undo."""
    after = {deal.key: deal for deal in rolodex_people.deals()}
    taken: list[Card] = []
    for deal in before:
        if deal.amount is None or not (deal.source or "").startswith(_YOU_SAID_ON):
            continue
        still = after.get(deal.key)
        if still is not None and (still.amount, still.source) == (deal.amount, deal.source):
            continue
        for card_id in card_worth.said_on(database, deal.key, round(deal.amount * 100)):
            card = find_card(database, card_id)
            if card is None:
                continue
            with transaction(database):
                say(database, card, None, currency=None, book=None, now=now)
                financial_corrections.say(database, "approval:" + card.id, None, None, None, now)
            taken.append(card)
    return taken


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
