"""The Stops still owed to coding jobs on the user's Mac: those whose tasks are being deleted (a
deleted chat), since a job's row in `coding_jobs` goes with its task but the job may still run on
the Mac, which may be away; and a card's Stop the Mac didn't answer (`api.mac_coding_jobs.stop`).
Kept here by the job and its Device until that Mac ends the job or has no such job
(`api.coding_job_stops` sends them each upkeep pass), or the job's time limit passes."""

import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction


@dataclass(frozen=True)
class Owed:
    job_id: str
    device_id: str


def keep(database: sqlite3.Connection, task_ids: list[str]) -> None:
    """Keep the Stop each job of these tasks on a Mac still owes there: one not ended, not yet
    stopped there. Call it in the transaction that deletes the tasks."""
    marks = ",".join("?" * len(task_ids))
    database.execute(
        "INSERT OR IGNORE INTO owed_mac_coding_stops(job_id, device_id, give_up_at)"
        " SELECT job_id, device_id, give_up_at FROM coding_jobs"
        f" WHERE task_id IN ({marks}) AND place='mac' AND device_id IS NOT NULL"
        " AND outcome IS NULL AND stop_sent=0",
        task_ids,
    )


def owe(database: sqlite3.Connection, job_id: str) -> None:
    """Keep the Stop of one job on a Mac owed there until its time limit; owing it again changes
    nothing."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO owed_mac_coding_stops(job_id, device_id, give_up_at)"
            " SELECT job_id, device_id, give_up_at FROM coding_jobs"
            " WHERE job_id=? AND place='mac' AND device_id IS NOT NULL",
            (job_id,),
        )


def due(database: sqlite3.Connection, *, now: float) -> list[Owed]:
    """The Stops still to send, past-time ones dropped: a job past its time limit has ended
    there."""
    with transaction(database):
        database.execute("DELETE FROM owed_mac_coding_stops WHERE give_up_at<=?", (now,))
    rows = database.execute("SELECT job_id, device_id FROM owed_mac_coding_stops ORDER BY job_id")
    return [Owed(job_id, device_id) for job_id, device_id in rows]


def landed(database: sqlite3.Connection, job_id: str) -> None:
    """The job's Mac ended it, or has no such job."""
    with transaction(database):
        database.execute("DELETE FROM owed_mac_coding_stops WHERE job_id=?", (job_id,))
