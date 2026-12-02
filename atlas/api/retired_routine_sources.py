"""Saved routines on retired change sources pause with one card until the rep chooses new timing."""

import json
import sqlite3
import uuid

from atlas.api import event_choices
from atlas.api.routine_readiness import EVENT_PRODUCTS
from atlas.harness.agent import Agent
from atlas.proactive.schedules import next_run
from atlas.store import routine_automation, routines, watched_stuck_cards
from atlas.store.db import transaction

_KEY = "retired-routine-source:"
_REASON = (
    "This routine is paused because its selected app no longer tells Atlas when something "
    "changes. Choose a set time in Routines, or tell Atlas when it should run instead."
)


def unsupported(routine: routines.Routine) -> bool:
    """Whether the routine starts on a change from an app whose change notices were removed."""
    trigger = json.loads(routine.trigger_json)
    return (
        trigger.get("kind") == "event"
        and trigger.get("source") not in EVENT_PRODUCTS
        and trigger.get("source") != "custom.webhook"
    )


def reconcile(agent: Agent, database: sqlite3.Connection, now: float) -> None:
    """Pause newly retired routines before dispatch, notify once, and settle repaired/deleted ones.
    The card runs no model; Try again rechecks its definition and never chooses the rep's time."""
    for key in watched_stuck_cards.keys(database, _KEY):
        routine = routines.find(database, key[len(_KEY) :])
        if routine is None or routine.deleted or not unsupported(routine):
            with transaction(database):
                if routine is not None and not routine.deleted and routine.enabled:
                    routine_automation.resume_tree(database, routine.id, now, next_run)
                watched_stuck_cards.settle(database, key, now)
    for routine in routines.list_routines(database):
        key = _KEY + routine.id
        card_id = watched_stuck_cards.open_task(database, key)
        if not unsupported(routine) or not routine.enabled and card_id is None:
            continue
        with transaction(database):
            if routine.enabled:
                for task_id in routine_automation.pause_tree(database, routine.id, now):
                    agent.stop_descendants(task_id)
                database.execute(
                    "UPDATE routines SET enabled=0,revision=revision+1 WHERE id=? AND enabled=1",
                    (routine.id,),
                )
                event_choices.pause(agent, database, routine.id, now)
            if card_id is not None:
                watched_stuck_cards.wait_again(database, card_id, now)
                continue
            task = agent.admit(uuid.uuid4().hex, _REASON, trigger="event", toolset="proactive")
            watched_stuck_cards.opened(
                database,
                key,
                task.id,
                title=routine.name,
                text=_REASON,
                origin_id=routine.id,
                fix="try_again",
                connector=None,
                now=now,
            )
            database.execute(
                "UPDATE execution_cards SET routine_id=?,origin_kind='routine',definition_json=? "
                "WHERE task_id=?",
                (routine.id, json.dumps(routines.definition(database, routine)), task.id),
            )
