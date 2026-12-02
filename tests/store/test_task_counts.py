"""Admitting a run, spawning a Subagent and recovery's hold count running and ready work by an
index, never by loading every task the profile ever ran."""

import sqlite3
from contextlib import closing

from atlas.store import task_counts, tasks
from atlas.store.db import connect
from tests.store.test_notifications import card_work


def _set(database: sqlite3.Connection, task: tasks.Task, status: str, lease: float = 0) -> None:
    database.execute("UPDATE tasks SET status=?,lease_until=? WHERE id=?", (status, lease, task.id))


def _child(database: sqlite3.Connection, parent: tasks.Task) -> tasks.Task:
    child = card_work(database, card=False)
    database.execute("UPDATE tasks SET parent_id=? WHERE id=?", (parent.id, child.id))
    return child


def test_running_counts_only_work_whose_lease_still_holds() -> None:
    with closing(connect()) as database:
        held, lapsed, other = (card_work(database) for _ in range(3))
        _set(database, held, "running", lease=100)
        _set(database, lapsed, "running", lease=10)
        _set(database, other, "ready")

        assert task_counts.running(database, now=50) == 1
        assert task_counts.running(database, now=50, excluding=held.id) == 0
        assert task_counts.ready(database) == 1


def test_running_subagents_leave_out_top_level_work() -> None:
    with closing(connect()) as database:
        parent = card_work(database)
        child = _child(database, parent)
        _set(database, parent, "running", lease=100)
        _set(database, child, "running", lease=100)

        assert task_counts.running(database, now=50) == 2
        assert task_counts.running(database, now=50, subagents=True) == 1


def test_counting_never_scans_the_tasks_table() -> None:
    with closing(connect()) as database:
        sent: list[str] = []
        database.set_trace_callback(sent.append)
        task_counts.running(database, now=50, excluding="x")
        task_counts.running(database, now=50, subagents=True)
        task_counts.ready(database)
        database.set_trace_callback(None)
        plans = [
            " | ".join(str(row[-1]) for row in database.execute("EXPLAIN QUERY PLAN " + query))
            for query in sent
            if query.lstrip().upper().startswith("SELECT")
        ]

    assert len(plans) == 3
    for plan in plans:
        assert "SCAN tasks" not in plan, plan
