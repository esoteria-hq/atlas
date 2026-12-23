"""A Wake-up's stage before its work is one declared column, kept in step with the five columns
the release before reads it from."""

import sqlite3
from contextlib import closing

from atlas.store import observations
from atlas.store.db import connect
from tests.store.work_origins import woken

NOW = 1_000_000.0

_AS_THE_RELEASE_BEFORE_READS = (
    "SELECT CASE WHEN admitted=1 AND task_id IS NULL AND closed_reason IS NOT NULL "
    "THEN 'cancelled' WHEN admitted=1 THEN 'admitted' WHEN held_owners IS NOT NULL THEN 'held' "
    "WHEN waiting_reason IS NOT NULL THEN 'waiting' ELSE 'pending' END "
    "FROM proactive_observations WHERE id=?"
)


def _change(resource: str = "message-1") -> observations.Observation:
    return observations.Observation("mail.changed", "acme", resource, "v1", NOW, {})


def _in_step(database: sqlite3.Connection, receipt: str) -> str | None:
    stage = observations.stage(database, receipt)
    assert database.execute(_AS_THE_RELEASE_BEFORE_READS, (receipt,)).fetchone()[0] == stage
    return stage


def test_a_wake_up_goes_from_kept_to_waiting_to_its_work() -> None:
    with closing(connect()) as database:
        change = _change()
        receipt = observations.receive(database, change, NOW).id
        assert _in_step(database, receipt) == "pending"
        observations.waiting(database, change, why="the task queue is full", now=NOW)
        assert _in_step(database, receipt) == "waiting"
        task = woken(database)
        assert observations.admit(database, receipt, task.id)
        assert _in_step(database, receipt) == "admitted"
        again = observations.receive(database, change, NOW + 1)
        assert again.admitted and again.task_id == task.id


def test_a_change_held_for_a_paused_routine_stays_held_while_it_says_why() -> None:
    with closing(connect()) as database:
        change = _change()
        receipt = observations.receive(database, change, NOW).id
        observations.hold(database, receipt, [("routine-1", 3)])
        observations.waiting(database, change, why="the routine watching it is paused", now=NOW)
        assert _in_step(database, receipt) == "held"
        observations.waiting_on(database, ["acme"], why="the app is switched off", now=NOW)
        assert _in_step(database, receipt) == "held"
        observations.cancel(database, change, why="the routine watching it was deleted")
        assert _in_step(database, receipt) == "cancelled"


def test_every_unadmitted_change_of_an_account_waits_for_its_reason() -> None:
    with closing(connect()) as database:
        first, second = _change("message-1"), _change("message-2")
        kept = [observations.receive(database, each, NOW).id for each in (first, second)]
        observations.waiting_on(
            database, ["acme"], why="the connection needs reconnecting", now=NOW
        )
        assert [_in_step(database, receipt) for receipt in kept] == ["waiting", "waiting"]


def test_a_change_waiting_until_later_is_left_alone_until_then_or_until_it_waits_for_more() -> None:
    with closing(connect()) as database:
        change = _change()
        receipt = observations.receive(database, change, NOW).id

        def looked_at(now: float) -> bool:
            return observations.pending(database, ["acme"], now=now) == [change]

        observations.waiting(database, change, why="unread", now=NOW, until=NOW + 60)
        assert (looked_at(NOW + 59), looked_at(NOW + 60)) == (False, True)
        observations.waiting(database, change, why="unread", now=NOW + 60, until=NOW + 120)
        assert (looked_at(NOW + 119), looked_at(NOW + 120)) == (False, True)
        assert observations.waiting_since(database, receipt, "unread") == NOW

        observations.waiting_on(database, ["acme"], why="signed out", now=NOW + 70)
        assert looked_at(NOW + 70)
        assert observations.waiting_since(database, receipt, "unread") is None


def test_a_cancel_never_reaches_a_wake_up_that_started() -> None:
    with closing(connect()) as database:
        change = _change()
        receipt = observations.receive(database, change, NOW).id
        task = woken(database)
        observations.admit(database, receipt, task.id)
        observations.cancel(database, change, why="Atlas's own send")
        assert _in_step(database, receipt) == "admitted"
        kept = observations.kept(database, item="message-1")
        assert [(each.task_id, each.closed_reason) for each in kept] == [(task.id, None)]


def test_a_cancelled_change_keeps_its_first_reason() -> None:
    with closing(connect()) as database:
        change = _change()
        receipt = observations.receive(database, change, NOW).id
        observations.cancel(database, change, why="Atlas's own send")
        observations.cancel(database, change, why="the promise is no longer current")
        assert _in_step(database, receipt) == "cancelled"
        assert [each.closed_reason for each in observations.kept(database, item="message-1")] == [
            "Atlas's own send"
        ]


def test_the_release_befores_writes_keep_the_stage_in_step() -> None:
    with closing(connect()) as database:
        receipt = observations.receive(database, _change(), NOW).id
        database.execute(
            "UPDATE proactive_observations SET waiting_reason='the Mac is offline',"
            "waiting_since=? WHERE id=?",
            (NOW, receipt),
        )
        assert _in_step(database, receipt) == "waiting"
        database.execute(
            "UPDATE proactive_observations SET task_id=?,admitted=1,waiting_reason=NULL,"
            "waiting_since=NULL WHERE id=?",
            (woken(database).id, receipt),
        )
        assert _in_step(database, receipt) == "admitted"
        assert observations.pending(database, ["acme"], now=NOW) == []
        database.execute(
            "INSERT INTO proactive_observations(id,source,connection_id,resource,version,"
            "occurred_at,received_at,context_json,origin_kind,admitted) "
            "VALUES('older','mail.changed','acme','message-2','v1',?,?,'{}','event',0)",
            (NOW, NOW),
        )
        assert _in_step(database, "older") == "pending"
