"""The approval desk's side of a yes that failed on Atlas's own work (`store.failed_yeses`): each
card the desk publishes is read for it (`kept`), and on every pass each due try begins, carried out
as the user's Try again is with their decision kept (`try_due`). A try is a checked send's alone,
whose Try again looks before it sends, so it never sends twice."""

import logging
import sqlite3
from typing import Protocol

from atlas.approvals import approvals, checked_sends
from atlas.authority import AuthorityChanged
from atlas.store import action_reviews, failed_cards, failed_yeses
from atlas.store.approvals import Card, find_card
from atlas.store.db import transaction

logger = logging.getLogger(__name__)

# Why Atlas's own try didn't happen when its card left Try again first.
NO_LONGER_WAITS = "the card no longer waits on Try again"


class Desk(Protocol):
    """What a try needs of the approval desk: a card back at `sending`, carried out again."""

    def go_again(self, card: Card) -> None: ...


def kept(database: sqlite3.Connection, card_id: str, now: float) -> None:
    """The card as it stands now, for a yes that failed (`failed_yeses.settle`). Never raises:
    the card is heard either way."""
    try:
        if card := find_card(database, card_id):
            failed_yeses.settle(database, card, now=now, can_tell=checked_sends.checked(card))
    except Exception:
        logger.exception("keeping the failed yes of card %s on its item failed", card_id)


def try_due(database: sqlite3.Connection, desk: Desk, now: float) -> None:
    """Atlas's one try of each yes that failed whose wait is over; one that can't go now (the
    card no longer waits on a try, its work stopped, its item moved on) is said on its item
    instead. One card that breaks is logged and passed over, holding back no other."""
    for card_id in failed_yeses.due(database, now):
        try:
            card = _begin(database, card_id, now)
        except approvals.CardRefused as error:
            failed_yeses.not_tried(database, card_id, str(error), now=now)
            continue
        except Exception:
            logger.exception("Atlas's own try of failed card %s can't begin", card_id)
            continue
        desk.go_again(card)


def _begin(database: sqlite3.Connection, card_id: str, now: float) -> Card:
    """The failed card back to `sending` with Atlas's try claimed, together or not at all,
    checked as any yes is. Raises approvals.CardRefused."""
    try:
        action_reviews.check(database, card_id, now=now)
    except AuthorityChanged as error:
        raise approvals.CardRefused(str(error)) from error
    failed = find_card(database, card_id)
    if failed is None or not failed_cards.stuck(database, [card_id]):
        raise approvals.CardRefused(NO_LONGER_WAITS)
    if why := failed_yeses.moved_on(database, card_id, now=now):
        raise approvals.CardRefused(why)
    approvals.check_approval(database, failed, failed.payload, now=now, by=failed.decided_by)
    with transaction(database):
        card = failed_cards.atlas_tries_again(database, card_id)
        if card is None or not failed_yeses.claim(database, card_id, now):
            raise approvals.CardRefused(NO_LONGER_WAITS)
    return card
