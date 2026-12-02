"""Where a word of Atlas's own work about an Open item goes, answered once for every path that puts
one there (a result, a question, news joining a card), so no refusal names a move another refuses
(docs/adr/2026-11-15-one-answer-for-an-items-card.md). An item has one card
(docs/adr/2026-11-01-an-open-item-has-one-card.md): the word goes on this work's own card when the
item has no other, when the tidy-up's redo takes that card's place, or when this work's own card
already waits on the user, since it is in front of them already; else it joins the item's card
(as a note on a card the user is working on, for the tidy-up's redo of it) when that card can take
news; else it is recorded on the item and the work ends with no card. A closed item takes no
more news: the card telling how it ended is the closing work's own
(docs/adr/2026-11-16-the-card-saying-an-item-is-over-closes-it.md)."""

import sqlite3
from dataclasses import dataclass

from atlas.store import card_redos, execution_cards, open_items, open_items_file


@dataclass(frozen=True)
class OwnCard:
    """The word goes on this work's own card; `waits` when that card already waits on the user."""

    waits: bool


@dataclass(frozen=True)
class Join:
    """The word joins `card`, the Open item `item`'s card; `worked_on` says how the user is working
    on it when this work is the tidy-up's redo of it, and the word is then a note on it."""

    card: str
    item: str
    worked_on: str | None


@dataclass(frozen=True)
class Withdraw:
    """The Open item `item`'s card `card` waits on the user's decision, and its work would read
    news only once they decide: the word goes on this work's own card once that card is
    withdrawn saying what changed, or on the item when the news changes nothing it asks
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
    """Where the word of the work owning the card `own` about the Open item `item_id` goes at
    `now`; read inside the publishing transaction, so two runs finishing at once can't both make
    the item's card."""
    item_id = surviving(database, item_id)
    waits = execution_cards.waits_on_rep(database, own)
    item = open_items.get(database, item_id)
    # A closed item takes no more news: the card telling how it ended is this work's own.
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
    """Whether news of the work owning `own` goes on the card `card_id` as a note after what it
    says, for the user to read, instead of to its work: the user is working on it, and it is the
    card the tidy-up started this work to redo, or it waits on their decision."""
    if card_redos.worked_on(database, card_id) is None:
        return False
    redo = card_redos.of(database, own)
    return (redo is not None and redo.card == card_id) or execution_cards.waits_on_rep(
        database, card_id
    )


def refusal(answer: Answer) -> str | None:
    """Why a card of this work's own can't come, saying the move that is taken instead; None when
    it can."""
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
    """Why the news of the work owning `own` can't join the card `card_id` of the Open item
    `item_id`, saying the move that is taken instead (`where`); None when it joins."""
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
    """Why the card named can't take news or be withdrawn from work on the Open item `item_id`:
    None when it is one of that item's live cards at `now` (or, for an item merged away, the
    surviving item's) of Atlas's own work, not this work's own (`own`)."""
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
    """The Open item `item_id` names now: the item it was merged into, followed to the last, else
    itself, so work naming a merged item reaches the cards it handed on."""
    seen = {item_id}
    while (item := open_items.get(database, item_id)) and (
        into := open_items_file.merged_into(item.status, item.inactive_reason)
    ):
        if into in seen:
            break
        seen.add(into)
        item_id = into
    return item_id
