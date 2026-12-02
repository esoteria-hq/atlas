"""An Open item's live cards as the work that reads the item sees them (its id, heading, what it
asks the user and where it stands), so later news can join a card that already asks it and a card
whose ask no longer applies can be withdrawn
(.scratch/proactive-rounds/issues/04-news-joins-a-card-stale-cards-withdrawn.md); and an item that
closes takes its cards with it, shown or still to come, or, merged into another, hands them on
(`leave_with`)."""

import sqlite3

from atlas.store import approvals, card_liveness, execution_cards, open_items_file
from atlas.store.lifecycles import TASKS

# How much of a card's words say what it asks, when it gives no move of its own.
_ASKS_CHARS = 300


def live(database: sqlite3.Connection, item_id: str, *, now: float) -> list[dict[str, object]]:
    """The item's cards in front of the user at `now` (`execution_cards.live_cards`), newest
    first."""
    return [
        _view(database, card) for card in execution_cards.live_cards(database, item_id, now=now)
    ]


def line(database: sqlite3.Connection, item_id: str, *, now: float) -> str:
    """The item's live cards at `now` in one line of a run's first message; "" when it has
    none."""
    cards = live(database, item_id, now=now)
    if not cards:
        return ""
    listed = "; ".join(
        f"card {card['id']} “{card['title']}”, asking: {card['asks']} ({card['state']})"
        for card in cards
    )
    return f"Its live cards, in front of the user now: {listed}"


def asks(database: sqlite3.Connection, card: execution_cards.Card) -> str:
    """What the card asks the user: its pending reviews' summaries, then its move or its words;
    its title when it says nothing more."""
    reviews = [
        found
        for review in execution_cards.reviews(database, card.task_id)
        if (found := approvals.find_card(database, review)) and found.status == "pending"
    ]
    said = card.your_move or " ".join((card.communication or "").split())
    parts = [*(review.summary for review in reviews), said[:_ASKS_CHARS]]
    return "; ".join(part for part in parts if part) or card.title


def _view(database: sqlite3.Connection, card: execution_cards.Card) -> dict[str, object]:
    work = execution_cards.family(database, card.task_id)
    if execution_cards.waits_on_rep(database, card.task_id):
        state = "waiting on the user"
    elif any(status in TASKS.group("going") for _, status, _ in work):
        state = "Atlas is working on it"
    else:
        state = "nothing of its work waits"
    return {
        "id": card.task_id,
        "title": card.title,
        "asks": asks(database, card),
        "state": state,
    }


def leave_with(database: sqlite3.Connection, item_id: str, closer: str, now: float) -> list[str]:
    """The closed item's cards the user hasn't answered or dismissed, shown, set aside or still to
    come (`card_liveness`, group `outstanding`: one set aside would come back,
    and one still to come would be delivered, about a closed item), each withdrawn as Atlas's own
    Dismiss (`execution_attention.withdraw`: its work stopped, its notices settled, the reason
    kept, Bring back kept), saying the item closed and why; never the card of the work closing it
    (`closer`, a task id or ""), which ends as it will, nor one already taken out of view with its
    work. An item closed as done keeps a card that only reports
    what happened
    (a result or Finding, which ends at its own moment or the end of its day); a card still
    waiting on the user (a question, a draft or change to approve, a stuck card) goes
    (docs/adr/2026-11-07-a-done-items-result-card-stays.md). Returns the stopped tasks, whose
    helpers, reviews and holds the caller lets go (.scratch/card-lifecycle/spec.md, "Code
    withdraws when the item closes"). An item closed as merged into an open item hands those cards,
    and the closing work's own, to that item instead, stopping nothing
    (docs/adr/2026-11-14-an-open-item-owns-its-works-card-from-the-first-write.md)."""
    from atlas.store import execution_attention

    row = database.execute(
        "SELECT status,inactive_reason FROM open_items WHERE id=?", (item_id,)
    ).fetchone()
    if row is None or row[0] == "open":
        return []
    own = execution_cards.owning_card(database, closer) if closer else None
    if (into := open_items_file.merged_into(row[0], row[1])) and _open(database, into, item_id):
        database.execute(
            "UPDATE execution_cards SET open_item_id=? WHERE open_item_id=? AND (task_id=? OR "
            f"task_id IN (SELECT c.task_id FROM execution_cards c {card_liveness.JOIN} "
            f"WHERE {card_liveness.where('outstanding')}))",
            (into, item_id, own or ""),
        )
        return []
    reason = f"Its Open item closed: {open_items_file.closed_why(row[0], row[1])}."
    stopped: list[str] = []
    for (card,) in database.execute(
        f"SELECT c.task_id FROM execution_cards c {card_liveness.JOIN} WHERE c.open_item_id=? "
        f"AND {card_liveness.where('outstanding')} "
        "AND c.task_id!=?",
        (item_id, own or ""),
    ).fetchall():
        if row[0] == "fulfilled" and _only_reports(database, card):
            continue
        try:
            stopped += execution_attention.withdraw(database, card, now, reason)
        except ValueError:
            # A card no longer kept has nothing left to take off Home.
            continue
    return stopped


def _open(database: sqlite3.Connection, item_id: str, besides: str) -> bool:
    """Whether `item_id` is an open item other than `besides`."""
    found = database.execute(
        "SELECT 1 FROM open_items WHERE id=? AND id!=? AND status='open'", (item_id, besides)
    )
    return found.fetchone() is not None


def _only_reports(database: sqlite3.Connection, card: str) -> bool:
    """Whether the card only reports what happened: none of its work waits on the user's answer,
    yes or fix, and no draft or change it prepared waits for their yes."""
    from atlas.store import card_expiry

    expiry = card_expiry.of(database, card)
    return (
        expiry is not None
        and expiry.kind == "result"
        and not execution_cards.waits_on_rep(database, card)
    )
