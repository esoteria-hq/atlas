"""The free pre-check of a schedule that watches pages, feeds or mailboxes
(`ScheduleTrigger.watches`): each watched source is read as its kind reads it
(`routine_watches.WATCH_KINDS`) and compared with the last handled snapshot before any model
call. Nothing changed: the run finishes quiet with no model call. A change reaches the run as
Atlas's own message saying what changed and when (`research_observation_context`)."""

import difflib
import json
import sqlite3
from typing import cast

from atlas import config
from atlas.api import research_observation_context
from atlas.api.routine_watches import Reading, Watch, kind_of
from atlas.authority import guarded
from atlas.harness.agent import Clock
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import Providers
from atlas.integrations.tavily import Tavily, WebError
from atlas.store import (
    allowances,
    execution_cards,
    routine_memory,
    routine_recovery,
    sessions,
    tasks,
)
from atlas.store.db import transaction


def _watches(card: execution_cards.Card | None) -> list[Watch]:
    """The pages and feeds the run's routine watched when it was admitted."""
    if card is None:
        return []
    trigger: dict[str, object] = json.loads(card.definition_json).get("trigger") or {}
    watches = trigger.get("watches")
    if not isinstance(watches, list):
        return []
    return [cast(Watch, each) for each in cast(list[object], watches) if isinstance(each, dict)]


def has_source(database: sqlite3.Connection, task: tasks.Task) -> bool:
    """Only an occurrence without a saved observation needs its initial source comparison."""
    observed = database.execute(
        "SELECT 1 FROM routine_progress WHERE task_id=? AND observation IS NOT NULL", (task.id,)
    ).fetchone()
    return bool(
        _watches(execution_cards.find(database, task.id)) and task.iterations == 0 and not observed
    )


async def prepare(
    database: sqlite3.Connection,
    task: tasks.Task,
    web: Tavily | None,
    clock: Clock,
    providers: Providers | None = None,
    computer: CloudComputer | None = None,
) -> bool:
    """Start the model only for a pending change; failed reads preserve snapshots and Stop wins."""
    card = execution_cards.find(database, task.id)
    assert card is not None
    watches = _watches(card)
    reading = Reading(database, task, clock, web, providers, computer)
    token = allowances.execution_allowance.set(allowances.ExecutionAllowance(database, task.id))
    try:

        def check() -> None:
            if not tasks.owned(database, task, now=clock().timestamp()):
                raise ValueError("This monitor stopped or lost ownership.")
            for watch in watches:
                if stopped := kind_of(watch).stopped():
                    raise ValueError(stopped)

        with guarded(check):
            snapshots = [await kind_of(watch).snapshot(reading, watch) for watch in watches]
        snapshot = (
            snapshots[0]
            if len(snapshots) == 1
            else json.dumps(
                {_watched(database, w): each for w, each in zip(watches, snapshots, strict=True)},
                sort_keys=True,
            )
        )

    except allowances.AllowanceExceeded as error:
        tasks.finish(
            database,
            task,
            "waiting",
            now=clock().timestamp(),
            wait_reason="budget",
            result=str(error),
        )
        return False
    except (WebError, ProviderError, CloudComputerError, ValueError, TimeoutError) as error:
        if tasks.owned(database, task, now=clock().timestamp()):
            transient = (
                isinstance(error, TimeoutError)
                or isinstance(error, WebError)
                and error.retryable
                or isinstance(error, ProviderError)
                and error.kind == "rate_limited"
            )
            if transient and routine_recovery.defer(
                database, task, str(error), clock().timestamp()
            ):
                tasks.finish(
                    database,
                    task,
                    "waiting",
                    now=clock().timestamp(),
                    wait_reason="routine-retry",
                    result=str(error),
                )
                return False
            tasks.finish(
                database,
                task,
                "failed",
                now=clock().timestamp(),
                result="Monitoring source could not be checked: " + str(error),
            )
        return False
    finally:
        allowances.execution_allowance.reset(token)
    if not tasks.owned(database, task, now=clock().timestamp()):
        return False
    return compare(database, task, clock, card, watches, snapshot)


def compare(
    database: sqlite3.Connection,
    task: tasks.Task,
    clock: Clock,
    card: execution_cards.Card,
    watches: list[Watch],
    snapshot: str,
) -> bool:
    row = database.execute(
        "SELECT scope,handled_snapshot,last_success_at FROM routine_memory WHERE routine_id=?",
        (card.routine_id,),
    ).fetchone()
    if row is None or row[0] != card.memory_scope:
        tasks.finish(
            database,
            task,
            "failed",
            now=clock().timestamp(),
            result="Routine sources changed during the check. Run the current definition.",
        )
        return False
    previous = row[1]
    with transaction(database):
        database.execute(
            "UPDATE routine_memory SET observed_snapshot=? WHERE routine_id=?",
            (snapshot, card.routine_id),
        )
        routine_memory.stage(database, task.id, {})
        database.execute(
            "UPDATE routine_progress SET observation=? WHERE task_id=?", (snapshot, task.id)
        )
        if previous is None or previous == snapshot:
            database.execute("UPDATE routine_progress SET quiet=1 WHERE task_id=?", (task.id,))
            tasks.finish(
                database,
                task,
                "completed",
                now=clock().timestamp(),
                result="Baseline recorded; watching for changes."
                if previous is None
                else "Checked; source unchanged.",
            )
            return False
        now = clock().timestamp()
        sessions.add_message(
            database,
            task.session_id,
            sessions.Message(
                "user",
                research_observation_context.message(
                    " and ".join(_watched(database, watch) for watch in watches),
                    snapshot,
                    previous,
                    difference(previous, snapshot),
                    last_at=row[2],
                    now=now,
                    zone=config.rep_timezone(),
                ),
                display_metadata=sessions.DisplayMetadata(from_atlas=True),
            ),
            now=now,
        )
    return True


def _watched(database: sqlite3.Connection, watch: Watch) -> str:
    """What a watch reads, as its change message names it."""
    return kind_of(watch).named(database, watch)


def difference(previous: str, current: str) -> str:
    return "\n".join(
        difflib.unified_diff(
            previous.split(), current.split(), fromfile="handled", tofile="observed"
        )
    )[:12000]
