"""Jobs and job runs: the worker claims a due job on a lease, renews it while the run goes on, then
records how its run ended, only while the run is still the job's. Most jobs are built in, a row
each added by a migration; a kind that follows one thing each (an Atlas mailbox purchase) has a
row of its own for each, added when the thing begins (`add_job`), whose run says when it runs
next (`run_at`)."""

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store import stuck_cards
from atlas.store.db import transaction
from atlas.store.lifecycles import JOB_RUNS
from atlas.store.lifecycles import JobRunStatus as RunStatus

# How a run ended: well, raising, or cut off: still going when its worker stopped (a deploy, a
# crash), past the longest a run of its kind may take, or once its lease couldn't be kept.
type Outcome = Literal["ok", "failed", "cut_off"]

# The longest a failing job waits before it is tried again, unless its every is longer.
_LONGEST_BACKOFF = 6 * 60 * 60.0
# How long a job may fail in a row before a stuck card tells the rep (it keeps trying).
_STUCK_AFTER = 24 * 60 * 60.0
# What each job keeps doing, in the rep's words.
_DOES = {
    "rolodex.read": "reading your mail and calendar",
    "link.purchases": "following your Link purchases",
    "calendar.offers": "following replies to the times you offered",
    "atlas_mailboxes.renewal": "following when your Atlas mailboxes end",
    "memory.upkeep": "learning from what you tell it",
    "skill.review": "reviewing your week for skills",
    "lessons.review": "learning from what you did with its cards",
}
# What a job's stuck card says it keeps doing, when connecting the user's accounts again is not
# what helps: the memory upkeep and the reviews read only Atlas's own records.
_STUCK_REASONS = {
    "memory.upkeep": "Atlas has failed to learn from what you said to it for a day. It keeps trying"
    " every few hours, and reads everything you said since when it next runs.",
    "skill.review": "Atlas's weekly look back over your requests has failed twice in a row. It"
    " tries again next week; no skill changes without you.",
    "lessons.review": "Atlas's weekly look at what you did with its cards has failed twice in a"
    " row. It tries again next week; what it learned before stays as it is.",
}
# What a run cut off because its worker stopped (a deploy, a crash) says.
_WORKER_STOPPED = "the worker stopped before it finished"
# A job's next run while it has nothing left to do: 9999-12-31.
RESTING = 253402300799.0


@dataclass(frozen=True)
class Job:
    id: str
    kind: str
    every_seconds: float
    next_run_at: float
    # Until when a worker holds it; None while none does.
    lease_until: float | None
    # How its last run ended; None until it has run.
    last_status: Outcome | None
    # Failed or cut-off runs in a row.
    failure_streak: int
    last_error: str | None


@dataclass(frozen=True)
class JobRun:
    id: int
    job_id: str
    started_at: float
    finished_at: float | None
    status: RunStatus
    # What the run did, in counts.
    summary: dict[str, int]
    error: str | None


@dataclass(frozen=True)
class Claim:
    """A due job a worker now holds until `lease_until`, and the run it is recording."""

    job_id: str
    kind: str
    run_id: int
    lease_until: float


def claim_due_job(
    database: sqlite3.Connection, *, now: float, leases: Mapping[str, float]
) -> Claim | None:
    """Take the lease of one due job whose kind is in `leases` (seconds a run of each kind may
    hold its job), or None when none is due. The same update moves its next run on by its every,
    so a run is never repeated, and starts its run record; a run its worker left unfinished is
    marked cut off. A job whose lease is still held is never claimed, so two workers never run
    one job at once."""
    if not leases:
        return None
    kinds = ", ".join("?" * len(leases))
    with transaction(database):
        due = database.execute(
            f"SELECT id, kind FROM jobs WHERE kind IN ({kinds}) AND next_run_at <= ?"
            " AND (lease_until IS NULL OR lease_until <= ?) ORDER BY next_run_at, id LIMIT 1",
            (*leases, now, now),
        ).fetchone()
        if due is None:
            return None
        job_id, kind = cast(tuple[str, str], due)
        lease_until = now + leases[kind]
        database.execute(
            "UPDATE jobs SET lease_until = ?, next_run_at = ? + every_seconds WHERE id = ?",
            (lease_until, now, job_id),
        )
        # A run still marked running had its worker stop under it (a deploy, a crash).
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
    """Hold the claimed job until `until`, its run still going. False when the run is no longer
    the job's (its worker went so long without renewing that another took the job): the job's
    lease is then left to the run that holds it."""
    with transaction(database):
        renewed = database.execute(
            "UPDATE jobs SET lease_until = ? WHERE id = ? AND EXISTS (SELECT 1 FROM job_runs"
            " WHERE id = ? AND job_id = jobs.id AND status = 'running')",
            (until, claim.job_id, claim.run_id),
        )
    return renewed.rowcount == 1


def set_due_now(database: sqlite3.Connection, job_id: str, *, now: float) -> None:
    """Make the job due, so the worker runs it on its next look, or as soon as the run going ends
    (a newly connected account to read). A job due sooner already is left as it is."""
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
    """A job of `kind` of its own (one thing it follows, named by `job_id`), first due at
    `next_run_at`; a job there already under that id is left as it is. A failed run is tried again
    after its backoff from `every_seconds`."""
    with transaction(database):
        database.execute(
            "INSERT INTO jobs (id, kind, every_seconds, next_run_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (id) DO NOTHING",
            (job_id, kind, every_seconds, next_run_at),
        )


def run_at(database: sqlite3.Connection, job_id: str, at: float) -> None:
    """The job's next run is at `at` (`RESTING`: none), whenever it was due before."""
    with transaction(database):
        database.execute("UPDATE jobs SET next_run_at = ? WHERE id = ?", (at, job_id))


def set_every(
    database: sqlite3.Connection, job_id: str, every_seconds: float, *, now: float
) -> None:
    """Run the job every `every_seconds` from now on (the rep's config changed): its next run
    moves by as much as its every does, so it follows the run before it by the new every; a job
    due already stays due. A job running so already is left as it is."""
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
    """The claimed run ended well: recorded with its counts, the job's streak of failures ended
    and its lease let go. The next run stays where the claim (or a job set due since) put it.
    False, recording nothing, when the run is no longer the job's (`_end_run`)."""
    with transaction(database):
        if not _end_run(database, claim, now, "ok", summary=summary):
            return False
        database.execute(
            "UPDATE jobs SET lease_until = NULL, last_status = 'ok', failure_streak = 0,"
            " last_error = NULL WHERE id = ?",
            (claim.job_id,),
        )
        stuck_cards.withdraw(database, "job:" + claim.job_id)
    return True


def record_failure(
    database: sqlite3.Connection, claim: Claim, *, now: float, error: str, cut_off: bool = False
) -> bool:
    """The claimed run failed with `error`, or was `cut_off` (stopped by its worker: it ran past
    the longest a run of its kind may take, or its lease couldn't be kept): recorded, the job's
    lease let go and its streak of failures grown. Its next try waits twice its every for the
    first failure in a row, twice as long for each one after, up to six hours. A job failing for
    a day in a row makes one stuck card, taken off when it runs well again. False, recording
    nothing, when the run is no longer the job's (`_end_run`)."""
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
    """The claimed run was stopped because its worker is stopping (a deploy, or Forget everything
    stopping the engine's loops): recorded cut off and the job's lease let go, and the job due
    again at once, since the run its claim moved the schedule past never finished, so the next
    look takes it rather than a lease or an every later. Its streak of failures stays as it was:
    the job didn't fail. False, recording nothing, when the run is no longer the job's
    (`_end_run`)."""
    with transaction(database):
        if not _end_run(database, claim, now, "cut_off", error=_WORKER_STOPPED):
            return False
        database.execute(
            "UPDATE jobs SET lease_until = NULL, next_run_at = MIN(next_run_at, ?) WHERE id = ?",
            (now, claim.job_id),
        )
    return True


def cut_off_run(database: sqlite3.Connection, job_id: str, *, now: float, error: str) -> None:
    """The job's run going, if one is, stopped from outside it (Forget everything): recorded cut
    off with `error` and the job's lease let go. Its worker finds at its next renewal that the run
    is no longer its own and stops it, recording nothing more; a run that ends first records
    nothing either (`_end_run`). Its schedule and streak of failures stay as they were."""
    with transaction(database):
        stopped = database.execute(
            "UPDATE job_runs SET status = 'cut_off', finished_at = ?, error = ?"
            " WHERE job_id = ? AND status = 'running'",
            (now, error, job_id),
        )
        if stopped.rowcount:
            database.execute("UPDATE jobs SET lease_until = NULL WHERE id = ?", (job_id,))


def cut_off_from_outside(database: sqlite3.Connection, job_run_id: int) -> bool:
    """Whether the job run was cut off from outside it, as `cut_off_run` records it (Forget
    everything): an expected end. Another worker taking the job marks the run cut off too, but
    with no end time (`claim_due_job`), as nobody saw it end."""
    row = database.execute(
        "SELECT 1 FROM job_runs WHERE id = ? AND status = 'cut_off' AND finished_at IS NOT NULL",
        (job_run_id,),
    ).fetchone()
    return row is not None


def still_running(database: sqlite3.Connection, job_run_id: int) -> bool:
    """Whether the job run is still going: not ended, nor cut off by its worker or from outside."""
    row = database.execute("SELECT status FROM job_runs WHERE id = ?", (job_run_id,)).fetchone()
    return row is not None and row[0] == "running"


def last_started(database: sqlite3.Connection, job_id: str) -> float | None:
    """When the job's last run started; None before it ever ran."""
    (at,) = database.execute(
        "SELECT MAX(started_at) FROM job_runs WHERE job_id = ?", (job_id,)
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
    """End the claimed run's record, inside the caller's transaction; False when it no longer
    reads running: another worker took the job (`claim_due_job` marked the run cut off) and the
    job, its lease and its record are that worker's now, so nothing else may be written."""
    counted = {} if summary is None else {"summary": json.dumps(dict(summary))}
    return JOB_RUNS.move(
        database,
        claim.run_id,
        status,
        sources=("running",),
        sets={"finished_at": now, **counted, "error": error},
    )


def _failing_since(database: sqlite3.Connection, job_id: str) -> float:
    """When the job's current streak of failed runs began."""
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
