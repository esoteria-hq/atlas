"""The worker (`atlas worker`): each look keeps each job's schedule as its kind says (the user's
config.yaml), then runs every due job of the profile, one at a time, on a lease it renews while the
run goes on, and records how each run ended."""

import asyncio
import json
import logging
import sqlite3
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import NoReturn, Protocol

import yaml
from openai import AsyncOpenAI

from atlas import host_load
from atlas.connections.reach import Using
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.providers import Providers
from atlas.proactive.builtin_jobs import builtin_jobs
from atlas.proactive.jobs import Counts, JobKind, RowJobKind
from atlas.store import emergency_stop, forget_hold, jobs, runs, trace_outbox

logger = logging.getLogger(__name__)

_CLAIMED_AS_FORGET_EVERYTHING_BEGAN = (
    "Forget everything began as it was claimed; the job runs once it has finished"
)

# How often the worker looks for due jobs: a job set due now (a new connection) waits at most this.
LOOK_EVERY = timedelta(seconds=5)

# What the worker does after each look, on the profile's database and clock.
type AfterLook = Callable[[Using], Awaitable[object]]


class Clock(Protocol):
    """The time the worker reads (`clock()`, as every clock in the engine) and how it waits; tests
    pass one they move by hand, so nothing in them really waits."""

    def __call__(self) -> datetime: ...

    async def sleep_until(self, moment: datetime) -> None: ...


class SystemClock:
    def __call__(self) -> datetime:
        return datetime.now(UTC)

    async def sleep_until(self, moment: datetime) -> None:
        await asyncio.sleep(max(0.0, (moment - self()).total_seconds()))


class _Stopped(Exception): ...


class Worker:
    """One profile's worker, on its database, with the providers its jobs reach the user's
    accounts through, its clock, the OpenAI client its jobs call the model through (None: none
    do) and the user's cloud computer (None: none of its jobs uses one). It runs the jobs of
    `kinds` only; a job of another kind is left alone."""

    def __init__(
        self,
        database: sqlite3.Connection,
        providers: Providers,
        clock: Clock,
        *,
        kinds: Mapping[str, JobKind | RowJobKind] | None = None,
        openai: AsyncOpenAI | None = None,
        cloud_computer: CloudComputer | None = None,
        after_look: Sequence[AfterLook] = (),
        ran: Callable[[], None] = lambda: None,
    ) -> None:
        self._using = Using(database, providers, clock, cloud_computer=cloud_computer)
        self._after_look = after_look
        self._ran = ran
        self._clock = clock
        self._kinds: Mapping[str, JobKind | RowJobKind] = (
            kinds if kinds is not None else builtin_jobs(openai)
        )

    @property
    def database(self) -> sqlite3.Connection:
        return self._using.database

    def seconds_until_due(self) -> float | None:
        """Seconds until the earliest job of this worker's kinds is due, or None if none exists."""
        job_ids = tuple(self._kinds)
        if not job_ids:
            return None
        marks = ",".join("?" for _ in job_ids)
        row = self._using.database.execute(
            f"SELECT MIN(next_run_at) FROM jobs WHERE id IN ({marks})", job_ids
        ).fetchone()
        if row is None or row[0] is None:
            return None
        return float(row[0]) - self._now()

    async def run(self) -> NoReturn:
        """Look for due jobs every LOOK_EVERY, counted from one look's start to the next, until
        cancelled; a look that takes longer is followed by the next at once."""
        while True:
            next_look = self._clock() + LOOK_EVERY
            await self.look()
            await self._clock.sleep_until(next_look)

    async def look(self) -> None:
        """Run every job due now, one at a time, until none is, then each of `after_look`. A run
        keeps its job on a renewed lease up to the longest its kind may take; one that raises is
        recorded as failed and tried again later
        (docs/adr/2026-10-26-background-work-keeps-going-or-says-it-stopped.md). `ran` hears of
        each run's end."""
        database = self._using.database
        if emergency_stop.is_active(database) or host_load.power_paused():
            return
        try:
            self._keep_schedules()
        except sqlite3.OperationalError as error:
            return _busy(error)
        leases = {name: kind.lease.total_seconds() for name, kind in self._kinds.items()}
        while claim := self._claim(leases):
            kind = self._kinds[claim.kind]
            in_job = runs.job.set(runs.InJob(database, claim.run_id, claim.job_id))
            try:
                self._record(claim, await self._run_held(kind, claim))
            except asyncio.CancelledError:
                self._let_go(claim)
                raise
            finally:
                runs.job.reset(in_job)
                trace_outbox.queue_job(database, claim.run_id, now=self._now())
            self._ran()
        for then in self._after_look:
            try:
                await then(self._using)
            except Exception:
                logger.exception("after the worker's look, %s failed", then)

    def _record(self, claim: jobs.Claim, ended: Counts | BaseException) -> None:
        database, now = self._using.database, self._now()
        if isinstance(ended, _Stopped):
            logger.error("job %s was %s", claim.job_id, ended)
            recorded = jobs.record_failure(database, claim, now=now, error=str(ended), cut_off=True)
        elif isinstance(ended, BaseException):
            logger.error("job %s failed", claim.job_id, exc_info=ended)
            failed = f"{type(ended).__name__}: {ended}"
            recorded = jobs.record_failure(database, claim, now=now, error=failed)
        else:
            recorded = jobs.record_success(database, claim, now=now, summary=ended)
            logger.info("job %s ok: %s", claim.job_id, json.dumps(dict(ended)))
        if not recorded and jobs.cut_off_from_outside(database, claim.run_id):
            logger.info("job %s's run ended after it was cut off from outside", claim.job_id)
        elif not recorded:
            logger.error("job %s's run ended after another worker took the job", claim.job_id)

    def _let_go(self, claim: jobs.Claim) -> None:
        try:
            jobs.let_go(self._using.database, claim, now=self._now())
        except sqlite3.Error:
            logger.exception("letting go of job %s as the worker stops failed", claim.job_id)

    def _claim(self, leases: dict[str, float]) -> jobs.Claim | None:
        """The next due job, claimed on its lease; None when none is, the database is busy, or
        Forget everything is running (docs/adr/2026-11-09-forget-everything-holds-new-work.md)."""
        if not forget_hold.free():
            return None
        try:
            claim = jobs.claim_due_job(self._using.database, now=self._now(), leases=leases)
        except sqlite3.OperationalError as error:
            return _busy(error)
        if claim is not None and not forget_hold.free():
            database, now = self._using.database, self._now()
            jobs.cut_off_run(
                database, claim.job_id, now=now, error=_CLAIMED_AS_FORGET_EVERYTHING_BEGAN
            )
            jobs.set_due_now(database, claim.job_id, now=now)
            return None
        return claim

    def _keep_schedules(self) -> None:
        for name, kind in self._kinds.items():
            if not isinstance(kind, JobKind) or kind.every is None:
                continue
            try:
                seconds = kind.every().total_seconds()
            except (ValueError, TypeError, yaml.YAMLError):
                continue
            if seconds > 0:
                jobs.set_every(self._using.database, name, seconds, now=self._now())

    async def _run_held(
        self, kind: JobKind | RowJobKind, claim: jobs.Claim
    ) -> Counts | BaseException:
        """The claimed job's run, its lease renewed every third of it while the run goes on: its
        counts, the error it raised, or why its worker stopped it (`_Stopped`)."""
        started = (
            kind.run(self._using, claim.job_id)
            if isinstance(kind, RowJobKind)
            else kind.run(self._using)
        )
        run = asyncio.ensure_future(started)
        holding = asyncio.ensure_future(self._hold(kind, claim, self._clock() + kind.longest_run))
        try:
            await asyncio.wait((run, holding), return_when=asyncio.FIRST_COMPLETED)
        finally:
            run.cancel()
            holding.cancel()
            await asyncio.wait((run, holding))
        if not run.cancelled():
            return run.exception() or run.result()
        if not holding.cancelled():
            return holding.exception() or _Stopped("stopped for no reason it said")
        return RuntimeError("the run was cancelled from inside it")

    async def _hold(
        self, kind: JobKind | RowJobKind, claim: jobs.Claim, ends_at: datetime
    ) -> NoReturn:
        held_until = datetime.fromtimestamp(claim.lease_until, UTC)
        while True:
            await self._clock.sleep_until(min(self._clock() + kind.lease / 3, ends_at))
            now = self._clock()
            if now >= ends_at:
                minutes = round(kind.longest_run.total_seconds() / 60)
                raise _Stopped(f"cut off after {minutes} minutes, the longest a run of it may take")
            try:
                held = jobs.renew_lease(
                    self._using.database, claim, until=(now + kind.lease).timestamp()
                )
            except sqlite3.Error:
                logger.exception("renewing job %s's lease failed", claim.job_id)
                if now >= held_until:
                    raise _Stopped(
                        "cut off: its lease ran out before it could be renewed"
                    ) from None
                continue
            if not held:
                raise _Stopped("stopped: another worker took the job while it ran")
            held_until = now + kind.lease

    def _now(self) -> float:
        return self._clock().timestamp()


def _busy(error: sqlite3.OperationalError) -> None:
    if "locked" not in str(error) and "busy" not in str(error):
        raise error
    logger.warning("the profile's database was busy; the worker looks again next time")
