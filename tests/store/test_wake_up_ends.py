"""Every row of the Wake-up inbox ends visibly
(.scratch/one-inbox/issues/03-every-row-ends-visibly.md): how each reason Atlas woke ended, read
from the row and the work it started, for the endings no
model's turn decides: still new, waiting with why, held behind another run on its thread, working,
dropped with why and failed. The endings a run's turn decides (asleep, and done: did it, asked,
told, nothing) are proved through the whole engine in `tests/api/test_proactive_cases_ends.py`."""

from contextlib import closing

from atlas.store import observations, tasks, wake_up_ends
from atlas.store.db import connect
from tests.store.test_thread_runs import AT, NOW, running, wake_up


def a_change(version: str) -> observations.Observation:
    return observations.Observation(
        "mail.changed", "acme-mail", version, version, NOW, {"message": {"thread_id": version}}
    )


def kept(change: observations.Observation) -> str:
    with closing(connect()) as database:
        return observations.receive(database, change, NOW).id


def end_of(receipt: str) -> wake_up_ends.End:
    with closing(connect()) as database:
        return wake_up_ends.of(database, [receipt], now=NOW)[receipt]


def receipt_of(task: tasks.Task) -> str:
    with closing(connect()) as database:
        [(receipt,)] = database.execute(
            "SELECT id FROM proactive_observations WHERE task_id=?", (task.id,)
        ).fetchall()
    return str(receipt)


def test_a_change_not_yet_looked_into_is_still_new() -> None:
    assert end_of(kept(a_change("m1"))).ending == "new"


def test_a_change_waiting_says_why_and_since_when() -> None:
    change = a_change("m1")
    receipt = kept(change)
    with closing(connect()) as database:
        observations.waiting(database, change, why="the task queue is full", now=NOW + 5)

    end = end_of(receipt)
    assert (end.ending, end.why, end.since) == ("waiting", "the task queue is full", NOW + 5)


def test_a_change_dropped_before_any_work_says_why() -> None:
    change = a_change("m1")
    receipt = kept(change)
    with closing(connect()) as database:
        observations.cancel(database, change, why="the connection's permissions changed")

    end = end_of(receipt)
    assert (end.ending, end.why) == ("dropped", "the connection's permissions changed")


def test_a_wake_up_behind_another_at_work_on_its_thread_is_held_and_names_it() -> None:
    first = wake_up("thread-1", "m1")
    second = wake_up("thread-1", "m2")
    running(first)

    held = end_of(receipt_of(second))
    assert (held.ending, held.task_id) == ("held", second.id)
    assert first.id in held.why
    assert end_of(receipt_of(first)).ending == "working"


def test_a_wake_up_queued_with_nothing_ahead_of_it_is_working() -> None:
    queued = end_of(receipt_of(wake_up("thread-1", "m1")))
    assert (queued.ending, queued.why) == ("working", "queued for its run")


def test_a_wake_up_fenced_before_it_ran_is_dropped_with_why() -> None:
    work = wake_up("thread-1", "m1")
    with closing(connect()) as database:
        tasks.fence(database, work.id, why="a newer version of the item is its own work", now=NOW)

    end = end_of(receipt_of(work))
    assert (end.ending, end.why) == ("dropped", "a newer version of the item is its own work")


def test_a_wake_up_whose_work_failed_says_what_failed() -> None:
    work = wake_up("thread-1", "m1")
    with closing(connect()) as database:
        tasks.fail(database, work.id, "Atlas ran into a problem starting it.", now=AT.timestamp())

    end = end_of(receipt_of(work))
    assert (end.ending, end.why) == ("failed", "Atlas ran into a problem starting it.")


def test_a_wake_up_waiting_on_the_users_yes_is_done_having_asked() -> None:
    work = wake_up("thread-1", "m1")
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='approval' WHERE id=?", (work.id,)
        )
        database.commit()

    end = end_of(receipt_of(work))
    assert (end.ending, end.how) == ("done", "asked")
