"""The background commands a task started on its cloud computer, followed until its run has been
told how each ended and the line its watch matched."""

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from atlas.store import tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS
from atlas.text_security import redact

WAIT: Final = "background-command"
OUTPUT_KEPT = 4000


def _untold(of: str = "") -> str:
    return (
        f"{of}dropped=0 AND ({of}outcome IS NOT NULL AND {of}outcome_told=0 "
        f"OR {of}watched IS NOT NULL AND {of}watched_told=0)"
    )


@dataclass(frozen=True)
class Followed:
    command_id: str
    task_id: str
    session_id: str
    trigger: str
    epoch: int
    give_up_at: float
    started_at: float


@dataclass(frozen=True)
class News:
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
    """Starting the same command id again changes nothing."""
    with transaction(database):
        database.execute(
            "INSERT INTO background_commands(command_id,task_id,command,watch,give_up_at,"
            "started_at) VALUES(?,?,?,?,?,?) ON CONFLICT(command_id) DO NOTHING",
            (command_id, task_id, command, watch, give_up_at, now),
        )


def following(database: sqlite3.Connection) -> list[Followed]:
    rows = database.execute(
        "SELECT b.command_id,b.task_id,t.session_id,t.trigger,t.epoch,b.give_up_at,"
        "b.started_at "
        "FROM background_commands b JOIN tasks t ON t.id=b.task_id "
        "WHERE b.dropped=0 AND b.outcome IS NULL AND t.stop_requested=0 AND t.superseded=0 "
        f"AND t.status NOT IN {TASKS.sql('finished')} ORDER BY b.started_at"
    ).fetchall()
    return [Followed(*row) for row in rows]


def observed(database: sqlite3.Connection, command_id: str, receipt: Mapping[str, object]) -> None:
    """A dropped command, or one already ended, keeps what it had."""
    with transaction(database):
        _observe(database, command_id, receipt)


def heard(database: sqlite3.Connection, command_id: str, receipt: Mapping[str, object]) -> None:
    """What the receipt shows is kept and counts as told."""
    with transaction(database):
        _observe(database, command_id, receipt)
        database.execute(
            "UPDATE background_commands SET watched_told=watched_told OR watched IS NOT NULL,"
            "outcome_told=outcome_told OR outcome IS NOT NULL WHERE command_id=?",
            (command_id,),
        )


def take_news(database: sqlite3.Connection, task_id: str) -> list[News]:
    """Oldest command first, now counted as told. Call it inside the transaction that writes the
    news into the conversation."""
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
    return bool(
        database.execute(
            "SELECT 1 FROM background_commands WHERE task_id=? AND dropped=0 "
            "AND (outcome IS NULL OR outcome_told=0 OR watched IS NOT NULL AND watched_told=0)",
            (task_id,),
        ).fetchone()
    )


def wake(database: sqlite3.Connection, *, now: float) -> None:
    woken = with_news(database)
    if woken:
        tasks.wake_waiting(database, woken, WAIT, now=now)


def with_news(database: sqlite3.Connection) -> list[str]:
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
    """Nothing untold is told. In the caller's transaction."""
    database.executemany(
        "UPDATE background_commands SET dropped=1 WHERE task_id=?",
        [(task_id,) for task_id in task_ids],
    )


def _observe(database: sqlite3.Connection, command_id: str, receipt: Mapping[str, object]) -> None:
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
