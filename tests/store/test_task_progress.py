"""A task's model call tried again while its API is busy or failing: waits of about 5 s doubling,
jittered, never shorter than the API asked."""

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

        assert _fails(database, task, now=50)
        assert _ready_by(database, task, 55)


def test_atlas_own_work_past_the_budget_waits_the_outage_out_a_minute_then_longer() -> None:
    _budget(20, attempts=2)
    with closing(connect()) as database:
        task = card_work(database)
        assert _fails(database, task, now=1)
        assert _ready_by(database, task, 6)
        task = _claimed(database, task, 6)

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
        now = 1.0
        while now < 86_401:
            assert _fails(database, task, now=now)
            now += task_progress.OUTAGE_MOST_WAIT_SECONDS
            assert _ready_by(database, task, now)
            task = _claimed(database, task, now)

        assert not _fails(database, task, now=now)
        found = tasks.find(database, task.id)
        assert found is not None and found.wait_reason == "provider-exhausted"


def test_long_sleep_between_retries_does_not_burn_the_outage_budget() -> None:
    _budget(300, attempts=4)
    with closing(connect()) as database:
        task = card_work(database)
        assert _fails(database, task, now=1.0)
        after_sleep = 1.0 + 34 * 3600.0
        assert _ready_by(database, task, after_sleep)
        task = _claimed(database, task, after_sleep)

        assert _fails(database, task, now=after_sleep + 2.0)
        found = tasks.find(database, task.id)
        assert found is not None
        assert (found.status, found.wait_reason) == ("waiting", "provider")


def test_a_comeback_in_a_chat_waits_out_an_outage_instead_of_pausing_like_a_waiting_user() -> None:
    _budget(20, attempts=1)
    with closing(connect()) as database:
        task = card_work(database, card=False)
        database.execute(
            "UPDATE messages SET display_metadata=? WHERE id=?",
            ('{"from_atlas":true,"hidden":true}', task.message_id),
        )
        database.commit()

        assert _fails(database, task, now=1.0)
        found = tasks.find(database, task.id)
        assert found is not None
        assert (found.status, found.wait_reason) == ("waiting", "provider")


def test_defer_schedules_a_retry_when_the_lease_expired_during_sleep() -> None:
    _budget(300)
    with closing(connect()) as database:
        task = card_work(database)
        after_sleep = task.lease_until + 600

        assert _fails(database, task, now=after_sleep)
        found = tasks.find(database, task.id)
        assert found is not None
        assert (found.status, found.wait_reason) == ("waiting", "provider")
        assert task_progress.retrying(database, task.id)


def test_defer_refuses_once_another_execution_claims_an_expired_task() -> None:
    _budget(300)
    with closing(connect()) as database:
        task = card_work(database)
        after_sleep = task.lease_until + 600
        claimed = tasks.claim(database, task.id, "other-runner", now=after_sleep)
        assert claimed is not None and claimed.epoch > task.epoch

        assert not task_progress.defer(database, task, now=after_sleep)
        assert not task_progress.retrying(database, task.id)


def test_wait_for_plan_holds_when_the_lease_expired_during_sleep() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        after_sleep = task.lease_until + 600

        assert task_progress.wait_for_plan(
            database, task, now=after_sleep, resets_at=after_sleep + 300, jitter=lambda: 0.0
        )
        found = tasks.find(database, task.id)
        assert found is not None and found.wait_reason == "plan-limit"
        assert task_progress.retrying(database, task.id)
