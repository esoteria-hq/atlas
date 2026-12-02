"""A yes that failed (.scratch/proactivity-lessons/spec.md, "When a yes fails"): the user approved
a card of work Atlas started itself, on its Open item, and its action ended `failed`, nothing
gone. A chat's card wakes its chat and a routine's or the user's own work is theirs, so only
Atlas's own work is kept here, and nothing else changes for any card.

The yes is never lost: the item's Decisions asked line keeps it as answered, with what came of
it (`open_item_notes.yes_failed`), so Atlas never asks for it again; the next move is Atlas's,
its Next check soon (`next_checks.atlas_moves_next`), which outlasts the run the failure woke.
Atlas tries the same approved content once more by itself after `RETRY_AFTER`, on the engine's
clock, only when it can tell whether a try went, so a try never sends twice (a checked send:
`api.failed_yes_tries`), and only while its item is followed with no news since and a meeting
it makes or moves hasn't begun (`moved_on`), else the item's check makes the next move; a card
that can't be told (`unknown`) never is. How that try ends is kept and said on the item: it
went, it failed again and waits on the user's Try again, or Atlas can't tell yet. The row says
the card was retried (`retried_at`), which `approvals.status` alone can't: a card that went on
Atlas's try ends `sent`. A failure says nothing about the user, so nothing here is a preference.

`settle` reads each card as the approval desk publishes it, the one place every card's ending
reaches (`ApprovalDesk.published`); writing it twice keeps one."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from atlas import config
from atlas.store import (
    action_reviews,
    execution_cards,
    next_checks,
    observations,
    open_item_notes,
    open_items,
)
from atlas.store.approvals import Card, find_card
from atlas.store.db import transaction
from atlas.store.proactive_lifecycles import FAILED_YESES, RetryStage

# How long after a yes failed Atlas tries it once more, on the engine's clock: a failed check's
# first wait (`next_checks`).
RETRY_AFTER = 900.0
# How long after Atlas's try the item's check comes, its outcome known by then; with no try to
# come, the check comes RETRY_AFTER after the failure.
_LOOK_AFTER_TRY = 300.0
# The most of a card's words, or of why it didn't go, an item's line keeps.
_WORDS = 160


@dataclass(frozen=True)
class FailedYes:
    card_id: str
    item_id: str
    approved_at: float
    failed_at: float
    why: str
    retry: RetryStage
    retry_at: float | None
    retried_at: float | None


def settle(database: sqlite3.Connection, card: Card, *, now: float, can_tell: bool) -> None:
    """What `card` as it stands now means for a yes that failed. An approved card of Atlas's own
    work on an open item that ended failed is kept: noted on its item, its check soon, and Atlas's
    try due after RETRY_AFTER when `can_tell` (a checked send), else none. A kept card whose try
    ended (sent, failed or unknown), or that the user's own Try again sent first, says so on its
    item. Any other card changes nothing."""
    if card.status not in ("failed", "sent", "unknown"):
        return
    found = find(database, card.id)
    if found is None:
        if card.status == "failed" and card.decided_by is not None:
            _failed(database, card, now=now, can_tell=can_tell)
        return
    match found.retry, card.status:
        case "none" | "due" | "going" | "unknown", "sent":
            _moved(database, found, card, "went", now=now)
        case "going" | "unknown", "failed":
            _moved(database, found, card, "failed_again", now=now)
        case "going", "unknown":
            _moved(database, found, card, "unknown", now=now)
        case _:
            pass


def due(database: sqlite3.Connection, now: float) -> list[str]:
    """The cards whose try by Atlas is due, the longest waiting first."""
    return [
        str(row[0])
        for row in database.execute(
            "SELECT card_id FROM failed_yeses WHERE retry='due' AND retry_at<=? "
            "ORDER BY retry_at,card_id",
            (now,),
        )
    ]


def claim(database: sqlite3.Connection, card_id: str, now: float) -> bool:
    """In the caller's transaction, with the card's move back to `sending`: Atlas's try of the
    card begins. False, changing nothing, when it isn't due (another pass or engine began it), so
    a card is tried at most once."""
    return FAILED_YESES.move(database, card_id, "going", sources=("due",), sets={"retried_at": now})


def not_tried(database: sqlite3.Connection, card_id: str, why: str, *, now: float) -> None:
    """Atlas's due try won't happen (`why`: the card no longer waits on one, its work stopped);
    the item says so and its check comes soon."""
    with transaction(database):
        if not FAILED_YESES.move(database, card_id, "not_tried", sources=("due",)):
            return
        found = find(database, card_id)
        assert found is not None
        _note(database, found, f"Atlas didn't try it again: {_clipped(why)}")
        _check_soon(database, found, now + RETRY_AFTER, now=now)


def moved_on(database: sqlite3.Connection, card_id: str, *, now: float) -> str | None:
    """Why the approved content may no longer fit the card's Open item, so Atlas's own try
    mustn't send it: the item closed or isn't followed, a meeting it makes or moves has begun by
    `now`, or news came on a source it cites after the yes failed. The next move is then the item's
    check's. None when nothing moved."""
    found = find(database, card_id)
    item = open_items.get(database, found.item_id) if found else None
    if found is None or item is None or item.status != "open":
        return "its Open item is closed"
    if item.monitoring != "active":
        return "Atlas no longer follows its Open item"
    if _meeting_began(find_card(database, card_id), now):
        return "the meeting's time has passed"
    for (receipt,) in database.execute(
        "SELECT id FROM proactive_observations WHERE received_at>? ORDER BY received_at",
        (found.failed_at,),
    ):
        change = observations.find(database, receipt)
        if change and any(
            each.id == item.id for each in open_items.all_citing_change(database, change)
        ):
            return "news came on its Open item since"
    return None


def _meeting_began(card: Card | None, now: float) -> bool:
    """Whether `card` invites people to, or moves, a meeting whose start is past by `now`."""
    if card is None or card.kind != "calendar.change":
        return False
    if card.payload.get("action") not in ("create", "update"):
        return False
    start = card.payload.get("start")
    return isinstance(start, str) and datetime.fromisoformat(start).timestamp() <= now


def find(database: sqlite3.Connection, card_id: str) -> FailedYes | None:
    row = database.execute(
        "SELECT card_id,item_id,approved_at,failed_at,why,retry,retry_at,retried_at "
        "FROM failed_yeses "
        "WHERE card_id=?",
        (card_id,),
    ).fetchone()
    return FailedYes(*row) if row else None


def _failed(database: sqlite3.Connection, card: Card, *, now: float, can_tell: bool) -> None:
    item = _item_of(database, card)
    if item is None:
        return
    retry_at = now + RETRY_AFTER if can_tell else None
    with transaction(database):
        kept = database.execute(
            "INSERT INTO failed_yeses(card_id,item_id,approved_at,failed_at,why,retry,retry_at) "
            "VALUES(?,?,?,?,?,?,?) ON CONFLICT(card_id) DO NOTHING",
            (
                card.id,
                item,
                card.decided_at or now,
                now,
                card.problem or "",
                "due" if can_tell else "none",
                retry_at,
            ),
        ).rowcount
        found = find(database, card.id)
        if not kept or found is None:
            return
        if retry_at is None:
            _note(database, found, "it waits on the card's Try again")
            _check_soon(database, found, now + RETRY_AFTER, now=now)
        else:
            _note(database, found, f"Atlas tries it once more at {_moment(retry_at)}")
            _check_soon(database, found, retry_at + _LOOK_AFTER_TRY, now=now)


def _moved(
    database: sqlite3.Connection, found: FailedYes, card: Card, to: RetryStage, *, now: float
) -> None:
    with transaction(database):
        if not FAILED_YESES.move(database, found.card_id, to, sources=(found.retry,)):
            return
        tried = (
            f"Atlas tried it once more at {_moment(found.retried_at)}"
            if found.retried_at is not None
            else "it was tried again"
        )
        match to:
            case "went":
                _note(database, found, f"{tried} and it went")
            case "failed_again":
                _note(
                    database,
                    found,
                    f"{tried} and it didn't go again: {_clipped(card.problem or '')}; it waits on"
                    " the card's Try again",
                )
                _check_soon(database, found, now + RETRY_AFTER, now=now)
            case _:
                _note(database, found, f"{tried} and can't tell yet whether it went")


def _note(database: sqlite3.Connection, found: FailedYes, since: str) -> None:
    """The item's Decisions asked line for the card: the user's yes, that it didn't go and why,
    and `since`, what came of it after."""
    open_item_notes.yes_failed(
        database,
        found.item_id,
        found.card_id,
        _summary(database, found),
        found.approved_at,
        f"it didn't go: {_clipped(found.why)}; {since}",
    )


def _summary(database: sqlite3.Connection, found: FailedYes) -> str:
    row = database.execute("SELECT summary FROM approvals WHERE id=?", (found.card_id,)).fetchone()
    return str(row[0]) if row else ""


def _check_soon(database: sqlite3.Connection, found: FailedYes, at: float, *, now: float) -> None:
    summary = _summary(database, found)
    next_checks.atlas_moves_next(
        database,
        found.item_id,
        at,
        f"the user's yes on “{_clipped(summary)}” didn't go; carry it on without asking for it"
        " again",
        "The user approved a card of this item and its action didn't go.",
        now,
    )


def _item_of(database: sqlite3.Connection, card: Card) -> str | None:
    """The open item `card` belongs to when Atlas started its work itself; None for a chat's
    card, a routine's, the user's own work and a card whose item closed."""
    task = action_reviews.task_for(database, card.id)
    owner = execution_cards.owning_card(database, task.id, discussions=False) if task else None
    if owner is None or not execution_cards.atlas_initiated(database, owner):
        return None
    found = execution_cards.find(database, owner)
    item = open_items.get(database, found.open_item_id) if found and found.open_item_id else None
    return item.id if item is not None and item.status == "open" else None


def _clipped(words: str) -> str:
    """`words` on one line, cut at a word to at most _WORDS characters, with no closing full stop
    to run into the line's next clause."""
    words = " ".join(words.split()).rstrip(".")
    return words if len(words) <= _WORDS else words[: _WORDS - 1].rsplit(" ", 1)[0] + "…"


def _moment(moment: float) -> str:
    return datetime.fromtimestamp(moment, config.rep_timezone()).strftime("%d %b %H:%M")
