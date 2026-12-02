"""A send goes once (`repeats`): a card reaching people, made by work the user's words didn't
start, that repeats one Atlas already made, of the same kind from the same account, still waiting
for the user or gone in the last day (on its way, sent, or not known whether it went), to the same
people or place, on the same thread, with the same words, answering the same message. It covers
every send that makes a card: an email, a Slack message (in a channel, a DM or a thread), a text,
an invite, a website send, and a held tool action that tells people (a comment, compared by its
tool and arguments, not the live evidence it was checked against); one that goes with no card (a
comment under Always allow) is never compared. A send that failed, or one the user dismissed or
saved to Drafts, is no repeat: `dismissed_repeats` keeps a dismissed reply dismissed, and a saved
one in Drafts. A run of a routine never repeats a send another run of that same routine made,
whoever made the routine and whatever started the
run (its schedule or an event): sending its message again is what a routine is for, and the rule
is for different runs reacting to the same thing. The user's Run now is their ask and repeats
nothing. A run whose routine is gone is compared like any other work."""

import sqlite3
from typing import cast

from atlas.card_kinds import facts
from atlas.store import action_reviews, approvals, card_recipients, routines, tasks
from atlas.store.approvals import Card, JsonObject
from atlas.store.card_threads import thread_of

# How long a send that went stays one a new card repeats.
DAY = 86400.0
# What a payload says it does, beside its words: a calendar change's action and event, a website
# send's page. What it answers is compared on its own (`_what_it_answers`).
_DOES = ("action", "event_id", "url")
# A held tool action's call, without the live evidence its card keeps beside it.
_THE_CALL = ("tool", "arguments")


def repeats(
    database: sqlite3.Connection, card: Card, task: tasks.Task, *, now: float
) -> Card | None:
    """The card that `card`, which `task`'s run just proposed, repeats, the newest: still waiting,
    or gone since a day before `now`, as Atlas proposed it or as it went after the user's edits.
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
    """Whether `other` was made by another run (another occurrence) of the routine whose run
    `run` is."""
    if run is None:
        return False
    made_it = action_reviews.task_for(database, other.id)
    then = routines.run_for(database, made_it) if made_it else None
    return (
        then is not None and then.routine_id == run.routine_id and then.occurrence != run.occurrence
    )


def _send(card: Card, payload: JsonObject) -> object:
    """What a send of `card`'s kind with `payload` is: who or where it reaches, its thread, its
    words (the fields its card lets the user change, else a held action's call) and what it does
    and answers."""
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
    """What a reply answers: the answered message's id when the payload keeps one (an email's,
    whose card also counts the thread's messages, which grow by the reply that went; a Slack
    DM's), else what it keeps of it (a text's sender and words, from `answers`, the newest text
    from someone else, not the `replying_to` its card shows)."""
    answered: object = payload["answers"] if "answers" in payload else payload.get("replying_to")
    if not isinstance(answered, dict):
        return answered
    kept = cast(JsonObject, answered)
    return kept.get("message_id") or kept
