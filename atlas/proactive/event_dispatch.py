"""Admit verified observations under their frozen accepted workflow or as Atlas's own wake-up;
a routine's run hears the change in Atlas's words, outside any untrusted payload."""

import sqlite3

from atlas.config import rep_timezone
from atlas.harness.agent import Agent
from atlas.proactive import event_choice_questions, event_messages, events, scheduler
from atlas.store import event_ownership, observations, routine_observe, routines, tasks
from atlas.store.db import transaction

# The label of a job that only waits for the user's choice; no model reads it.
WAITING_FOR_A_CHOICE = (
    "Waiting for the user to choose which routine handles this change. Nothing runs until they "
    "choose; their choice starts that routine."
)


def enqueue(
    agent: Agent, database: sqlite3.Connection, observation: observations.Observation, now: float
) -> str | None:
    """A captured owner never falls back to ambient work after Pause, Stop, deletion or edits.

    Active owners take the event; with only paused owners it is held aside until one changes;
    owners that ended since capture (a completed goal, a passed horizon) release it to Atlas."""
    with transaction(database):
        receipt = observations.receive(database, observation, now)
        if receipt.admitted:
            return receipt.task_id or receipt.id
        captured = event_ownership.owners(database, receipt.id)
        active_captured = _handle_observe_owners(database, observation, receipt.id, captured, now)
        if not active_captured:
            return _queued(
                database, observation, events.enqueue(agent, database, observation, now), now
            )
        current = [routines.find(database, owner.routine_id) for owner in active_captured]
        if any(
            routine is None or routine.deleted or routine.revision != owner.revision
            for owner, routine in zip(active_captured, current, strict=True)
        ):
            observations.cancel(
                database, observation, why="the routine watching it was deleted or changed"
            )
            return receipt.id
        live = [
            (owner, routine)
            for owner, routine in zip(active_captured, current, strict=True)
            if routine and routine.enabled
        ]
        if not live:
            held = [
                (routine.id, routine.revision)
                for routine in current
                if routine and event_ownership.paused(database, routine.id)
            ]
            if held:
                observations.hold(database, receipt.id, held)
                observations.waiting(
                    database, observation, why="the routine watching it is paused", now=now
                )
                return None
            return _queued(
                database, observation, events.enqueue(agent, database, observation, now), now
            )
        owners = [owner for owner, _ in live]
        if len(owners) > 1 and not event_ownership.compatible(database, owners):
            return _decision(agent, database, observation, receipt.id, now)
        routine = live[0][1]
        admission = scheduler.enqueue(
            agent,
            database,
            routine,
            now,
            occurrence="observation:" + receipt.id,
            change=watched(database, observation),
        )
        if admission.task_id:
            observations.admit(database, receipt.id, admission.task_id)
            event_ownership.taken_by(database, receipt.id, owners)
        if admission.status == "off":
            observations.waiting(
                database, observation, why="the routine watching it is switched off", now=now
            )
            return None
        return _queued(database, observation, admission.task_id, now)


def _handle_observe_owners(
    database: sqlite3.Connection,
    observation: observations.Observation,
    receipt_id: str,
    captured: list[event_ownership.Owner],
    now: float,
) -> list[event_ownership.Owner]:
    """Record shadow-mode audit rows for `observe` owners without interfering with sibling active
    routines or ambient work; returns only non-observe owners."""
    active: list[event_ownership.Owner] = []
    for owner in captured:
        if not owner.observe:
            active.append(owner)
            continue
        routine = routines.find(database, owner.routine_id)
        if routine is None or routine.deleted or routine.revision != owner.revision:
            revision = routine.revision if routine is not None else owner.revision
            routine_observe.record(
                database,
                routine_observe.ObserveRecord(
                    routine_id=owner.routine_id,
                    revision=revision,
                    occurrence="observation:" + receipt_id,
                    source=observation.source,
                    resource=observation.resource,
                    decision="cancelled_revision_changed",
                    reason=(
                        f"captured at revision {owner.revision}, now revision {revision}"
                        + (" (deleted)" if routine is None or routine.deleted else "")
                    ),
                ),
                now=now,
            )
        elif routine.enabled and routine.mode == "observe":
            routine_observe.record(
                database,
                routine_observe.ObserveRecord(
                    routine_id=routine.id,
                    revision=routine.revision,
                    occurrence="observation:" + receipt_id,
                    source=observation.source,
                    resource=observation.resource,
                    decision="would_run",
                    reason=watched(database, observation),
                ),
                now=now,
            )
    return active


def _queued(
    database: sqlite3.Connection,
    observation: observations.Observation,
    task_id: str | None,
    now: float,
) -> str | None:
    if task_id is None:
        observations.waiting(database, observation, why="the task queue is full", now=now)
    return task_id


def watched(database: sqlite3.Connection, observation: observations.Observation) -> str:
    """The line a routine's run reads about a change it handles."""
    return event_messages.watched(
        observation, event_messages.account(database, observation.connection_id), rep_timezone()
    )


def _decision(
    agent: Agent,
    database: sqlite3.Connection,
    observation: observations.Observation,
    receipt_id: str,
    now: float,
) -> str | None:
    task_id = events.enqueue(agent, database, observation, now, label=WAITING_FOR_A_CHOICE)
    if task_id is None:
        return None
    database.execute(
        "UPDATE observation_owners SET decision_task_id=? WHERE observation_id=?",
        (task_id, receipt_id),
    )
    task = tasks.claim(database, task_id, agent.owner, now=now)
    assert task is not None
    event_choice_questions.ask(database, task, receipt_id, 0, now)
    return task_id
