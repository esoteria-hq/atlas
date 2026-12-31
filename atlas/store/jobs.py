"""Jobs and job runs: the worker claims a due job on a lease, renews it while the run goes on, then
records how its run ended, only while the run is still the job's."""

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, cast

from atlas.store import stuck_cards
from atlas.store.db import transaction
from atlas.store.lifecycles import JOB_RUNS
from atlas.store.lifecycles import JobRunStatus as RunStatus

type Outcome = Literal["ok", "failed", "cut_off"]

_LONGEST_BACKOFF = 6 * 60 * 60.0
_STUCK_AFTER = 24 * 60 * 60.0
_DOES = {
    "rolodex.read": "reading your mail and calendar",
    "link.purchases": "following your Link purchases",
    "calendar.offers": "following replies to the times you offered",
    "memory.upkeep": "learning from what you tell it",
    "skill.review": "reviewing your week for skills",
    "lessons.review": "learning from what you did with its cards",
}
_STUCK_REASONS = {
    "memory.upkeep": "Atlas has failed to learn from what you said to it for a day. It keeps trying"
    " every few hours, and reads everything you said since when it next runs.",
    "skill.review": "Atlas's weekly look back over your requests has failed twice in a row. It"
    " tries again next week; no skill changes without you.",
    "lessons.review": "Atlas's weekly look at what you did with its cards has failed twice in a"
    " row. It tries again next week; what it learned before stays as it is.",
}
_WORKER_STOPPED = "the worker stopped before it finished"
NEVER = datetime(9999, 12, 31, 23, 59, 59, tzinfo=UTC).timestamp()


@dataclass(frozen=True)
class Job:
    id: str
    kind: str
    every_seconds: float
    next_run_at: float
    lease_until: float | None
    last_status: Outcome | None
    failure_streak: int
    last_error: str | None


@dataclass(frozen=True)
class JobRun:
    id: int
    job_id: str
    started_at: float
    finished_at: float | None
    status: RunStatus
    summary: dict[str, int]
    error: str | None


@dataclass(frozen=True)
class Claim:
    job_id: str
    kind: str
    run_id: int
    lease_until: float


def claim_due_job(
    database: sqlite3.Connection, *, now: float, leases: Mapping[str, float]
) -> Claim | None:
    """Take the lease of one due job whose kind is in `leases` (seconds a run of each may hold it),
    or None when none is due. The same update moves its next run on, so a run is never repeated; a
    job whose lease is still held is never claimed."""
    if not leases:
        return None
    kinds = ", ".join("?" * len(leases))
    due_sql = (
        f"SELECT id, kind FROM jobs WHERE kind IN ({kinds}) AND next_run_at <= ?"
        " AND (lease_until IS NULL OR lease_until <= ?) ORDER BY next_run_at, id LIMIT 1"
    )
    due_params = (*leases, now, now)
    if database.execute(due_sql, due_params).fetchone() is None:
        return None
    with transaction(database):
        due = database.execute(due_sql, due_params).fetchone()
        if due is None:
            return None
        job_id, kind = cast(tuple[str, str], due)
        lease_until = now + leases[kind]
        database.execute(
            "UPDATE jobs SET lease_until = ?, next_run_at = ? + every_seconds WHERE id = ?",
            (lease_until, now, job_id),
        )
        database.execute(
            "UPDATE job_runs SET status = 'cut_off', error = ? WHERE job_id = ?"
            " AND status = 'running'",
            (_WORKER_STOPPED, job_id),
        )
        run = database.execute(
            "INSERT INTO job_runs (job_id, started_at) VALUES (?, ?)", (job_id, now)
        )
    return Claim(job_id, kind, cast(int, run.lastrowid), lease_until)


def renew_lease(database: sqlite3.Connection, claim: Claim, *, until: float) -> bool:
    """Hold the claimed job until `until`. False when the run is no longer the job's; the lease is
    then left to the run that holds it."""
    with transaction(database):
        renewed = database.execute(
            "UPDATE jobs SET lease_until = ? WHERE id = ? AND EXISTS (SELECT 1 FROM job_runs"
            " WHERE id = ? AND job_id = jobs.id AND status = 'running')",
            (until, claim.job_id, claim.run_id),
        )
    return renewed.rowcount == 1


def set_due_now(database: sqlite3.Connection, job_id: str, *, now: float) -> None:
    """Make the job due on the worker's next look, or once the run going ends; a job due sooner is
    left as it is."""
    with transaction(database):
        database.execute(
            "UPDATE jobs SET next_run_at = MIN(next_run_at, ?) WHERE id = ?", (now, job_id)
        )


def add_job(
    database: sqlite3.Connection,
    job_id: str,
    kind: str,
    *,
    every_seconds: float,
    next_run_at: float,
) -> None:
    """A job of `kind` of its own, first due at `next_run_at`; a job already under `job_id` is left
    as it is."""
    with transaction(database):
        database.execute(
            "INSERT INTO jobs (id, kind, every_seconds, next_run_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (id) DO NOTHING",
            (job_id, kind, every_seconds, next_run_at),
        )


def run_at(database: sqlite3.Connection, job_id: str, at: float) -> None:
    """The job's next run is at `at` (`NEVER`: none), whenever it was due before."""
    with transaction(database):
        database.execute("UPDATE jobs SET next_run_at = ? WHERE id = ?", (at, job_id))


def set_every(
    database: sqlite3.Connection, job_id: str, every_seconds: float, *, now: float
) -> None:
    """Run the job every `every_seconds` from now on: its next run moves by as much as its every
    does, and a job due already stays due."""
    row = database.execute("SELECT every_seconds FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None or float(row[0]) == every_seconds:
        return
    with transaction(database):
        database.execute(
            "UPDATE jobs SET next_run_at = CASE WHEN next_run_at <= :now THEN next_run_at"
            " ELSE next_run_at + :every - every_seconds END, every_seconds = :every"
            " WHERE id = :job AND every_seconds != :every",
            {"now": now, "every": every_seconds, "job": job_id},
        )


def record_success(
    database: sqlite3.Connection, claim: Claim, *, now: float, summary: Mapping[str, int]
) -> bool:
    """The claimed run ended well; the next run stays where the claim (or a job set due since) put
    it. False, recording nothing, when the run is no longer the job's."""
    with transaction(database):
        if not _end_run(database, claim, now, "ok", summary=summary):
            return False
        database.execute(
            "UPDATE jobs SET lease_until = NULL, last_status = 'ok', failure_streak = 0,"
            " last_error = NULL WHERE id = ?",
            (claim.job_id,),
        )
        stuck_cards.release(database, "job:" + claim.job_id)
    return True


def record_failure(
    database: sqlite3.Connection, claim: Claim, *, now: float, error: str, cut_off: bool = False
) -> bool:
    """The claimed run failed with `error`, or was `cut_off`. Its next try backs off from twice its
    every, doubling up to six hours; a day of failures makes one stuck card. False, recording
    nothing, when the run is no longer the job's."""
    status: Outcome = "cut_off" if cut_off else "failed"
    with transaction(database):
        if not _end_run(database, claim, now, status, error=error):
            return False
        every, streak = cast(
            tuple[float, int],
            database.execute(
                "SELECT every_seconds, failure_streak + 1 FROM jobs WHERE id = ?", (claim.job_id,)
            ).fetchone(),
        )
        database.execute(
            "UPDATE jobs SET lease_until = NULL, last_status = ?, failure_streak = ?,"
            " last_error = ?, next_run_at = ? WHERE id = ?",
            (status, streak, error, now + _backoff(every, streak), claim.job_id),
        )
        if now - _failing_since(database, claim.job_id) >= _STUCK_AFTER:
            words = _DOES.get(claim.kind, "running one of its jobs")
            stuck_cards.raise_card(
                database,
                key="job:" + claim.job_id,
                title="Atlas can't keep " + words,
                reason=_STUCK_REASONS.get(
                    claim.kind,
                    f"Atlas has failed at {words} for a day. It keeps trying every few hours;"
                    " check that your accounts are still connected in Connectors.",
                ),
                now=now,
            )
    return True


def let_go(database: sqlite3.Connection, claim: Claim, *, now: float) -> bool:
    """The claimed run was stopped because its worker is stopping: recorded cut off, the job due
    again at once and its failure streak kept. False, recording nothing, when the run is no longer
    the job's."""
    with transaction(database):
        if not _end_run(database, claim, now, "cut_off", error=_WORKER_STOPPED):
            return False
        database.execute(
            "UPDATE jobs SET lease_until = NULL, next_run_at = MIN(next_run_at, ?) WHERE id = ?",
            (now, claim.job_id),
        )
    return True


def cut_off_run(database: sqlite3.Connection, job_id: str, *, now: float, error: str) -> None:
    """The job's run going, if one is, stopped from outside it (Forget everything); its worker
    finds out at its next renewal and records nothing more. Its schedule and failure streak stay."""
    with transaction(database):
        stopped = database.execute(
            "UPDATE job_runs SET status = 'cut_off', finished_at = ?, error = ?"
            " WHERE job_id = ? AND status = 'running'",
            (now, error, job_id),
        )
        if stopped.rowcount:
            database.execute("UPDATE jobs SET lease_until = NULL WHERE id = ?", (job_id,))


def cut_off_from_outside(database: sqlite3.Connection, job_run_id: int) -> bool:
    """Whether the job run was cut off from outside it, as `cut_off_run` records it; a run another
    worker cut off has no end time and doesn't count."""
    row = database.execute(
        "SELECT 1 FROM job_runs WHERE id = ? AND status = 'cut_off' AND finished_at IS NOT NULL",
        (job_run_id,),
    ).fetchone()
    return row is not None


def still_running(database: sqlite3.Connection, job_run_id: int) -> bool:
    """Whether the job run is still going: not ended, nor cut off by its worker or from outside."""
    row = database.execute("SELECT status FROM job_runs WHERE id = ?", (job_run_id,)).fetchone()
    return row is not None and row[0] == "running"


def last_completed(database: sqlite3.Connection, job_id: str) -> float | None:
    """When the job's last run that ended well started; None before one finished."""
    (at,) = database.execute(
        "SELECT MAX(started_at) FROM job_runs WHERE job_id = ? AND status = 'ok'", (job_id,)
    ).fetchone()
    return None if at is None else float(at)


def _end_run(
    database: sqlite3.Connection,
    claim: Claim,
    now: float,
    status: Outcome,
    *,
    summary: Mapping[str, int] | None = None,
    error: str | None = None,
) -> bool:
    counted = {} if summary is None else {"summary": json.dumps(dict(summary))}
    return JOB_RUNS.move(
        database,
        claim.run_id,
        status,
        sources=("running",),
        sets={"finished_at": now, **counted, "error": error},
    )


def _failing_since(database: sqlite3.Connection, job_id: str) -> float:
    (since,) = database.execute(
        "SELECT MIN(started_at) FROM job_runs WHERE job_id = ? AND started_at > COALESCE("
        "(SELECT MAX(started_at) FROM job_runs WHERE job_id = ? AND status = 'ok'), 0)",
        (job_id, job_id),
    ).fetchone()
    return float(since)


def _backoff(every: float, streak: int) -> float:
    return max(every, min(every * 2**streak, _LONGEST_BACKOFF))


def find_job(database: sqlite3.Connection, job_id: str) -> Job:
    """The job; raises KeyError when there is no such job."""
    row = database.execute(
        "SELECT id, kind, every_seconds, next_run_at, lease_until, last_status, failure_streak,"
        " last_error FROM jobs WHERE id = ?",
        (job_id,),
    ).fetchone()
    if row is None:
        raise KeyError(job_id)
    return Job(*row)


def job_runs(database: sqlite3.Connection) -> list[JobRun]:
    """Every job's runs, in the order they started."""
    rows = database.execute(
        "SELECT id, job_id, started_at, finished_at, status, summary, error FROM job_runs"
        " ORDER BY started_at, id"
    ).fetchall()
    return [
        JobRun(id_, job_id, started, finished, status, json.loads(summary), error)
        for id_, job_id, started, finished, status, summary, error in rows
    ]
