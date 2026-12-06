"""A send goes once (`repeats`): a card reaching people, made by work the user's words didn't
start, that repeats one Atlas already made."""

import sqlite3
from typing import cast

from atlas.card_kinds import facts
from atlas.store import action_reviews, approvals, card_recipients, routines, tasks
from atlas.store.approvals import Card, JsonObject
from atlas.store.card_threads import thread_of

DAY = 86400.0
_DOES = ("action", "event_id", "url")
_THE_CALL = ("tool", "arguments")


def repeats(
    database: sqlite3.Connection, card: Card, task: tasks.Task, *, now: float
) -> Card | None:
    """The newest card that `card` repeats: still waiting, or gone since a day before `now`.
    None when there is none."""
    run = routines.run_for(database, task)
    if run is not None and run.run_now:
        return None
    return next(
        (
            other
            for other in approvals.sends_since(database, card.kind, card.connection_id, now - DAY)
            if other.id != card.id
            and any(
                _send(other, payload) == _send(card, card.payload)
                for payload in (other.payload, other.proposed_payload)
                if payload is not None
            )
            and not _another_run_of_its_routine(database, run, other)
        ),
        None,
    )


def _another_run_of_its_routine(
    database: sqlite3.Connection, run: routines.RunFor | None, other: Card
) -> bool:
    if run is None:
        return False
    made_it = action_reviews.task_for(database, other.id)
    then = routines.run_for(database, made_it) if made_it else None
    return (
        then is not None and then.routine_id == run.routine_id and then.occurrence != run.occurrence
    )


def _send(card: Card, payload: JsonObject) -> object:
    reach = card_recipients.reach(card.kind, payload, card.account)
    kind = facts(card.kind)
    words = sorted(kind.editable | set(kind.revised_fields)) or _THE_CALL
    return (
        frozenset(person.casefold() for person in reach.people),
        reach.place,
        reach.within,
        thread_of(card.kind, payload),
        {field: payload.get(field) for field in words},
        {field: payload.get(field) for field in _DOES},
        _what_it_answers(payload),
    )


def _what_it_answers(payload: JsonObject) -> object:
    answered: object = payload["answers"] if "answers" in payload else payload.get("replying_to")
    if not isinstance(answered, dict):
        return answered
    kept = cast(JsonObject, answered)
    return kept.get("message_id") or kept
