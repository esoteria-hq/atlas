"""Receipts that cannot run yet leave the recovery window instead of hiding newer receipts."""

import sqlite3

from atlas.store import linear_events


def receive(database: sqlite3.Connection, count: int, routine: str, at: float) -> list[str]:
    for number in range(count):
        linear_events.receive(
            database, "a" * 32, "linear-one", routine, 1, routine + str(number),
            routine + str(number), "{}", at + number,
        )  # fmt: skip
    return [
        row[0]
        for row in database.execute(
            "SELECT id FROM linear_event_receipts WHERE routine_id=? ORDER BY received_at",
            (routine,),
        )
    ]


def test_paused_ambient_receipts_do_not_hide_a_routine_receipt(
    database: sqlite3.Connection,
) -> None:
    receive(database, 25, "", 0)
    receive(database, 1, "routine-one", 100)
    assert [row[3] for row in linear_events.pending(database, 200, ambient=False)] == [
        "routine-one"
    ]
    assert len(linear_events.pending(database, 200)) == 20


def test_a_deferred_receipt_backs_off_within_a_bound(database: sqlite3.Connection) -> None:
    waiting = receive(database, 20, "", 0)
    newer = receive(database, 1, "routine-one", 1000)
    for receipt in waiting:
        linear_events.defer(database, receipt, 1000)
    assert [row[0] for row in linear_events.pending(database, 1001)] == newer
    assert [row[0] for row in linear_events.pending(database, 1000 + 120)] == waiting
    fresh = receive(database, 1, "fresh", 5000)
    linear_events.defer(database, fresh[0], 5001)
    retry = "SELECT retry_at FROM linear_event_receipts WHERE id=?"
    assert database.execute(retry, (fresh[0],)).fetchone()[0] == 5002
    assert database.execute(retry, (waiting[0],)).fetchone()[0] == 1120


def test_a_receipt_left_waiting_is_due_once_the_engine_starts(
    database: sqlite3.Connection,
) -> None:
    failed, deferred = receive(database, 2, "routine-one", 0)
    linear_events.problem(database, failed, "Linear was down.", 10)
    linear_events.defer(database, deferred, 10)
    assert linear_events.pending(database, 11) == []

    linear_events.due_on_start(database, 11)

    assert [row[0] for row in linear_events.pending(database, 11)] == [failed, deferred]
