"""Where a word of Atlas's own work about an Open item goes, answered once for every path that puts
one there (docs/adr/2026-11-15-one-answer-for-an-items-card.md); an item has one card
(docs/adr/2026-11-01-an-open-item-has-one-card.md)."""

import sqlite3
from dataclasses import dataclass

from atlas.store import card_redos, execution_cards, open_items, open_items_file


@dataclass(frozen=True)
class OwnCard:
    """The word goes on this work's own card; `waits` when that card already waits on the user."""

    waits: bool


@dataclass(frozen=True)
class Join:
    """The word joins the Open item `item`'s card `card`, as a note when `worked_on` is set."""

    card: str
    item: str
    worked_on: str | None


@dataclass(frozen=True)
class Withdraw:
    """The item's card `card` waits on the user's decision, so the word waits for it to be withdrawn
    (docs/adr/2026-11-16-news-never-waits-behind-the-users-decision.md)."""

    card: str
    item: str


@dataclass(frozen=True)
class Record:
    """The item's card `card` can't take news now, so the word is recorded on the item `item`."""

    card: str
    item: str


type Answer = OwnCard | Join | Withdraw | Record


def where(database: sqlite3.Connection, own: str, item_id: str, *, now: float) -> Answer:
    """Where the word of the work owning the card `own` about the Open item `item_id` goes; must
    be read inside the publishing transaction."""
    item_id = surviving(database, item_id)
    waits = execution_cards.waits_on_rep(database, own)
    item = open_items.get(database, item_id)
    # docs/adr/2026-11-16-the-card-saying-an-item-is-over-closes-it.md
    open_now = item is not None and item.status == "open"
    held = execution_cards.item_card(database, item_id, besides=own, now=now) if open_now else None
    if held is None or waits or card_redos.replaces(database, own, held):
        return OwnCard(waits)
    if takes_news(database, held, item_id, own, now=now) is not None:
        return Record(held, item_id)
    how = card_redos.worked_on(database, held) if takes_a_note(database, own, held) else None
    if how is None and execution_cards.waits_on_rep(database, held):
        return Withdraw(held, item_id)
    return Join(held, item_id, how)


def takes_a_note(database: sqlite3.Connection, own: str, card_id: str) -> bool:
    """Whether news of the work owning `own` goes on the card `card_id` as a note for the user,
    instead of to the card's work."""
    if card_redos.worked_on(database, card_id) is None:
        return False
    redo = card_redos.of(database, own)
    return (redo is not None and redo.card == card_id) or execution_cards.waits_on_rep(
        database, card_id
    )


def refusal(answer: Answer) -> str | None:
    """Why a card of this work's own can't come, saying the move taken instead; None when it can."""
    match answer:
        case OwnCard():
            return None
        case Join(card=card, item=item, worked_on=None):
            return (
                f"Open item {item} already has its card ({card}); an item has one card. Put this "
                f"news on it: PublishResultCard with join_card {card}, open_item {item} and the "
                "news in text. This run then ends without a card of its own."
            )
        case Join(card=card, item=item, worked_on=how):
            return (
                f"The user is working on card {card} ({how}), so your card doesn't replace it. "
                f"Put what changed on it as a note instead: PublishResultCard with join_card "
                f"{card}, open_item {item} and the note in text, as the user reads it. This run "
                "then ends without a card of its own."
            )
        case Withdraw(card=card, item=item):
            return (
                f"Open item {item}'s card ({card}) waits on the user's decision (a draft, an "
                "action to approve or a question), and its work reads news only once they "
                "decide, so they would decide without it. If what you found changes what that "
                f"card asks or makes it unnecessary, withdraw it with UpdateOpenItems "
                f"withdraw_card (id {item}, card {card}), saying what changed, then publish your "
                f"own card with open_item {item} and what holds now, with a corrected draft if "
                "one is still needed. If it changes nothing that card asks, record it on the item "
                "with UpdateOpenItems and end without a card."
            )
        case Record(card=card, item=item):
            return (
                f"Open item {item} already has its card ({card}), and it can't take news now: it "
                "is set aside, not in front of the user yet, or of work the user asked for. "
                "Record the news on the item with UpdateOpenItems and end without a card; the "
                "item's check brings it to the user when it needs them."
            )


def join_refusal(
    database: sqlite3.Connection, own: str, item_id: str, card_id: str, *, now: float
) -> str | None:
    """Why the news of the work owning `own` can't join the card `card_id`, saying the move taken
    instead; None when it joins."""
    answer = where(database, own, item_id, now=now)
    if isinstance(answer, OwnCard) and answer.waits:
        return (
            "An approval card or a question of this work waits on the user, so this work's own "
            "card is in front of them already and its words go there: publish them without "
            "join_card, as prepared_action."
        )
    found = open_items.get(database, surviving(database, item_id))
    if found is not None and found.status != "open":
        return (
            "That Open item is closed, so its cards take no more news. Put the words on this "
            "work's own card instead: publish without join_card."
        )
    why = takes_news(database, card_id, item_id, own, now=now)
    if why is None:
        if isinstance(answer, OwnCard) or takes_a_note(database, own, card_id):
            return None
        if execution_cards.waits_on_rep(database, card_id):
            return refusal(Withdraw(card_id, surviving(database, item_id)))
        return None
    if isinstance(answer, OwnCard):
        return f"{why} Put the words on this work's own card instead: publish without join_card."
    return f"{why} {refusal(answer)}"


def takes_news(
    database: sqlite3.Connection,
    card: execution_cards.Card | str | None,
    item_id: str,
    own: str | None,
    *,
    now: float,
) -> str | None:
    """Why the card can't take news or be withdrawn; None when it is a live card of the item (or of
    the item it merged into) from Atlas's own work other than `own`."""
    if isinstance(card, str):
        card = execution_cards.find(database, card)
    if card is None or open_items.get(database, item_id) is None:
        return "Name a live card of the Open item by the ids UpdateOpenItems shows."
    item_id = surviving(database, item_id)
    if card.task_id == own:
        return "That is this work's own card."
    if execution_cards.is_brief(database, card.task_id) or card.origin_kind == "rep":
        return (
            "Briefs and the cards of work the user asked for stay as they are; only a card of "
            "your own work takes news or is withdrawn."
        )
    if card.open_item_id != item_id:
        return (
            "That card belongs to another Open item. News about it goes on that item, and only "
            "a card of the item you name joins news or is withdrawn."
        )
    live = {each.task_id for each in execution_cards.live_cards(database, item_id, now=now)}
    if card.task_id not in live:
        return (
            "That card isn't in front of the user now (set aside, dismissed or not shown yet), "
            "so it neither takes news nor is withdrawn."
        )
    return None


def surviving(database: sqlite3.Connection, item_id: str) -> str:
    """The item `item_id` was last merged into, else itself."""
    seen = {item_id}
    while (item := open_items.get(database, item_id)) and (
        into := open_items_file.merged_into(item.status, item.inactive_reason)
    ):
        if into in seen:
            break
        seen.add(into)
        item_id = into
    return item_id
