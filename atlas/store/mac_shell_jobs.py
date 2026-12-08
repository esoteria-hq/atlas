"""Background commands started on the user's computer (`RunComputerCommand` with `background=True`),
tracked so Stop (`session.interrupt`, `task.stop`) sends `commands.stop` to that computer."""

import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction


@dataclass(frozen=True)
class Job:
    job_id: str
    task_id: str
    session_id: str
    device_id: str


def started(
    database: sqlite3.Connection,
    job_id: str,
    task_id: str,
    session_id: str,
    device_id: str,
    *,
    now: float,
) -> None:
    """Record a running background command on `device_id`; recording the same id again changes
    nothing."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO mac_shell_jobs(job_id,task_id,session_id,device_id,started_at) "
            "VALUES (?,?,?,?,?)",
            (job_id, task_id, session_id, device_id, now),
        )


def ended(database: sqlite3.Connection, job_id: str) -> None:
    """Mark `job_id` finished or explicitly stopped so Stop owes nothing to it."""
    with transaction(database):
        database.execute("UPDATE mac_shell_jobs SET stop_sent=1 WHERE job_id=?", (job_id,))


def drop(database: sqlite3.Connection, task_ids: list[str]) -> None:
    """Owe a Stop for every still-running background command of `task_ids`. In the caller's
    transaction."""
    database.executemany(
        "UPDATE mac_shell_jobs SET stopped=1 WHERE task_id=? AND stop_sent=0",
        [(task_id,) for task_id in task_ids],
    )


def drop_session(database: sqlite3.Connection, session_id: str) -> bool:
    """Owe a Stop for every still-running background command in `session_id`; whether any was
    newly stopped."""
    with transaction(database):
        cursor = database.execute(
            "UPDATE mac_shell_jobs SET stopped=1 WHERE session_id=? AND stopped=0 AND stop_sent=0",
            (session_id,),
        )
    return cursor.rowcount > 0


def stops_due(database: sqlite3.Connection) -> list[Job]:
    """Background commands whose Stop has not yet landed on their computer, oldest first."""
    rows = database.execute(
        "SELECT job_id,task_id,session_id,device_id FROM mac_shell_jobs "
        "WHERE stopped=1 AND stop_sent=0 ORDER BY started_at"
    ).fetchall()
    return [Job(*row) for row in rows]


def stop_sent(database: sqlite3.Connection, job_id: str) -> None:
    """Record that `commands.stop` landed on the computer (or the job was already gone)."""
    with transaction(database):
        database.execute("UPDATE mac_shell_jobs SET stop_sent=1 WHERE job_id=?", (job_id,))
