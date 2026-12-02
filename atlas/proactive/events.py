"""Durable direct Atlas admission for already verified source observations, no classifier: a
wake-up whose first message is Atlas's own account of the change, never the user's words."""

import json
import sqlite3
import uuid
from dataclasses import dataclass

from atlas.config import decision_model, execution_policy, rep_timezone
from atlas.harness.agent import Agent
from atlas.proactive import event_messages
from atlas.store import (
    first_discovery,
    next_checks,
    observations,
    open_item_asks,
    open_items,
    round_started,
    tasks,
)
from atlas.store.db import transaction
from atlas.store.observations import Observation as Observation


def enqueue(
    agent: Agent,
    database: sqlite3.Connection,
    observation: Observation,
    now: float,
    *,
    label: str | None = None,
) -> str | None:
    """Atomically retain context and admission; saturation leaves the verified caller retryable.

    The wake-up's first message says what changed, when, and gives a first look; it is recorded
    as no direction from the user. A job that only waits for the user (`label`: why it waits)
    stores its label alone, with no snapshot, since no model reads it. An ordinary Wake-up starts
    here, once the Decision model let its change through, and so does one the hourly round
    started for an Open item (origin "round"), its first message naming the item, why and what
    the round read, and one an Open item's Next check started when it came due (origin "check",
    its card's `origin_kind` 'check'), its first message naming the item, why, its sources and
    live cards and whose-move steps. Its card belongs to the Open item named, or to the open item
    already citing the change's source; nothing waits for the Coordinator
    (docs/adr/2026-11-05-jevs-wake-starts-a-wake-up-directly.md). An app's change on a deal whose
    Wake-up still waits to start joins that Wake-up instead (`observations.waiting_wake_up`),
    whose Task note names it (`task_context._arrived_with`)."""
    with transaction(database):
        receipt = observations.receive(database, observation, now)
        if receipt.admitted:
            return receipt.task_id or receipt.id
        toolset = _toolset(database, receipt.id, observation)
        if label is None and observation.origin == "event" and toolset == "wake_up":
            waiting = observations.waiting_wake_up(
                database, observation, _citing_item(database, observation)
            )
            if waiting is not None and observations.admit(database, receipt.id, waiting):
                return waiting
        if tasks.queued_count(database) >= execution_policy().queued_tasks:
            observations.waiting(database, observation, why="the task queue is full", now=now)
            return None
        identifier, session = receipt.id, uuid.uuid4().hex
        start = _start(database, observation, receipt.id, label)
        task = agent.admit(
            session, start.heading, trigger="event", toolset=toolset, model_text=start.text
        )
        observations.admit(database, identifier, task.id)
        database.execute(
            (
                "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
                "origin_id,open_item_id) VALUES(?,NULL,?,?,?,?,?)"
            ),
            (
                task.id,
                event_messages.holding_heading(database, observation),
                now,
                start.origin_kind,
                identifier,
                start.open_item,
            ),
        )
        round_started.admitted(database, task.id)
        database.execute(
            "UPDATE discovery_batches SET task_id=? WHERE observation_id=?", (task.id, identifier)
        )
        database.execute(
            "INSERT INTO routine_progress(task_id,progress_json,quiet) VALUES(?,?,1)",
            (task.id, "{}"),
        )
        database.execute(
            "UPDATE tasks SET status='ready',owner=NULL,lease_until=0 WHERE id=?", (task.id,)
        )
        return task.id


@dataclass(frozen=True)
class _Start:
    """How a Wake-up starts, built once from what started it: its first lines, the text its run
    reads (None for a job that only waits, which no model reads) and its card's origin and Open
    item."""

    heading: str
    text: str | None
    origin_kind: str
    open_item: str | None


def _start(
    database: sqlite3.Connection, observation: Observation, receipt: str, label: str | None
) -> _Start:
    """An app's change starts with what changed and a first look. One the hourly round started
    (origin "round") names the Open item it found, why and what it read; one the hourly tidy-up
    started (origin "tidy_up") names the item's card it found out of date and what changed. Its
    card is an event's, which the user sees with no second decision, and belongs to the Open item
    named. One an item's Next check started (origin "check") names the item, why, its sources
    and live cards and what to do by whose move it is; its card is a check's, which goes
    straight to the user too."""
    if observation.origin == "check" and label is None:
        return _check(database, observation)
    if observation.origin in ("round", "tidy_up"):
        heading = event_messages.found_by_round(observation, rep_timezone())
        look = event_messages.round_look(observation.context)
        item = observation.context.get("item")
        return _Start(
            label or heading,
            None if label else heading + "\n" + look,
            "event",
            item if isinstance(item, str) else None,
        )
    if label:
        return _Start(label, None, observation.origin, None)
    heading = event_messages.noticed(
        observation,
        event_messages.account(database, observation.connection_id),
        rep_timezone(),
    )
    snapshot = observations.context_of(observation)
    look = event_messages.first_look(snapshot, rep_timezone()) + event_messages.checked_sender(
        snapshot
    )
    return _Start(
        heading,
        heading + "\n" + look + _item_hint(database, receipt),
        observation.origin,
        _citing_item(database, observation),
    )


def _check(database: sqlite3.Connection, observation: Observation) -> _Start:
    """The Wake-up of an Open item's Next check come due, named for its item."""
    identifier = str(observation.context.get("item", ""))
    item = open_items.get(database, identifier)
    heading = event_messages.check_due(observation, rep_timezone())
    said = next_checks.context(database, identifier, now=observation.occurred_at)
    steps = event_messages.check_steps(identifier, item.done_when if item else "")
    return _Start(
        heading,
        heading + "\n" + said + "\n" + steps,
        "check",
        identifier or None,
    )


def _citing_item(database: sqlite3.Connection, observation: Observation) -> str | None:
    """The open item already citing the change's source (its email thread, document or record),
    which its card belongs to from the start, so a run on that item holds it at pickup
    (`store.open_item_runs`); None while none does: its run claims one."""
    item = open_items.citing_change(database, observation)
    return item.id if item else None


def _item_hint(database: sqlite3.Connection, receipt: str) -> str:
    """The Decision model's guess at the Open item a change it let through is about, and its
    verdict when the change ends that item: a hint, never the answer. Jev only routes: no Open
    item changes until the Wake-up checks the guess, and the card telling the user how the item
    ended is the one to close it, since publishing ends the run. Then what the user asked to hear
    of the item, when they asked for it (`_asked_to_hear`)."""
    item = observations.decided_item(database, receipt)
    if not item:
        return ""
    ends = observations.decided_score(database, receipt, "ends_item")
    if ends < decision_model().yes_at:
        guess = (
            f"\nThe check that let this change wake you guessed it is about Open item {item}; "
            "check that item (UpdateOpenItems read with its id) before relying on it."
        )
    else:
        guess = (
            f"\nThe check that let this change wake you guessed it is about Open item {item} and "
            f"judged that the change ends it (ends_item {ends:.2f}): what its done-when describes "
            "happened, or it no longer applies. Check that item (UpdateOpenItems read with its "
            "id) before relying on it. If it is over, close it: with the card that tells the user "
            "how it ended (PublishResultCard closes_item), or with UpdateOpenItems close when "
            "they needn't hear."
        )
    return guess + _asked_to_hear(database, item)


def _asked_to_hear(database: sqlite3.Connection, item_id: str) -> str:
    """The user's own words behind the item, when work they asked for made it or wrote onto it,
    and that a card tells them only what those words ask to hear. The item's words are Atlas's
    and can leave the ask out: live, told only the item's id, a Wake-up on a passed check showed
    "CI is green now" to a user who asked to hear when CI fails (ESO-285, 2 runs in 6)."""
    item = open_items.get(database, item_id)
    words = open_item_asks.asked_words(database, item) if item else None
    if words is None:
        return ""
    quoted = json.dumps(words, ensure_ascii=False)
    stop = "" if words.rstrip().endswith((".", "!", "?")) else "."
    return (
        f"\nThe user asked for this item in their own words: {quoted}{stop} Tell them only what "
        "those words ask to hear. Other news about it (a check passed, even after a failure you "
        "told them of; a comment; nothing changed) goes on the item, with no card."
    )


def _toolset(database: sqlite3.Connection, receipt: str, observation: Observation) -> str:
    """The kind of run a wake-up is: first discovery's batch, a Connection assessment of a new
    account or Mac (which never asks), else an ordinary Wake-up."""
    if first_discovery.for_observation(database, receipt):
        return "first_discovery"
    whole = observation.source in observations.WHOLE_CONNECTION
    return "connection_assessment" if whole else "wake_up"
