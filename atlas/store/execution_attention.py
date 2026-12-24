"""Atlas card attention:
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
    attention_budget,
    card_dismissals,
    execution_cards,
    first_discovery,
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
    """Its notices settled; its work and its approval cards stay as they are. ValueError when no
    card is kept for `task_id`."""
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
    """Set a chat's question aside until `until`; the run keeps waiting and an answer still takes.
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
    """When a chat's question set aside comes back; None when it isn't set aside or its morning
    came."""
    row = database.execute(
        "SELECT until_at,question_id FROM question_attention WHERE task_id=?", (task_id,)
    ).fetchone()
    return (
        float(row[0]) if row and row[0] > now and row[1] == question_id(database, task_id) else None
    )


def chat_question(database: sqlite3.Connection, task_id: str) -> tasks.Task:
    """ValueError unless `task_id` is a chat's run waiting for the user's answer."""
    task = tasks.find(database, task_id)
    if task is None or task.status != "waiting" or task.wait_reason != "answer":
        raise ValueError("This card is no longer kept.")
    return task


def dismiss(
    database: sqlite3.Connection, task_id: str, now: float, *, withdrawn_reason: str | None = None
) -> None:
    """Remove the card for good, kept for Bring back. The caller dismisses its prepared approval
    cards and first stops what `to_stop` names: ValueError, changing nothing, while that work still
    holds it. With `withdrawn_reason`, Atlas withdrew it and no opportunity counts as declined."""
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
        if withdrawn_reason is None:
            first_discovery.seen(database, task_id, now)
        if held.optional_opportunity and held.opportunity_key and withdrawn_reason is None:
            database.execute(
                "INSERT INTO opportunity_declines VALUES(?,?,?) ON CONFLICT(opportunity_key) "
                "DO UPDATE SET evidence_signature=excluded.evidence_signature,"
                "declined_at=excluded.declined_at",
                (held.opportunity_key, held.evidence_signature, now),
            )
        execution_cards.came_or_went(database, task_id)


def withdraw(
    database: sqlite3.Connection, task_id: str, now: float, reason: str
) -> list[str] | None:
    """Atlas withdraws the card for `reason`: its work stops first, so nothing holds it, then it is
    dismissed. Returns the tasks the caller lets go, any whose draft still waits included
    (docs/adr/2026-11-11-a-draft-ends-with-its-card-and-is-never-redone.md); None, changing
    nothing, for a card no longer kept, which has nothing left to take off Home."""
    with transaction(database):
        if _still_kept(database, task_id) is None:
            return None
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
        _dismiss(database, task_id, now, reason)
        if (
            "went unanswered" not in reason.lower()
            and not database.execute(
                "SELECT 1 FROM task_notifications "
                "WHERE task_id=? AND device_id IS NOT NULL LIMIT 1",
                (task_id,),
            ).fetchone()
        ):
            attention_budget.drop_unrung_offer(database, task_id)
    return list(dict.fromkeys([*stopped, *execution_cards.holding_drafts(database, task_id)]))


@dataclass(frozen=True)
class Brought:
    kind: Literal["card", "check"]
    taken: tuple[str, ...] = ()


def bring_back(database: sqlite3.Connection, task_id: str, now: float) -> Brought:
    """A stopped card that said nothing stays in history and its Open item's check runs now
    instead (`check`). ValueError, changing nothing, when it isn't dismissed, its Open item has
    another card now, or its item can't be looked at again."""
    if card_dismissals.find(database, task_id) is None:
        raise ValueError("This card isn't dismissed.")
    card = _kept(database, task_id)
    if card.open_item_id and execution_cards.item_card(
        database, card.open_item_id, besides=task_id, now=now
    ):
        raise ValueError("Its Open item already has a card: look there, or dismiss that one first.")
    held = find(database, task_id)
    if _stopped_saying_nothing(database, task_id):
        if card.open_item_id is None:
            raise ValueError("Its work was stopped and nothing is open behind it: ask Atlas again.")
        with transaction(database):
            next_checks.run_now(
                database, card.open_item_id, f'The user brought back "{card.title}".', now
            )
            _forget(database, task_id, held)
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
        attention_budget.reopen_offer(database, task_id, now=now)
        execution_cards.came_or_went(database, task_id)
    return Brought("card", tuple(taken))


def approval_may_come_back(database: sqlite3.Connection, approval_id: str, now: float) -> None:
    """ValueError when the Open item whose card prepared the approval card has another card now."""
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
    card_dismissals.forget(database, task_id)
    if held.opportunity_key:
        database.execute(
            "DELETE FROM opportunity_declines WHERE opportunity_key=?", (held.opportunity_key,)
        )


def recall(database: sqlite3.Connection, task_id: str, *, now: float = 0.0) -> None:
    """A dismissed or set-aside card whose work got stuck comes back; the approval cards its
    Dismiss took stay dismissed."""
    with transaction(database):
        needed_afresh(database, task_id)
        if database.execute(
            "UPDATE execution_attention SET declined=0,until_at=NULL "
            "WHERE task_id=? AND declined=1",
            (task_id,),
        ).rowcount:
            card_dismissals.forget(database, task_id)
            attention_budget.reopen_offer(database, task_id, now=now)
            database.execute(
                "UPDATE card_dismissals SET with_card=NULL WHERE with_card=?", (task_id,)
            )


def needed_afresh(database: sqlite3.Connection, task_id: str) -> None:
    """The card's work needs the user afresh: its Not now ends and it is back now."""
    database.execute(
        "UPDATE execution_attention SET until_at=NULL WHERE task_id=? AND until_at IS NOT NULL",
        (task_id,),
    )


def back_now(database: sqlite3.Connection, task_id: str, now: float) -> bool:
    """As `wake` does at 8am. Whether it is back: one already back is; one dismissed meanwhile
    never comes back."""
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
    with transaction(database):
        database.execute("DELETE FROM question_attention WHERE task_id=?", (task_id,))


def wake(database: sqlite3.Connection, now: float) -> None:
    """Each card whose morning came is back on Home as it was; it notifies again only when its
    work needs the user afresh (`needed_afresh`)."""
    rows = database.execute(
        "SELECT task_id FROM execution_attention WHERE declined=0 AND until_at<=?", (now,)
    ).fetchall()
    if not rows:
        return
    with transaction(database):
        for (identifier,) in rows:
            database.execute(
                "UPDATE execution_attention SET until_at=NULL WHERE task_id=?", (identifier,)
            )
            if execution_cards.withdraw_if_moved_on(database, identifier, now):
                continue
            _came_again(database, identifier, now)
            execution_cards.surface(database, identifier, now, urgent=True)


def _came_again(database: sqlite3.Connection, task_id: str, now: float) -> None:
    database.execute("UPDATE execution_cards SET shown_at=? WHERE task_id=?", (now, task_id))


def _stopped_saying_nothing(database: sqlite3.Connection, task_id: str) -> bool:
    work = tasks.find(database, task_id)
    return (
        work is not None
        and work.status in TASKS.group("not_done")
        and stuck_cards.find(database, task_id) is None
        and not _withdrawn_saying(database, task_id)
    )


def _withdrawn_saying(database: sqlite3.Connection, task_id: str) -> bool:
    dismissal = card_dismissals.find(database, task_id)
    card = execution_cards.find(database, task_id)
    return bool(dismissal and dismissal.withdrawn_reason and card and card.communication)


def _kept(database: sqlite3.Connection, task_id: str) -> execution_cards.Card:
    card = _still_kept(database, task_id)
    if card is None:
        raise ValueError("This card is no longer kept.")
    return card


def _still_kept(database: sqlite3.Connection, task_id: str) -> execution_cards.Card | None:
    card = execution_cards.find(database, task_id)
    return card if card is not None and tasks.find(database, task_id) is not None else None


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
    """The work the user's Dismiss stops first: the card's own while it is stuck, and each of its
    tasks waiting for an answer or fix."""
    stuck = [task_id] if stuck_cards.find(database, task_id) is not None else []
    return list(dict.fromkeys([*stuck, *_asks(database, task_id)]))


def _settle_notifications(database: sqlite3.Connection, task_id: str) -> None:
    notifications.settle(
        database, [task_id, *(work for work, _, _ in execution_cards.family(database, task_id))]
    )


def question_id(database: sqlite3.Connection, task_id: str) -> str | None:
    newest = question_steps.newest(database, task_id)
    return newest[0] if newest else None
