"""Atlas card attention (GLOSSARY: Card attention; `.scratch/card-system/spec.md` decision 11):
the user's Not now sets a card aside until 8am the next morning in their time zone
(`next_morning`), Dismiss removes it for good (`card_dismissals` keeps it for What Atlas did's
Bring back) unless its work gets stuck (`recall`), a card set aside comes back once its work needs
the user afresh (`needed_afresh`), and a result card the user never touched leaves
Home at the end of the working day it came in (`card_liveness.faded`, where every reader asks
whether a card is live); Atlas withdrawing a card it brought
is a Dismiss of its own (`withdraw`). Attention never changes the work, an Open item or an
action's permission; an unchanged optional opportunity the user dismissed stays quiet when it
comes again (`publish`)."""

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, time, timedelta, tzinfo
from typing import Literal

from atlas.store import (
    card_dismissals,
    execution_cards,
    next_checks,
    notifications,
    question_steps,
    stuck_cards,
    tasks,
    waits,
)
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS

_MORNING = time(8)


@dataclass(frozen=True)
class Attention:
    task_id: str
    until_at: float | None = None
    dismissed: bool = False
    optional_opportunity: bool = False
    opportunity_key: str = ""
    evidence_signature: str = ""
    evidence_json: str = "[]"


def next_morning(now: float, zone: tzinfo) -> float:
    """The first 8am in `zone` after `now`: today's before eight, else tomorrow's."""
    here = datetime.fromtimestamp(now, zone)
    morning = datetime.combine(here.date(), _MORNING, zone)
    if morning <= here:
        morning = datetime.combine(here.date() + timedelta(days=1), _MORNING, zone)
    return morning.timestamp()


def find(database: sqlite3.Connection, task_id: str) -> Attention:
    row = database.execute(
        "SELECT task_id,until_at,declined,optional_opportunity,opportunity_key,"
        "evidence_signature,evidence_json FROM execution_attention WHERE task_id=?",
        (task_id,),
    ).fetchone()
    return Attention(*row) if row else Attention(task_id)


def publish(
    database: sqlite3.Connection,
    task_id: str,
    *,
    optional: bool,
    key: str,
    evidence: list[str],
) -> bool:
    """An unchanged dismissed opportunity stays quiet; materially different evidence may
    surface."""
    evidence = list(dict.fromkeys(" ".join(fact.split()) for fact in evidence))
    signature = hashlib.sha256(
        json.dumps(sorted(evidence), ensure_ascii=False).encode()
    ).hexdigest()
    declined = bool(
        optional
        and database.execute(
            "SELECT 1 FROM opportunity_declines WHERE opportunity_key=? AND evidence_signature=?",
            (key, signature),
        ).fetchone()
    )
    with transaction(database):
        database.execute(
            "INSERT INTO execution_attention(task_id,optional_opportunity,opportunity_key,"
            "evidence_signature,declined,evidence_json) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(task_id) DO UPDATE SET "
            "optional_opportunity=excluded.optional_opportunity,"
            "opportunity_key=excluded.opportunity_key,evidence_signature=excluded.evidence_signature,"
            "declined=excluded.declined,evidence_json=excluded.evidence_json",
            (task_id, optional, key, signature, declined, json.dumps(evidence)),
        )
    return not declined


def not_now(database: sqlite3.Connection, task_id: str, until: float) -> None:
    """Set the card aside until `until`, its notices settled; its work and the approval cards it
    prepared stay as they are. ValueError when no card is kept for `task_id`."""
    _kept(database, task_id)
    with transaction(database):
        database.execute("INSERT OR IGNORE INTO execution_attention(task_id) VALUES(?)", (task_id,))
        database.execute(
            "UPDATE execution_attention SET until_at=? WHERE task_id=?", (until, task_id)
        )
        database.execute("UPDATE execution_cards SET visible=0 WHERE task_id=?", (task_id,))
        _settle_notifications(database, task_id)
        execution_cards.came_or_went(database, task_id)


def question_not_now(database: sqlite3.Connection, task_id: str, until: float) -> None:
    """Set a chat's question aside until `until` (its run waiting for the rep's answer, with no
    Atlas card of its own), its notice settled; the run keeps waiting and an answer still takes.
    ValueError when the run isn't waiting for an answer."""
    chat_question(database, task_id)
    with transaction(database):
        database.execute(
            "INSERT INTO question_attention(task_id,until_at,question_id) VALUES(?,?,?) "
            "ON CONFLICT(task_id) DO UPDATE SET until_at=excluded.until_at,"
            "question_id=excluded.question_id",
            (task_id, until, question_id(database, task_id)),
        )
        notifications.settle(database, [task_id])


def question_aside_until(database: sqlite3.Connection, task_id: str, now: float) -> float | None:
    """When a chat's question set aside comes back; None when it isn't set aside (its morning
    came, which tells the rep nothing new)."""
    row = database.execute(
        "SELECT until_at,question_id FROM question_attention WHERE task_id=?", (task_id,)
    ).fetchone()
    return (
        float(row[0]) if row and row[0] > now and row[1] == question_id(database, task_id) else None
    )


def chat_question(database: sqlite3.Connection, task_id: str) -> tasks.Task:
    """The chat's run `task_id` waiting for the rep's answer. ValueError for anything else."""
    task = tasks.find(database, task_id)
    if task is None or task.status != "waiting" or task.wait_reason != "answer":
        raise ValueError("This card is no longer kept.")
    return task


def dismiss(
    database: sqlite3.Connection, task_id: str, now: float, *, withdrawn_reason: str | None = None
) -> None:
    """Remove the card for good, kept for Bring back; a dismissed optional opportunity stays
    quiet until its evidence changes. The caller dismisses the approval cards its work prepared,
    and first stops the work a stuck or asking card holds (`to_stop`). ValueError, changing
    nothing, while that work still holds it. With `withdrawn_reason`, Atlas withdrew the card
    itself: the reason is kept for What Atlas did, and no opportunity counts as declined."""
    if stuck_cards.find(database, task_id) is not None:
        raise ValueError("This card is stuck: give it its fix, or Stop it.")
    if _asks(database, task_id):
        raise ValueError("Atlas is waiting for your answer here: answer it, or Stop it.")
    _dismiss(database, task_id, now, withdrawn_reason)


def _dismiss(
    database: sqlite3.Connection, task_id: str, now: float, withdrawn_reason: str | None
) -> None:
    card = _kept(database, task_id)
    held = find(database, task_id)
    with transaction(database):
        database.execute("INSERT OR IGNORE INTO execution_attention(task_id) VALUES(?)", (task_id,))
        database.execute(
            "UPDATE execution_attention SET until_at=NULL,declined=1 WHERE task_id=?", (task_id,)
        )
        database.execute("UPDATE execution_cards SET visible=0 WHERE task_id=?", (task_id,))
        _settle_notifications(database, task_id)
        card_dismissals.record(
            database, task_id, "atlas", card.title, now=now, withdrawn_reason=withdrawn_reason
        )
        if held.optional_opportunity and held.opportunity_key and withdrawn_reason is None:
            database.execute(
                "INSERT INTO opportunity_declines VALUES(?,?,?) ON CONFLICT(opportunity_key) "
                "DO UPDATE SET evidence_signature=excluded.evidence_signature,"
                "declined_at=excluded.declined_at",
                (held.opportunity_key, held.evidence_signature, now),
            )
        execution_cards.came_or_went(database, task_id)


def withdraw(database: sqlite3.Connection, task_id: str, now: float, reason: str) -> list[str]:
    """Atlas withdraws the card itself for `reason`, together: every unfinished task of its work
    stops (its routines kept), and so does its own while it is stuck, its work ended or not, so
    nothing keeps it stuck; then it is dismissed (`dismiss`). Returns the tasks whose helpers,
    reviews and holds the caller lets go: those it stopped, and any other of its work whose
    draft still waits, however that work ended (stopped long before, done), so a draft ends with
    its card at once (`docs/adr/2026-11-11-a-draft-ends-with-its-card-and-is-never-redone.md`).
    Its work is stopped first, so letting go of a draft wakes none of it. ValueError, changing
    nothing, when it can't be dismissed."""
    with transaction(database):
        stuck = [task_id] if stuck_cards.find(database, task_id) is not None else []
        unfinished = [
            work
            for work, status, _ in execution_cards.family(database, task_id)
            if status not in TASKS.group("finished")
        ]
        stopped: list[str] = []
        for work in dict.fromkeys([*stuck, *unfinished]):
            stopped += tasks.stop(database, work, now=now, cancel_routines=False)
        stuck_cards.stopped(database, stopped, now)
        dismiss(database, task_id, now, withdrawn_reason=reason)
    return list(dict.fromkeys([*stopped, *execution_cards.holding_drafts(database, task_id)]))


@dataclass(frozen=True)
class Brought:
    """What Bring back brought: the card (`card`), with the approval cards its Dismiss took along
    (`taken`, for the caller to bring back too), or its Open item's check running now (`check`),
    which shows nothing until Atlas has looked."""

    kind: Literal["card", "check"]
    taken: tuple[str, ...] = ()


def bring_back(database: sqlite3.Connection, task_id: str, now: float) -> Brought:
    """The dismissed card is back on Home, its opportunity no longer declined. A card whose work
    was stopped and that said nothing (an expired question or draft, a stuck or asking card's
    Dismiss) would show nothing, so it stays in history and its Open item's check runs now
    instead (`next_checks.run_now`): Atlas asks again on a fresh card if it still needs the
    user, and the caller tells the user so. ValueError, changing nothing, when it isn't
    dismissed, when its Open item has another card now (an item has one card), or when its item
    can't be looked at again."""
    if card_dismissals.find(database, task_id) is None:
        raise ValueError("This card isn't dismissed.")
    card = _kept(database, task_id)
    if card.open_item_id and execution_cards.item_card(
        database, card.open_item_id, besides=task_id, now=now
    ):
        raise ValueError("Its Open item already has a card: look there, or dismiss that one first.")
    work = tasks.find(database, task_id)
    # Work that ended without a result and is no longer stuck was stopped (a card with no run of
    # its own ends failed, and stays so once stopped).
    ended = work is not None and work.status in TASKS.group("not_done")
    held = find(database, task_id)
    if (
        ended
        and stuck_cards.find(database, task_id) is None
        and not _withdrawn_saying(database, task_id)
    ):
        if card.open_item_id is None:
            raise ValueError("Its work was stopped and nothing is open behind it: ask Atlas again.")
        with transaction(database):
            next_checks.run_now(
                database, card.open_item_id, f'The user brought back "{card.title}".', now
            )
            _forget(database, task_id, held)
            # Its approval cards stay dismissed, each listed with its own Bring back.
            database.execute(
                "UPDATE card_dismissals SET with_card=NULL WHERE with_card=?", (task_id,)
            )
        return Brought("check")
    taken = card_dismissals.taken_with(database, task_id)
    with transaction(database):
        database.execute(
            "UPDATE execution_attention SET until_at=NULL,declined=0 WHERE task_id=?", (task_id,)
        )
        database.execute(
            "UPDATE execution_cards SET visible=1,shown_at=? WHERE task_id=?", (now, task_id)
        )
        _forget(database, task_id, held)
        execution_cards.came_or_went(database, task_id)
    return Brought("card", tuple(taken))


def approval_may_come_back(database: sqlite3.Connection, approval_id: str, now: float) -> None:
    """ValueError when the dismissed approval card can't come back: the Open item of the Atlas
    card whose work prepared it has another card now (an item has one card)."""
    row = database.execute(
        "SELECT task_id FROM action_reviews WHERE card_id=?", (approval_id,)
    ).fetchone()
    owner = execution_cards.owning_card(database, row[0]) if row else None
    card = execution_cards.find(database, owner) if owner else None
    if (
        card is not None
        and card.open_item_id
        and execution_cards.item_card(database, card.open_item_id, besides=card.task_id, now=now)
    ):
        raise ValueError("Its Open item already has a card: look there, or dismiss that one first.")


def _forget(database: sqlite3.Connection, task_id: str, held: Attention) -> None:
    """The card is no longer listed as dismissed, and its opportunity no longer declined."""
    card_dismissals.forget(database, task_id)
    if held.opportunity_key:
        database.execute(
            "DELETE FROM opportunity_declines WHERE opportunity_key=?", (held.opportunity_key,)
        )


def recall(database: sqlite3.Connection, task_id: str) -> None:
    """A dismissed card whose work got stuck comes back, since stuck always reaches the rep; the
    approval cards its Dismiss took stay dismissed, each listed with its own Bring back. A card
    set aside comes back too (`needed_afresh`)."""
    with transaction(database):
        needed_afresh(database, task_id)
        if database.execute(
            "UPDATE execution_attention SET declined=0,until_at=NULL "
            "WHERE task_id=? AND declined=1",
            (task_id,),
        ).rowcount:
            card_dismissals.forget(database, task_id)
            database.execute(
                "UPDATE card_dismissals SET with_card=NULL WHERE with_card=?", (task_id,)
            )


def needed_afresh(database: sqlite3.Connection, task_id: str) -> None:
    """The card's work needs the rep afresh (newly stuck, a new question, a new approval card):
    its Not now ends, so it is back now and tells them."""
    database.execute(
        "UPDATE execution_attention SET until_at=NULL WHERE task_id=? AND until_at IS NOT NULL",
        (task_id,),
    )


def back_now(database: sqlite3.Connection, task_id: str, now: float) -> bool:
    """The rep brought a card they set aside back before its morning: as `wake` does at 8am.
    Whether it is back: one already back is; one dismissed meanwhile never comes back."""
    with transaction(database):
        changed = database.execute(
            "UPDATE execution_attention SET until_at=NULL "
            "WHERE task_id=? AND declined=0 AND until_at IS NOT NULL",
            (task_id,),
        ).rowcount
        if changed:
            _came_again(database, task_id, now)
            execution_cards.surface(database, task_id, now, urgent=True)
        dismissed = database.execute(
            "SELECT 1 FROM execution_attention WHERE task_id=? AND declined=1", (task_id,)
        ).fetchone()
    return dismissed is None


def question_back_now(database: sqlite3.Connection, task_id: str) -> None:
    """The rep brought a chat's question they set aside back before its morning."""
    with transaction(database):
        database.execute("DELETE FROM question_attention WHERE task_id=?", (task_id,))


def wake(database: sqlite3.Connection, now: float) -> None:
    """Each card whose morning came is back on Home as it was. It tells the rep nothing new: a card
    notifies again only when its work needs them afresh (`needed_afresh`)."""
    rows = database.execute(
        "SELECT task_id FROM execution_attention WHERE declined=0 AND until_at<=?", (now,)
    ).fetchall()
    with transaction(database):
        for (identifier,) in rows:
            database.execute(
                "UPDATE execution_attention SET until_at=NULL WHERE task_id=?", (identifier,)
            )
            # Still true? A card whose thread the user answered meanwhile goes instead.
            if execution_cards.withdraw_if_moved_on(database, identifier, now):
                continue
            _came_again(database, identifier, now)
            execution_cards.surface(database, identifier, now, urgent=True)


def _came_again(database: sqlite3.Connection, task_id: str, now: float) -> None:
    """A card back from Not now came in front of the user now, so its day starts again: what it
    needs ends, and its result fades, at the end of that day (`card_expiry`,
    `card_liveness.faded`)."""
    database.execute("UPDATE execution_cards SET shown_at=? WHERE task_id=?", (now, task_id))


def _withdrawn_saying(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether Atlas withdrew the card after it had said something, which it can come back with."""
    dismissal = card_dismissals.find(database, task_id)
    card = execution_cards.find(database, task_id)
    return bool(dismissal and dismissal.withdrawn_reason and card and card.communication)


def _kept(database: sqlite3.Connection, task_id: str) -> execution_cards.Card:
    card = execution_cards.find(database, task_id)
    if card is None or tasks.find(database, task_id) is None:
        raise ValueError("This card is no longer kept.")
    return card


# The waits on which the work needs the rep's answer or fix, which Dismiss can't leave unanswered: a
# question card's and a stuck card's (a sign-in's too), whose Dismiss is the rep's stop.
_ASKING = frozenset(
    wait for wait, meaning in waits.WAIT_MEANINGS.items() if meaning in ("question", "stuck")
)


def _asks(database: sqlite3.Connection, task_id: str) -> list[str]:
    return [
        work
        for work, status, wait in execution_cards.family(database, task_id)
        if status == "waiting" and wait in _ASKING
    ]


def to_stop(database: sqlite3.Connection, task_id: str) -> list[str]:
    """The work the rep's Dismiss stops before the card is dismissed: the card's own while it is
    stuck, and each of its tasks waiting for their answer or fix; none for any other card."""
    stuck = [task_id] if stuck_cards.find(database, task_id) is not None else []
    return list(dict.fromkeys([*stuck, *_asks(database, task_id)]))


def _settle_notifications(database: sqlite3.Connection, task_id: str) -> None:
    notifications.settle(
        database, [task_id, *(work for work, _, _ in execution_cards.family(database, task_id))]
    )


def question_id(database: sqlite3.Connection, task_id: str) -> str | None:
    """The latest required question's exact tool call, or None when there is none."""
    newest = question_steps.newest(database, task_id)
    return newest[0] if newest else None
