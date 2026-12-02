"""The worker runs the profile's due jobs, one at a time, each on its lease, and records every run:
the built-in read, the schedule kept at most once, failures backing off, a run that goes on past
its lease keeping its job, a job set due now, and a kind with a job of its own for each thing it
follows. Time is a clock the test moves; nothing sleeps."""

import asyncio
import itertools
import sqlite3
from collections.abc import Iterator
from contextlib import ExitStack, closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from atlas import paths
from atlas.connections.reach import Using
from atlas.integrations.providers import Providers
from atlas.proactive.jobs import Counts, JobKind, RowJobKind
from atlas.proactive.worker import LOOK_EVERY, Worker
from atlas.store import forget_hold, jobs
from atlas.store.db import connect
from atlas.store.jobs import (
    RESTING,
    Claim,
    add_job,
    claim_due_job,
    find_job,
    job_runs,
    run_at,
    set_due_now,
)
from tests.fakes.clock import MovableClock
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

START = datetime(2026, 10, 10, 9, 0, tzinfo=UTC)
# The longest a run of the tests' kinds may take, unless a test says otherwise.
LONGEST = timedelta(hours=2)


def started(database: sqlite3.Connection) -> list[str]:
    """When each run started, as the time of day."""
    return [f"{datetime.fromtimestamp(run.started_at, UTC):%H:%M}" for run in job_runs(database)]


class Failing:
    """The read, failing its first `times` runs with the error a provider gave."""

    def __init__(self, times: int) -> None:
        self.left = times

    async def __call__(self, _: Using) -> Counts:
        self.left -= 1
        if self.left >= 0:
            raise RuntimeError("Gmail isn't answering")
        return {"people": 3}


class Recording:
    """The read, noting the time of each run it makes."""

    def __init__(self, clock: MovableClock) -> None:
        self.clock = clock
        self.runs: list[str] = []

    async def __call__(self, _: Using) -> Counts:
        self.runs.append(f"{self.clock.now:%H:%M}")
        return {}


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(START)


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


async def _nothing(using: Using) -> Counts:
    return {}


# The job row the worker's tests follow: the old Rolodex reading's, which every profile still has.
JOB = "rolodex.read"


async def test_a_job_missed_for_hours_runs_once_then_every_15_minutes_from_then(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    worker = Worker(
        database, Providers(), clock, kinds={JOB: JobKind(_nothing, longest_run=LONGEST)}
    )
    await worker.look()
    clock.now = START + timedelta(hours=3)  # the worker was stopped

    await worker.look()
    await worker.look()
    clock.now += timedelta(minutes=14)
    await worker.look()
    clock.now += timedelta(minutes=1)
    await worker.look()

    assert started(database) == ["09:00", "12:00", "12:15"]


async def test_a_job_runs_as_often_as_its_kind_says_from_the_next_look(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    every = [timedelta(minutes=5)]
    worker = Worker(
        database,
        Providers(),
        clock,
        kinds={JOB: JobKind(_nothing, longest_run=LONGEST, every=lambda: every[0])},
    )

    for minutes in range(0, 18):  # 09:00 to 09:17, every minute
        clock.now = START + timedelta(minutes=minutes)
        await worker.look()
    every_five = find_job(database, JOB).every_seconds
    every[0] = timedelta(minutes=30)
    for minutes in range(18, 50):  # 09:18 to 09:49
        clock.now = START + timedelta(minutes=minutes)
        await worker.look()

    assert every_five == 300
    # The run of 09:15 is followed 30 minutes after it, once its kind says 30.
    assert started(database) == ["09:00", "09:05", "09:10", "09:15", "09:45"]


async def test_each_failure_in_a_row_waits_twice_as_long_and_a_success_ends_the_streak(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    worker = Worker(
        database,
        Providers(),
        clock,
        kinds={"rolodex.read": JobKind(Failing(2), longest_run=LONGEST)},
    )

    for _ in range(8 * 6):  # every 10 minutes for 8 hours
        await worker.look()
        clock.now += timedelta(minutes=10)

    # Failed at 09:00, tried again after 30 minutes, failed, after an hour; then every 15.
    assert started(database)[:5] == ["09:00", "09:30", "10:30", "10:50", "11:10"]
    assert [run.status for run in job_runs(database)][:4] == ["failed", "failed", "ok", "ok"]
    assert job_runs(database)[0].error == "RuntimeError: Gmail isn't answering"
    assert job_runs(database)[2].summary == {"people": 3}


async def test_a_job_that_keeps_failing_is_still_tried_every_six_hours(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    worker = Worker(
        database,
        Providers(),
        clock,
        kinds={"rolodex.read": JobKind(Failing(99), longest_run=LONGEST)},
    )

    for _ in range(2 * 24 * 2):  # every half hour for two days
        await worker.look()
        clock.now += timedelta(minutes=30)

    starts = [run.started_at for run in job_runs(database)]
    waits = [round((later - earlier) / 3600, 1) for earlier, later in itertools.pairwise(starts)]
    assert waits[:7] == [0.5, 1.0, 2.0, 4.0, 6.0, 6.0, 6.0]


async def test_a_job_failing_for_a_day_makes_one_stuck_card_that_leaves_once_it_works(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    failing = Failing(99)
    worker = Worker(
        database, Providers(), clock, kinds={"rolodex.read": JobKind(failing, longest_run=LONGEST)}
    )

    def stuck() -> list[tuple[str, int]]:
        return database.execute(
            "SELECT s.reason,(SELECT count(*) FROM task_notifications n WHERE n.task_id=s.task_id)"
            " FROM stuck_cards s"
        ).fetchall()

    for _ in range(24 * 2 - 1):  # every half hour for a day, less the last look
        await worker.look()
        clock.now += timedelta(minutes=30)
    assert stuck() == []
    for _ in range(2 * 12):  # every half hour for twelve more hours
        await worker.look()
        clock.now += timedelta(minutes=30)
    assert stuck() == [
        (
            "Atlas has failed at reading your mail and calendar for a day. It keeps trying every"
            " few hours; check that your accounts are still connected in Connectors.",
            1,
        )
    ]
    failing.left = 0
    clock.now += timedelta(hours=6)
    await worker.look()
    assert stuck() == []


async def test_a_failing_job_shows_its_streak_and_last_error_until_it_works(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    worker = Worker(
        database,
        Providers(),
        clock,
        kinds={"rolodex.read": JobKind(Failing(2), longest_run=LONGEST)},
    )

    await worker.look()
    clock.now += timedelta(minutes=30)
    await worker.look()
    failing = find_job(database, "rolodex.read")
    clock.now += timedelta(hours=1)
    await worker.look()
    working = find_job(database, "rolodex.read")

    assert (failing.last_status, failing.failure_streak, failing.last_error) == (
        "failed",
        2,
        "RuntimeError: Gmail isn't answering",
    )
    assert (working.last_status, working.failure_streak, working.last_error) == ("ok", 0, None)


async def test_a_job_one_worker_holds_is_never_run_by_a_second_even_when_due(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    second_read = Recording(clock)
    with closing(connect()) as elsewhere:
        second = Worker(
            elsewhere,
            Providers(),
            clock,
            kinds={"rolodex.read": JobKind(second_read, longest_run=LONGEST)},
        )

        async def long_first_read(_: Using) -> Counts:
            if clock.now == START:
                clock.now += timedelta(minutes=20)  # past its next run, inside its hour's lease
                await second.look()
            return {}

        first = Worker(
            database,
            Providers(),
            clock,
            kinds={
                "rolodex.read": JobKind(
                    long_first_read, longest_run=LONGEST, lease=timedelta(hours=1)
                )
            },
        )
        await first.look()  # 09:00, and at 09:20 again, overdue
        while_held = list(second_read.runs)
        clock.now += timedelta(minutes=15)
        await second.look()

    assert while_held == []
    assert second_read.runs == ["09:35"]


async def test_a_job_set_due_now_runs_on_the_next_look(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    read = Recording(clock)
    worker = Worker(
        database, Providers(), clock, kinds={"rolodex.read": JobKind(read, longest_run=LONGEST)}
    )
    await worker.look()
    clock.now += timedelta(minutes=1)
    await worker.look()

    set_due_now(database, "rolodex.read", now=clock().timestamp())  # a new connection
    await worker.look()

    assert read.runs == ["09:00", "09:01"]


async def test_a_job_set_due_during_its_run_runs_again_as_soon_as_it_ends(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    runs: list[str] = []

    async def read_with_more_to_read(_: Using) -> Counts:
        runs.append(f"{clock.now:%H:%M}")
        clock.now += timedelta(minutes=2)
        if len(runs) < 3:
            set_due_now(database, "rolodex.read", now=clock().timestamp())
        return {}

    worker = Worker(
        database,
        Providers(),
        clock,
        kinds={"rolodex.read": JobKind(read_with_more_to_read, longest_run=LONGEST)},
    )
    await worker.look()
    await worker.look()

    assert runs == ["09:00", "09:02", "09:04"]


async def test_a_run_going_on_past_its_lease_keeps_its_job_and_is_recorded_once(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    """A checkout can take longer than any lease picked for it (PR #134 issue 09): a run still
    working keeps its job, so it is never cut off, nor run a second time by another worker."""
    second_read = Recording(clock)
    with closing(connect()) as elsewhere:
        second = Worker(
            elsewhere, Providers(), clock, kinds={JOB: JobKind(second_read, longest_run=LONGEST)}
        )

        async def long_first_read(_: Using) -> Counts:
            if clock.now != START:
                return {}  # the run it was due for while the first went on
            for _minute in range(40):  # 40 minutes, well past its 15-minute lease
                clock.now += timedelta(minutes=1)
                await asyncio.sleep(0)  # the worker renews the lease meanwhile
                await second.look()
            return {"people": 2}

        await Worker(
            database, Providers(), clock, kinds={JOB: JobKind(long_first_read, longest_run=LONGEST)}
        ).look()

    assert second_read.runs == []
    assert [(run.status, run.summary) for run in job_runs(database)] == [
        ("ok", {"people": 2}),
        ("ok", {}),
    ]
    assert find_job(database, JOB).lease_until is None


async def test_a_run_whose_worker_stops_is_cut_off_and_lets_go_of_its_job_at_once(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    """A deploy stops the worker mid-run: the run is recorded cut off and the job is free at
    once, so the next worker takes it when it is due, not a lease later."""
    reading = asyncio.Event()

    async def read_until_stopped(_: Using) -> Counts:
        reading.set()
        await asyncio.Event().wait()
        return {}

    stopping = Worker(
        database,
        Providers(),
        clock,
        kinds={JOB: JobKind(read_until_stopped, longest_run=LONGEST)},
    )
    look = asyncio.create_task(stopping.look())
    await reading.wait()
    look.cancel()  # a deploy restarts the worker mid-run
    await asyncio.wait((look,))
    read = Recording(clock)
    restarted = Worker(
        database, Providers(), clock, kinds={JOB: JobKind(read, longest_run=LONGEST)}
    )
    clock.now = START + timedelta(minutes=1)
    set_due_now(database, JOB, now=clock().timestamp())  # a purchase waiting, say
    await restarted.look()

    assert read.runs == ["09:01"]
    assert [(run.status, run.error) for run in job_runs(database)] == [
        ("cut_off", "the worker stopped before it finished"),
        ("ok", None),
    ]
    assert find_job(database, JOB).failure_streak == 0


async def test_a_run_cut_off_by_its_worker_stopping_runs_again_at_the_next_look(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    """A run cut off mid-way (a deploy, or Forget everything stopping the engine's loops) never
    finished, so its job is due again at once, not an every later (a week, for the skill
    review)."""
    reading = asyncio.Event()

    async def read_until_stopped(_: Using) -> Counts:
        reading.set()
        await asyncio.Event().wait()
        return {}

    stopping = Worker(
        database, Providers(), clock, kinds={JOB: JobKind(read_until_stopped, longest_run=LONGEST)}
    )
    look = asyncio.create_task(stopping.look())
    await reading.wait()
    look.cancel()
    await asyncio.wait((look,))
    read = Recording(clock)
    again = Worker(database, Providers(), clock, kinds={JOB: JobKind(read, longest_run=LONGEST)})
    clock.now = START + timedelta(minutes=1)
    await again.look()

    assert read.runs == ["09:01"]


async def test_a_job_whose_worker_crashed_waits_out_its_lease(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    claim_due_job(database, now=clock().timestamp(), leases={JOB: 15 * 60.0})  # then it crashed
    read = Recording(clock)
    restarted = Worker(
        database, Providers(), clock, kinds={JOB: JobKind(read, longest_run=LONGEST)}
    )
    for minutes in (0, 14, 15):
        clock.now = START + timedelta(minutes=minutes)
        await restarted.look()

    assert read.runs == ["09:15"]
    assert [(run.status, run.error) for run in job_runs(database)] == [
        ("cut_off", "the worker stopped before it finished"),
        ("ok", None),
    ]


async def test_a_run_whose_job_another_worker_took_is_stopped(
    database: sqlite3.Connection, clock: MovableClock, caplog: pytest.LogCaptureFixture
) -> None:
    """The worker's loop was blocked past the lease, and another worker took the job meanwhile:
    the first run is stopped at its next renewal, so the job (a checkout) never runs twice at
    once, and the job stays the new holder's."""
    reading, finished = asyncio.Event(), asyncio.Event()

    async def read_until_told(_: Using) -> Counts:
        reading.set()
        await finished.wait()
        return {"people": 1}

    first = Worker(
        database, Providers(), clock, kinds={JOB: JobKind(read_until_told, longest_run=LONGEST)}
    )
    look = asyncio.create_task(first.look())
    await reading.wait()
    with closing(connect()) as elsewhere:
        clock.now += timedelta(minutes=16)  # past the 15-minute lease, nothing renewed meanwhile
        taken = claim_due_job(elsewhere, now=clock().timestamp(), leases={JOB: 15 * 60.0})
    async with asyncio.timeout(HANG_GUARD):  # only reached if the first run goes on
        await look

    assert taken is not None
    assert not finished.is_set()
    assert [run.status for run in job_runs(database)] == ["cut_off", "running"]
    assert find_job(database, JOB).lease_until == taken.lease_until
    assert "run ended after another worker took the job" in caplog.text


async def test_a_run_that_ends_after_another_worker_took_its_job_records_nothing(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    """Its run's record and the job's lease are the new holder's: the late run neither marks
    the job ok nor lets go of the lease the other worker holds."""
    taken: list[Claim] = []

    async def read_past_the_lease(_: Using) -> Counts:
        with closing(connect()) as elsewhere:
            clock.now += timedelta(minutes=16)
            claim = claim_due_job(elsewhere, now=clock().timestamp(), leases={JOB: 15 * 60.0})
            taken.extend([claim] if claim else [])
        return {"people": 1}

    await Worker(
        database, Providers(), clock, kinds={JOB: JobKind(read_past_the_lease, longest_run=LONGEST)}
    ).look()

    assert [(run.status, run.summary) for run in job_runs(database)] == [
        ("cut_off", {}),
        ("running", {}),
    ]
    held = find_job(database, JOB)
    assert (held.lease_until, held.last_status) == (taken[0].lease_until, None)


async def test_a_run_going_on_past_the_longest_its_kind_may_take_is_cut_off_and_recorded(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    """A run that hangs never holds its job forever: past the longest a run of its kind may
    honestly take, it is stopped, recorded cut off, and the worker goes on to the next."""

    async def hang(_: Using) -> Counts:
        await asyncio.Event().wait()
        return {}

    worker = Worker(
        database, Providers(), clock, kinds={JOB: JobKind(hang, longest_run=timedelta(minutes=30))}
    )
    look = asyncio.create_task(worker.look())
    for minute in range(1, 31):
        await asyncio.sleep(0)
        clock.now = START + timedelta(minutes=minute)
    async with asyncio.timeout(HANG_GUARD):  # only reached if the run is never cut off
        await look

    assert [(run.status, run.error) for run in job_runs(database)] == [
        ("cut_off", "cut off after 30 minutes, the longest a run of it may take"),
    ]
    held = find_job(database, JOB)
    assert (held.lease_until, held.last_status, held.failure_streak) == (None, "cut_off", 1)


async def test_a_job_of_a_kind_this_release_doesnt_know_is_left_for_one_that_does(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    await Worker(database, Providers(), clock, kinds={}).look()  # a release rolled back to
    left = find_job(database, JOB)
    await Worker(
        database, Providers(), clock, kinds={JOB: JobKind(_nothing, longest_run=LONGEST)}
    ).look()

    assert (left.last_status, left.lease_until, left.failure_streak) == (None, None, 0)
    assert [run.status for run in job_runs(database)] == ["ok"]


async def test_the_worker_looks_again_every_few_seconds_for_a_job_set_due(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    ran: asyncio.Queue[datetime] = asyncio.Queue()

    async def read(_: Using) -> Counts:
        ran.put_nowait(clock.now)
        return {}

    worker = Worker(
        database, Providers(), clock, kinds={"rolodex.read": JobKind(read, longest_run=LONGEST)}
    )
    working = asyncio.create_task(worker.run())
    async with asyncio.timeout(HANG_GUARD):  # only reached if the worker stops looking
        first = await ran.get()
        set_due_now(database, "rolodex.read", now=clock().timestamp())  # a new connection
        clock.now += LOOK_EVERY
        second = await ran.get()
    working.cancel()
    await asyncio.wait((working,))

    assert (first, second) == (START, START + timedelta(seconds=5))


async def test_a_kind_with_a_job_for_each_thing_hands_each_run_its_job_and_runs_it_when_it_says(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    ran: list[tuple[str, str]] = []

    async def follow(using: Using, job_id: str) -> Counts:
        now = using.clock()
        ran.append((job_id, f"{now:%H:%M}"))
        run_at(database, job_id, RESTING if job_id.endswith("b") else now.timestamp() + 3600)
        return {}

    for thing in ("a", "b"):
        add_job(database, f"follow:{thing}", "follow", every_seconds=600, next_run_at=0)
    # Added again, a job there already is left as it is.
    add_job(database, "follow:a", "follow", every_seconds=600, next_run_at=RESTING)
    worker = Worker(
        database, Providers(), clock, kinds={"follow": RowJobKind(follow, longest_run=LONGEST)}
    )
    await worker.look()
    clock.now += timedelta(minutes=30)
    await worker.look()
    clock.now += timedelta(minutes=30)
    await worker.look()

    assert ran == [("follow:a", "09:00"), ("follow:b", "09:00"), ("follow:a", "10:00")]
    assert find_job(database, "follow:b").next_run_at == RESTING


async def test_a_look_that_finds_the_database_busy_tries_again_at_the_next_look(
    database: sqlite3.Connection, clock: MovableClock
) -> None:
    """A deploy on 2026-10-22 rolled back: the engine, just started, held the profile's database
    past the worker's wait, and the worker's first look crashed it three times running."""
    read = Recording(clock)
    worker = Worker(
        database, Providers(), clock, kinds={"rolodex.read": JobKind(read, longest_run=LONGEST)}
    )
    database.execute("PRAGMA busy_timeout=50")
    with closing(sqlite3.connect(paths.database(), isolation_level=None)) as engine:
        engine.execute("BEGIN IMMEDIATE")
        await worker.look()
        engine.execute("ROLLBACK")
    await worker.look()

    assert read.runs == ["09:00"]


async def test_a_job_claimed_just_as_forget_everything_starts_runs_once_it_has_finished(
    database: sqlite3.Connection, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worker found no Forget everything running, which then starts before its claim: the
    claim is let go, the job still due, and the next look once Forget everything has finished
    runs it, never reading what it forgot
    (docs/adr/2026-11-09-forget-everything-holds-new-work.md)."""
    ran_free: list[bool] = []

    async def read(_: Using) -> Counts:
        ran_free.append(forget_hold.free())
        return {}

    forgetting = ExitStack()
    claim = jobs.claim_due_job

    def claimed_as_forget_everything_starts(*args: Any, **kwargs: Any) -> Claim | None:
        monkeypatch.setattr(jobs, "claim_due_job", claim)  # the first claim only
        forgetting.enter_context(forget_hold.holding())
        return claim(*args, **kwargs)

    monkeypatch.setattr(jobs, "claim_due_job", claimed_as_forget_everything_starts)
    worker = Worker(database, Providers(), clock, kinds={JOB: JobKind(read, longest_run=LONGEST)})
    with forgetting:
        await worker.look()
        assert ran_free == []
    await worker.look()

    assert ran_free == [True]
    assert [(run.status, run.error) for run in job_runs(database)][:1] == [
        ("cut_off", "Forget everything began as it was claimed; the job runs once it has finished")
    ]
