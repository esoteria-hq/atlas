"""The wake step across restarts and reboots, and the mail it wakes: a sleep is kept once however
often Atlas starts again, a sleep while Atlas was stopped is found as it starts, a reboot is no
sleep, and every connected source is read on from its own cursor and told as read only once its
read acknowledged the wake."""

import sqlite3

from atlas.api import wake_catch_up
from atlas.api.wake_catch_up import WakeCatchUp
from atlas.integrations import graph_event_bindings as graph
from atlas.store import computer_sleeps, connections, source_positions, source_wakes
from atlas.store.computer_sleeps import Gauge
from atlas.store.db import connect

HOUR = 3600.0


def starting(database: sqlite3.Connection, reading: Gauge, now: float) -> WakeCatchUp:
    """An engine starting: its first pass."""
    step = WakeCatchUp(database, lambda _now: reading, rounds=False)
    step.tick(now)
    return step


def test_a_kept_sleep_is_never_kept_again_as_atlas_starts_again() -> None:
    database = connect()
    reading = Gauge(boot_at=0, asleep=0)
    step = WakeCatchUp(database, lambda _now: reading, rounds=False)
    step.tick(1000)
    reading = Gauge(boot_at=0, asleep=2 * HOUR)
    step.tick(1000 + 2 * HOUR)
    step.tick(1001 + 2 * HOUR)
    assert len(computer_sleeps.ids(database)) == 1

    starting(database, reading, 1002 + 2 * HOUR)
    starting(database, reading, 1003 + 2 * HOUR)

    assert len(computer_sleeps.ids(database)) == 1


def test_a_sleep_while_atlas_was_stopped_is_found_as_it_starts() -> None:
    database = connect()
    starting(database, Gauge(boot_at=0, asleep=10), 1000)

    starting(database, Gauge(boot_at=30, asleep=10 + 5 * HOUR), 1000 + 6 * HOUR)

    [sleep_id] = computer_sleeps.ids(database)
    found = computer_sleeps.catch_up(database, sleep_id)
    assert found is not None and found.noticed == "starting"
    assert found.slept_seconds == 5 * HOUR


def test_a_reboot_is_no_sleep() -> None:
    database = connect()
    starting(database, Gauge(boot_at=0, asleep=4 * HOUR), 1000)

    starting(database, Gauge(boot_at=9 * HOUR, asleep=5 * HOUR), 10 * HOUR)
    starting(database, Gauge(boot_at=9 * HOUR, asleep=5 * HOUR), 10 * HOUR + 1)

    assert computer_sleeps.ids(database) == []


def test_each_source_reads_on_from_its_cursor_and_counts_as_read_once_it_read() -> None:
    database = connect()
    outlook = connections.save_connection(
        database, provider="microsoft", address="maya@contoso.com", name="", scopes=(), now=1
    )
    callback = "https://atlas.example.com/events/graph/" + "c" * 32
    graph.save(
        "c" * 32, graph.Binding(outlook.id, "me/messages", "mail", "s" * 40, "sub", 3, callback, 0)
    )
    key = "graph:" + "c" * 32 + ":3"
    source_positions.save(
        database, outlook.id, key, None, "delta-7", 1, again_at=source_positions.UNTIL_WOKEN
    )
    asleep = [0.0]
    step = WakeCatchUp(database, lambda _now: Gauge(boot_at=0, asleep=asleep[0]), rounds=False)
    step.tick(1000)

    asleep[0] = HOUR
    step.tick(1000 + HOUR)

    [sleep_id] = computer_sleeps.ids(database)
    assert source_wakes.due(database, outlook.id, key)
    position = source_positions.find(database, outlook.id, key)
    assert position is not None and position.cursor == "delta-7"
    assert position.next_at <= 1000 + HOUR, "read on at once, from the cursor it kept"
    reading = computer_sleeps.catch_up(database, sleep_id)
    assert reading is not None and [each.state for each in reading.sources] == ["reading"]
    assert reading.pending

    generation = source_wakes.read(database, outlook.id, key)
    source_positions.save(database, outlook.id, key, None, "delta-8", 1001 + HOUR, again_at=0)
    source_wakes.finish(database, outlook.id, key, generation, 1001 + HOUR)
    more = computer_sleeps.catch_up(database, sleep_id)
    assert more is not None and [each.state for each in more.sources] == ["reading"], (
        "a page read with more to come is still reading"
    )

    source_positions.save(
        database, outlook.id, key, "m", None, 1002 + HOUR, again_at=source_positions.UNTIL_WOKEN
    )

    read = computer_sleeps.catch_up(database, sleep_id)
    assert read is not None and [each.state for each in read.sources] == ["read"]
    assert not read.pending


def test_the_kernel_counts_no_sleep_while_awake() -> None:
    first = wake_catch_up.kernel_gauge(1000)
    second = wake_catch_up.kernel_gauge(1001)

    assert first is not None and second is not None
    assert second.asleep - first.asleep < wake_catch_up.LEAST_SLEEP
    assert abs(second.boot_at - first.boot_at) < 5
