"""The background commands a task started on its cloud computer, followed until its run has been
told how each ended and the line its watch matched. What the run is told comes from the command's
receipt the cloud computer saved, read by its command id, so it survives the engine restarting or
losing the cloud computer meanwhile. A task waits on them (`WAIT`) when its run answers before
they end, and is woken when there is news; a run that failed or was stopped never waits on them,
and the commands of a task that ended are no longer read. The user's Stop drops whatever is still
untold."""

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from atlas.store import tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS
from atlas.text_security import redact

# The wait of a task whose run ended while its background commands still had news to come.
WAIT: Final = "background-command"
# How much of an ended command's output is kept to tell: its end, where results and errors are.
OUTPUT_KEPT = 4000


def _untold(of: str = "") -> str:
    """The condition on a row (`of` its table's alias and a dot) that holds news untold."""
    return (
        f"{of}dropped=0 AND ({of}outcome IS NOT NULL AND {of}outcome_told=0 "
        f"OR {of}watched IS NOT NULL AND {of}watched_told=0)"
    )


@dataclass(frozen=True)
class Followed:
    """A command still running as far as the engine knows, with who may read its receipt."""

    command_id: str
    task_id: str
    session_id: str
    trigger: str
    epoch: int
    give_up_at: float


@dataclass(frozen=True)
class News:
    """What the run hasn't been told of one command: the line its watch matched, how it ended."""

    command_id: str
    command: str
    watch: str | None
    watched: str | None
    outcome: dict[str, object] | None


def started(
    database: sqlite3.Connection,
    command_id: str,
    task_id: str,
    command: str,
    watch: str | None,
    *,
    give_up_at: float,
    now: float,
) -> None:
    """Follow a command the task just started; starting the same command id again changes
    nothing."""
    with transaction(database):
        database.execute(
            "INSERT INTO background_commands(command_id,task_id,command,watch,give_up_at,"
            "started_at) VALUES(?,?,?,?,?,?) ON CONFLICT(command_id) DO NOTHING",
            (command_id, task_id, command, watch, give_up_at, now),
        )


def following(database: sqlite3.Connection) -> list[Followed]:
    """The commands whose end hasn't been read, of tasks still going on (not ended, stopped or
    superseded), whose runs can still be told."""
    rows = database.execute(
        "SELECT b.command_id,b.task_id,t.session_id,t.trigger,t.epoch,b.give_up_at "
        "FROM background_commands b JOIN tasks t ON t.id=b.task_id "
        "WHERE b.dropped=0 AND b.outcome IS NULL AND t.stop_requested=0 AND t.superseded=0 "
        f"AND t.status NOT IN {TASKS.sql('finished')} ORDER BY b.started_at"
    ).fetchall()
    return [Followed(*row) for row in rows]


def observed(database: sqlite3.Connection, command_id: str, receipt: Mapping[str, object]) -> None:
    """Keep what a read of the command's saved receipt shows: the line its watch matched, and
    how it ended once it isn't running. A dropped command, or one already ended, keeps what it
    had."""
    with transaction(database):
        _observe(database, command_id, receipt)


def heard(database: sqlite3.Connection, command_id: str, receipt: Mapping[str, object]) -> None:
    """The run read the receipt itself (starting the command, or asking after it): what it
    shows is kept and counts as told."""
    with transaction(database):
        _observe(database, command_id, receipt)
        database.execute(
            "UPDATE background_commands SET watched_told=watched_told OR watched IS NOT NULL,"
            "outcome_told=outcome_told OR outcome IS NOT NULL WHERE command_id=?",
            (command_id,),
        )


def take_news(database: sqlite3.Connection, task_id: str) -> list[News]:
    """The task's untold news, oldest command first, now counted as told. Call it inside the
    transaction that writes the news into the conversation."""
    rows = database.execute(
        "SELECT command_id,command,watch,CASE WHEN watched_told=0 THEN watched END,"
        "CASE WHEN outcome_told=0 THEN outcome END FROM background_commands "
        f"WHERE task_id=? AND {_untold()} ORDER BY started_at",
        (task_id,),
    ).fetchall()
    database.execute(
        "UPDATE background_commands SET watched_told=watched_told OR watched IS NOT NULL,"
        f"outcome_told=outcome_told OR outcome IS NOT NULL WHERE task_id=? AND {_untold()}",
        (task_id,),
    )
    return [
        News(command_id, command, watch, watched, json.loads(outcome) if outcome else None)
        for command_id, command, watch, watched, outcome in rows
    ]


def awaited(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the task still has news to come from a background command: one still running, or
    news it hasn't been told."""
    return bool(
        database.execute(
            "SELECT 1 FROM background_commands WHERE task_id=? AND dropped=0 "
            "AND (outcome IS NULL OR outcome_told=0 OR watched IS NOT NULL AND watched_told=0)",
            (task_id,),
        ).fetchone()
    )


def wake(database: sqlite3.Connection, *, now: float) -> None:
    """Ready each task waiting on its background commands that has news for its run."""
    woken = with_news(database)
    if woken:
        tasks.wake_waiting(database, woken, WAIT, now=now)


def with_news(database: sqlite3.Connection) -> list[str]:
    """The tasks waiting on their background commands that have news for their run, which the
    next `wake` wakes."""
    return [
        row[0]
        for row in database.execute(
            "SELECT DISTINCT b.task_id FROM background_commands b JOIN tasks t ON t.id=b.task_id "
            "WHERE t.status='waiting' AND t.wait_reason=? AND t.stop_requested=0 "
            f"AND t.superseded=0 AND {_untold('b.')}",
            (WAIT,),
        )
    ]


def drop(database: sqlite3.Connection, task_ids: list[str]) -> None:
    """The user stopped these tasks: their commands are no longer read, and nothing untold is
    told. In the caller's transaction."""
    database.executemany(
        "UPDATE background_commands SET dropped=1 WHERE task_id=?",
        [(task_id,) for task_id in task_ids],
    )


def _observe(database: sqlite3.Connection, command_id: str, receipt: Mapping[str, object]) -> None:
    """Keep the receipt's watched line and outcome, a credential they show (a CLI login's
    token) scrubbed first."""
    watched = receipt.get("watched")
    if isinstance(watched, str) and watched:
        watched = redact(watched)
        database.execute(
            "UPDATE background_commands SET watched=? "
            "WHERE command_id=? AND dropped=0 AND watched IS NULL",
            (watched, command_id),
        )
    status = receipt.get("status")
    if isinstance(status, str) and status != "running":
        output = redact(str(receipt.get("output") or ""))
        outcome = {
            "status": status,
            "exit_code": receipt.get("exit_code"),
            "timed_out": receipt.get("timed_out") is True,
            "output": output[-OUTPUT_KEPT:],
            "cut": receipt.get("cut") is True or len(output) > OUTPUT_KEPT,
        }
        database.execute(
            "UPDATE background_commands SET outcome=? "
            "WHERE command_id=? AND dropped=0 AND outcome IS NULL",
            (json.dumps(outcome), command_id),
        )
