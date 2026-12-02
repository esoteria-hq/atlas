"""A task's model call tried again while its API is busy or failing: each wait about 5 s and
doubling, jittered so many tasks don't come back at once, never shorter than the API asked, all
within the retry budget from the first failure. After it, a chat, whose user is waiting, pauses as
stuck; Atlas's own work waits the outage out, a minute and doubling to ten, and pauses only a day
after its first failure (live 2026-11-07: eleven cards stayed paused after DeepSeek came back)."""

import sqlite3
from collections.abc import Callable
from contextlib import closing

from atlas import paths
from atlas.harness.events import MessageComplete
from atlas.harness.task_endings import yielded
from atlas.store import task_progress, tasks
from atlas.store.db import connect
from tests.store.test_notifications import card_work

OWNER = "runner"


def _budget(seconds: float, attempts: int = 10) -> None:
    paths.config_file().write_text(
        f"execution:\n  model_retry_seconds: {seconds}\n  model_api_attempts: {attempts}\n"
    )


def _fails(
    database: sqlite3.Connection,
    task: tasks.Task,
    *,
    now: float,
    asked: float | None = None,
    jitter: Callable[[], float] = lambda: 1.0,
) -> bool:
    """The running task's model call failed at `now`: True when it is set to try again later, the
    task left waiting as a run that yields for it leaves it."""
    deferred = task_progress.defer(database, task, now=now, asked=asked, jitter=jitter)
    if deferred:
        yielded(database, task, MessageComplete("yielded", "", retry_after=now), None, now=now)
    return deferred


def _ready_by(database: sqlite3.Connection, task: tasks.Task, now: float) -> bool:
    task_progress.wake(database, now=now)
    found = tasks.find(database, task.id)
    assert found is not None
    return found.status == "ready"


def _claimed(database: sqlite3.Connection, task: tasks.Task, now: float) -> tasks.Task:
    claimed = tasks.claim(database, task.id, OWNER, now=now)
    assert claimed is not None
    return claimed


def test_the_first_wait_is_five_seconds_at_most_and_half_that_at_least() -> None:
    _budget(300)
    with closing(connect()) as database:
        longest, shortest = card_work(database), card_work(database)

        assert _fails(database, longest, now=1, jitter=lambda: 1.0)
        assert _fails(database, shortest, now=1, jitter=lambda: 0.0)

        assert not _ready_by(database, shortest, 3.4)
        assert _ready_by(database, shortest, 3.5)
        assert not _ready_by(database, longest, 5.9)
        assert _ready_by(database, longest, 6)


def test_a_wait_the_api_asked_for_is_kept_and_never_shortened_by_the_jitter() -> None:
    _budget(300)
    with closing(connect()) as database:
        task = card_work(database)

        assert _fails(database, task, now=1, asked=30, jitter=lambda: 0.0)

        assert not _ready_by(database, task, 30.9)
        assert _ready_by(database, task, 31)


def test_the_jitter_lengthens_an_asked_wait_by_a_tenth_at_most() -> None:
    _budget(300)
    with closing(connect()) as database:
        task = card_work(database)

        assert _fails(database, task, now=1, asked=30, jitter=lambda: 1.0)

        assert not _ready_by(database, task, 33.9)
        assert _ready_by(database, task, 34)


def test_an_api_asking_for_longer_than_the_budget_pauses_a_chat_at_once() -> None:
    _budget(60)
    with closing(connect()) as database:
        task = card_work(database, card=False)

        assert not _fails(database, task, now=1, asked=120)

        found = tasks.find(database, task.id)
        assert found is not None and found.wait_reason == "provider-exhausted"


def test_a_chat_pauses_once_the_next_try_would_fall_past_the_budget() -> None:
    _budget(20)
    with closing(connect()) as database:
        task = card_work(database, card=False)

        # Waits of 5 and 10 s fit in 20 s from the first failure; the third, of 20 s, doesn't.
        assert _fails(database, task, now=1)
        assert _ready_by(database, task, 6)
        task = _claimed(database, task, 6)
        assert _fails(database, task, now=6)
        assert _ready_by(database, task, 16)
        task = _claimed(database, task, 16)

        assert not _fails(database, task, now=16)
        found = tasks.find(database, task.id)
        assert found is not None and found.wait_reason == "provider-exhausted"


def test_a_successful_call_starts_the_budget_again() -> None:
    _budget(20)
    with closing(connect()) as database:
        task = card_work(database)
        assert _fails(database, task, now=1)
        assert _ready_by(database, task, 6)
        task = _claimed(database, task, 6)
        task_progress.reset_retry(database, task.id)

        # Long after the first failure, a new one starts its own budget with the first wait.
        assert _fails(database, task, now=50)
        assert _ready_by(database, task, 55)


def test_atlas_own_work_past_the_budget_waits_the_outage_out_a_minute_then_longer() -> None:
    _budget(20, attempts=2)
    with closing(connect()) as database:
        task = card_work(database)
        assert _fails(database, task, now=1)
        assert _ready_by(database, task, 6)
        task = _claimed(database, task, 6)

        # Its fast tries are used up: it waits a minute, not on the user.
        assert _fails(database, task, now=6)
        found = tasks.find(database, task.id)
        assert found is not None and found.wait_reason == "provider"
        assert not _ready_by(database, task, 65.9)
        assert _ready_by(database, task, 66)
        task = _claimed(database, task, 66)
        assert _fails(database, task, now=66)
        assert not _ready_by(database, task, 185.9)
        assert _ready_by(database, task, 186)


def test_atlas_own_work_waits_ten_minutes_at_most_between_tries() -> None:
    _budget(20, attempts=1)
    with closing(connect()) as database:
        task = card_work(database)
        now = 1.0
        # 1, 2, 4 and 8 minutes, then 10 each time.
        for tries in range(8):
            assert _fails(database, task, now=now)
            assert _ready_by(database, task, now + 599) == (tries < 4)
            now += 600
            assert _ready_by(database, task, now)
            task = _claimed(database, task, now)


def test_atlas_own_work_still_failing_a_day_after_its_first_failure_pauses() -> None:
    _budget(20, attempts=1)
    with closing(connect()) as database:
        task = card_work(database)
        assert _fails(database, task, now=1)
        assert _ready_by(database, task, 86_400)
        task = _claimed(database, task, 86_400)

        assert not _fails(database, task, now=86_401)
        found = tasks.find(database, task.id)
        assert found is not None and found.wait_reason == "provider-exhausted"
