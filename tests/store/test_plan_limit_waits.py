"""A task whose run met the user's own Claude or ChatGPT plan at its usage limit waits for the
plan to reset (`plan-limit`): tried again at the reset the plan named, a minute past it at most so
the work it held back doesn't all start in one second; when the plan named none, a minute and
doubling to ten, as work waits out a busy model; and never paused, a week's limit included,
since the limit passes by itself."""

import sqlite3
from collections.abc import Callable
from contextlib import closing

from atlas.harness.events import MessageComplete
from atlas.harness.task_endings import yielded
from atlas.store import task_progress, tasks
from atlas.store.db import connect
from tests.store.test_notifications import card_work

OWNER = "runner"
WEEK = 7 * 86_400.0


def _met(
    database: sqlite3.Connection,
    task: tasks.Task,
    *,
    now: float,
    resets_at: float | None,
    jitter: Callable[[], float] = lambda: 1.0,
) -> bool:
    """The running task met the plan's limit at `now`: True when it waits for the reset, left as
    a run that yields for it leaves it."""
    waits = task_progress.wait_for_plan(database, task, now=now, resets_at=resets_at, jitter=jitter)
    if waits:
        yielded(database, task, MessageComplete("yielded", "", retry_after=now), None, now=now)
    return waits


def _ready_by(database: sqlite3.Connection, task: tasks.Task, now: float) -> bool:
    task_progress.wake(database, now=now)
    found = tasks.find(database, task.id)
    assert found is not None
    return found.status == "ready"


def _claimed(database: sqlite3.Connection, task: tasks.Task, now: float) -> tasks.Task:
    claimed = tasks.claim(database, task.id, OWNER, now=now)
    assert claimed is not None
    return claimed


def test_work_waits_for_the_reset_the_plan_named_and_a_minute_past_it_at_most() -> None:
    with closing(connect()) as database:
        latest, earliest = card_work(database), card_work(database)

        assert _met(database, latest, now=1, resets_at=3_600, jitter=lambda: 1.0)
        assert _met(database, earliest, now=1, resets_at=3_600, jitter=lambda: 0.0)

        found = tasks.find(database, latest.id)
        assert found is not None and (found.status, found.wait_reason) == ("waiting", "plan-limit")
        assert not _ready_by(database, earliest, 3_599)
        assert _ready_by(database, earliest, 3_600)
        assert not _ready_by(database, latest, 3_659)
        assert _ready_by(database, latest, 3_660)


def test_work_whose_plan_named_no_reset_waits_a_minute_then_longer_up_to_ten() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        now = 1.0
        # 1, 2, 4 and 8 minutes, then 10 each time.
        for tries in range(6):
            assert _met(database, task, now=now, resets_at=None)
            assert _ready_by(database, task, now + 599) == (tries < 4)
            now += 600
            assert _ready_by(database, task, now)
            task = _claimed(database, task, now)


def test_a_reset_the_plan_named_in_the_past_is_tried_again_a_minute_later() -> None:
    with closing(connect()) as database:
        task = card_work(database)

        assert _met(database, task, now=1, resets_at=-100)

        assert not _ready_by(database, task, 60)
        assert _ready_by(database, task, 61)


def test_a_weeks_limit_is_waited_out_and_never_pauses_the_work() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        assert _met(database, task, now=1, resets_at=WEEK)
        assert _ready_by(database, task, WEEK + 60)
        task = _claimed(database, task, WEEK + 60)

        # Still at a limit a week on (the next window's): it waits again, never paused as stuck.
        assert _met(database, task, now=WEEK + 61, resets_at=WEEK + 3_600)
        found = tasks.find(database, task.id)
        assert found is not None and (found.status, found.wait_reason) == ("waiting", "plan-limit")


def test_a_plan_that_works_again_starts_the_wait_over() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        for _ in range(3):
            assert _met(database, task, now=1, resets_at=None)
            assert _ready_by(database, task, 1_000)
            task = _claimed(database, task, 1_000)
        task_progress.reset_retry(database, task.id)

        assert _met(database, task, now=1_000, resets_at=None)

        assert not _ready_by(database, task, 1_059)
        assert _ready_by(database, task, 1_060)
