"""A card the hourly tidy-up found out of date, redone by the Wake-up it started for the card's Open
item (`StartWakeUp`, origin "tidy_up"): that Wake-up's card replaces the old one, which leaves Home
withdrawn as "Updated: <what changed>" (`replace`), so the item still has one card. A card the user
is working on (`worked_on`) is never replaced: the Wake-up puts what changed on it as a note
instead (`note`). Only that Wake-up replaces that card; any other second card for an item is
refused as before (.scratch/card-lifecycle/issues/05-the-tidy-up-redoes-out-of-date-cards.md)."""

import sqlite3
from dataclasses import dataclass

from atlas.store import approvals, execution_attention, execution_cards, round_wake_ups


@dataclass(frozen=True)
class Redo:
    """The card a Wake-up redoes and what changed, in the tidy-up's words."""

    card: str
    why: str


def of(database: sqlite3.Connection, card_id: str) -> Redo | None:
    """The card the work behind `card_id` was started to redo; None for any other work."""
    row = database.execute(
        "SELECT json_extract(o.context_json,'$.card'),json_extract(o.context_json,'$.why') "
        "FROM execution_cards c JOIN proactive_observations o ON o.id=c.origin_id "
        "WHERE c.task_id=? AND o.source=? AND o.origin_kind='tidy_up'",
        (card_id, round_wake_ups.SOURCE),
    ).fetchone()
    if row is None or not row[0]:
        return None
    return Redo(str(row[0]), str(row[1] or ""))


def worked_on(database: sqlite3.Connection, card_id: str) -> str | None:
    """How the user is working on the card, in words for the Wake-up; None when they aren't. The
    engine records three signs: they opened a discussion of it with Atlas, they edited what it
    prepared, or they approved something of it that is on its way. Opening a card leaves no
    record, so it isn't one."""
    card = execution_cards.find(database, card_id)
    if card is None:
        return None
    if card.discussion_session_id is not None:
        return "they are discussing it with Atlas"
    for review in execution_cards.reviews(database, card_id):
        found = approvals.find_card(database, review)
        if found is None:
            continue
        if found.status == "sending":
            return "they approved what it prepared, and it is on its way"
        if found.status == "pending" and (found.edited or found.revised_from is not None):
            return "they edited what it prepared"
    return None


def draft_waits(database: sqlite3.Connection, card_id: str) -> bool:
    """Whether a draft the card's work prepared waits for the user's yes. Such a card is never
    redone, so the same draft never comes back re-dated as new (Grok Bot doesn't redraft unasked,
    `~/code/grok-re/system-prompt/cards/CARD-PRESSES.md:617`): it ends at its own end time
    (`card_expiry`), or is withdrawn once it no longer applies."""
    return any(
        (found := approvals.find_card(database, review)) is not None and found.status == "pending"
        for review in execution_cards.reviews(database, card_id)
    )


def replaces(database: sqlite3.Connection, card_id: str, held: str) -> bool:
    """Whether the card `card_id` may take the place of its item's card `held`: its work was
    started to redo that very card, and the user isn't working on it."""
    redo = of(database, card_id)
    return redo is not None and redo.card == held and worked_on(database, held) is None


def replace(database: sqlite3.Connection, card_id: str, now: float) -> str | None:
    """Withdraw the card the work behind `card_id` redoes, as "Updated: <what changed>", inside
    the caller's transaction (`execution_attention.withdraw`: its work stopped, Bring back kept),
    unless the user is working on it, it already left Home, or the new card is about another
    Open item. Returns the card withdrawn, whose
    stopped work the caller lets go of; None when none was."""
    redo = of(database, card_id)
    if redo is None or worked_on(database, redo.card) is not None:
        return None
    card, new = execution_cards.find(database, redo.card), execution_cards.find(database, card_id)
    if (
        card is None
        or new is None
        or new.open_item_id != card.open_item_id
        or not card.visible
        or execution_attention.find(database, redo.card).dismissed
    ):
        return None
    try:
        execution_attention.withdraw(database, redo.card, now, f"Updated: {redo.why}")
    except ValueError:
        return None
    return redo.card


def note(database: sqlite3.Connection, card_id: str, text: str) -> None:
    """Put `text` on the card `card_id` as a note after what it says, for a card the user is
    working on, which news never replaces (`one_card.takes_a_note` says when)."""
    database.execute(
        "UPDATE execution_cards SET communication=CASE WHEN COALESCE(communication,'')='' "
        "THEN ? ELSE communication||char(10)||char(10)||? END WHERE task_id=?",
        (text, text, card_id),
    )
