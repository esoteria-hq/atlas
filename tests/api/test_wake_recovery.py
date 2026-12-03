"""A wake remains retryable until its receipt and all reader notifications are durable."""

import sqlite3

import pytest

from atlas.api import wake_catch_up
from atlas.api.wake_catch_up import WakeCatchUp
from atlas.integrations import graph_event_bindings as graph
from atlas.store import computer_sleeps, connections, source_wakes, trail_sleeps
from atlas.store.computer_sleeps import Gauge
from atlas.store.db import connect


@pytest.mark.parametrize("restart", [False, True])
def test_a_failed_wake_rolls_back_readers_then_retries_on_the_next_pass(restart: bool) -> None:
    db = connect()
    account = connections.save_connection(
        db, provider="microsoft", address="user@example.com", name="", scopes=(), now=1
    )
    route = "b" * 32
    graph.save(
        route,
        graph.Binding(
            account.id,
            "me/messages",
            "mail",
            "s" * 40,
            "sub",
            1,
            "https://atlas.example.com/events/graph/" + route,
            0,
        ),
    )
    reading = Gauge(0, 0)
    step = WakeCatchUp(db, lambda _: reading, rounds=False)
    step.tick(1000)
    reading = Gauge(0, 300)
    if restart:
        step = WakeCatchUp(db, lambda _: reading, rounds=False)
    db.execute(
        "CREATE TEMP TRIGGER fail_one_wake BEFORE INSERT ON computer_sleeps "
        "BEGIN SELECT RAISE(ABORT, 'fixture write failure'); END"
    )
    with pytest.raises(sqlite3.IntegrityError, match="fixture write failure"):
        step.tick(1300)
    assert source_wakes.read(db, account.id, "graph:" + route + ":1") == 0
    db.execute("DROP TRIGGER fail_one_wake")
    step.tick(1301)
    step.tick(1302)
    assert len(computer_sleeps.ids(db)) == 1
    assert source_wakes.read(db, account.id, "graph:" + route + ":1") == 1


def test_two_clock_reads_a_microsecond_apart_do_not_rewrite_the_gauge() -> None:
    db = connect()
    reading = Gauge(0, 100.000002)
    step = WakeCatchUp(db, lambda _: reading, rounds=False)
    step.tick(2000)
    writes = db.total_changes
    reading = Gauge(0, 100.000001)
    step.tick(2001)
    assert db.total_changes == writes


def test_mac_compares_the_two_raw_clocks_and_keeps_a_brief_sleep(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(wake_catch_up.sys, "platform", "darwin")
    monkeypatch.setattr(wake_catch_up.time, "CLOCK_MONOTONIC_RAW", 800, raising=False)
    monkeypatch.setattr(wake_catch_up.time, "CLOCK_UPTIME_RAW", 801, raising=False)
    clocks = {800: 100.0, 801: 95.0}
    monkeypatch.setattr(wake_catch_up.time, "clock_gettime", clocks.__getitem__)
    db = connect()
    step = WakeCatchUp(db, rounds=False)
    step.tick(1000)
    clocks[800] += 15
    step.tick(1015)
    [receipt] = computer_sleeps.catch_ups(db)
    assert receipt.slept_seconds == 15
    assert trail_sleeps.duration(receipt.slept_seconds) == "under a minute"
