"""What Atlas did tells each sleep's catch-up truly, read from the work: a reader unbound since
ends instead of reading forever, a deleted run is deleted and not done, only slots the computer
slept through count as Rounds missed asleep, a failed or unfinished read is never told as read,
the sleep's own times are given as about right, and every sleep is read in a few queries."""

import sqlite3
import sys
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from atlas.store import (
    computer_sleeps,
    connections,
    rounds,
    routines,
    source_positions,
    source_wakes,
    tasks,
    trail_sleeps,
)
from atlas.store.computer_sleeps import Gauge
from atlas.store.sessions import Message, add_message, create_session

COMPUTER = "Mac" if sys.platform == "darwin" else "computer"

HOUR = 3600.0
WOKE = datetime(2026, 10, 9, 11, 15, tzinfo=UTC).timestamp()
BERLIN = ZoneInfo("Europe/Berlin")


def sleep(
    database: sqlite3.Connection,
    woke_at: float = WOKE,
    *,
    slept: float = 2 * HOUR + 45 * 60,
    noticed: computer_sleeps.Noticed = "running",
    routines_due: list[tuple[str, float, int]] | None = None,
    readers: list[tuple[str, str]] | None = None,
) -> str:
    for connection_id, key in readers or []:
        source_wakes.wake(database, connection_id, key, woke_at)
    return computer_sleeps.record(
        database,
        slept_seconds=slept,
        woke_at=woke_at,
        noticed=noticed,
        round_slot_at=None,
        routines=routines_due or [],
        sources=[
            (connection_id, key, source_wakes.read(database, connection_id, key))
            for connection_id, key in readers or []
        ],
        reading=Gauge(0, slept),
    )


def read_through(database: sqlite3.Connection, connection_id: str, key: str, at: float) -> None:
    """A read that finished its pages, as each source's reader keeps it."""
    source_positions.save(
        database, connection_id, key, "m", None, at, again_at=source_positions.UNTIL_WOKEN
    )
    generation = source_wakes.read(database, connection_id, key)
    source_wakes.finish(database, connection_id, key, generation, at)


def slack(database: sqlite3.Connection) -> connections.Connection:
    return connections.save_connection(
        database, provider="slack", address="northwind", name="", scopes=(), now=1
    )


def catching(database: sqlite3.Connection, sleep_id: str) -> computer_sleeps.CatchUp:
    found = computer_sleeps.catch_up(database, sleep_id)
    assert found is not None
    return found


def record(database: sqlite3.Connection, sleep_id: str) -> str:
    [entry] = [
        each for each in trail_sleeps.records(database, UTC) if each.id == f"sleep:{sleep_id}"
    ]
    return f"{entry.text} | {entry.detail}"


def test_a_reader_unbound_since_ends_its_catch_up_instead_of_reading_forever(
    database: sqlite3.Connection,
) -> None:
    workspace = slack(database)
    first = sleep(
        database,
        WOKE - 24 * HOUR,
        readers=[(workspace.id, "slack:sales"), (workspace.id, "slack:deals")],
    )
    assert catching(database, first).pending

    # The user unselected #deals; the next sleep woke only #sales, which then read on.
    second = sleep(database, readers=[(workspace.id, "slack:sales")])
    read_through(database, workspace.id, "slack:sales", WOKE + 60)

    before = catching(database, first)
    assert [each.state for each in before.sources] == ["removed", "read"]
    assert not before.pending
    assert "Connections read 1 of 1" in record(database, first)
    assert record(database, second).startswith("Caught up after")


def test_a_reader_whose_connection_was_removed_says_so(database: sqlite3.Connection) -> None:
    workspace = slack(database)
    sleep_id = sleep(database, readers=[(workspace.id, "slack:sales")])

    connections.delete_connection(database, workspace.id)

    told = record(database, sleep_id)
    assert told.startswith("Caught up after"), told
    assert "No connection still to read, 1 disconnected since" in told


def test_connections_are_counted_once_however_many_channels_they_read(
    database: sqlite3.Connection,
) -> None:
    workspace = slack(database)
    channels = [(workspace.id, f"slack:channel-{each}") for each in range(12)]
    sleep_id = sleep(database, readers=channels)
    for connection_id, key in channels[:11]:
        read_through(database, connection_id, key, WOKE + 60)

    assert "Connections read 0 of 1" in record(database, sleep_id)
    read_through(database, *channels[11], WOKE + 90)
    assert "Connections read 1 of 1" in record(database, sleep_id)


def test_a_failed_or_unfinished_read_is_never_told_as_read(database: sqlite3.Connection) -> None:
    [gmail] = connections.list_connections(database)
    sleep_id = sleep(database, readers=[(gmail.id, "mail")])
    generation = source_wakes.read(database, gmail.id, "mail")

    # The first page read, acknowledged with more pages to go.
    source_positions.save(database, gmail.id, "mail", "m", "page-2", WOKE, again_at=WOKE)
    source_wakes.finish(database, gmail.id, "mail", generation, WOKE)
    assert [each.state for each in catching(database, sleep_id).sources] == ["reading"]

    source_positions.problem(database, gmail.id, "mail", "Gmail said 503", WOKE + 5)
    told = record(database, sleep_id)
    assert told.startswith(f"Couldn't finish catching up after your {COMPUTER} slept 2 h 45 min"), (
        told
    )
    assert "Connections read 0 of 1, couldn't read Google maya@northwind.io: Gmail said 503" in told


def test_a_run_the_user_deleted_is_deleted_and_an_expired_one_keeps_how_it_ended(
    database: sqlite3.Connection,
) -> None:
    for routine_id in ("digest", "standup"):
        routines.save(
            database,
            routine_id=routine_id,
            name=routine_id.title(),
            instruction="Do it",
            schedule="0 * * * *",
            timezone="UTC",
            enabled=True,
            next_at=WOKE + HOUR,
            now=WOKE - 4 * HOUR,
            max_delay_seconds=6 * 3600,
            trigger_json='{"kind": "schedule", "cron": "0 * * * *"}',
            follows_rep=False,
        )
    slot = WOKE - 15 * 60
    sleep_id = sleep(database, routines_due=[("digest", slot - 2 * HOUR, 3), ("standup", slot, 1)])
    deleted = run(database, "digest", slot)
    expired = run(database, "standup", slot)
    tasks.finish(database, expired, "completed", now=WOKE + 60)
    database.execute(
        "INSERT INTO expired_routine_runs(task_id, routine_id, ended, ended_at)"
        " VALUES(?, 'standup', 'completed', ?)",
        (expired.id, WOKE + 60),
    )

    database.execute("DELETE FROM tasks WHERE id IN (?, ?)", (deleted.id, expired.id))

    found = catching(database, sleep_id)
    assert [(each.name, each.state) for each in found.routines] == [
        ("Digest", "deleted"),
        ("Standup", "done"),
    ]
    told = record(database, sleep_id)
    assert told.startswith("Couldn't finish catching up after")
    assert "Digest deleted, 1 of 3 runs due; Standup done" in told


def run(database: sqlite3.Connection, routine_id: str, slot: float) -> tasks.Task:
    session = f"{routine_id}-{slot}"
    create_session(database, session, source="job", model="gpt-6-luna", now=WOKE)
    message_id = add_message(database, session, Message("user", "Run it"), now=WOKE)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message_id,
        instruction="Run it",
        trigger="job",
        toolset="routine",
        owner="test",
        now=WOKE,
    )
    database.execute(
        "INSERT INTO routine_runs (routine_id,task_id,scheduled_at,occurrence) VALUES (?,?,?,?)",
        (routine_id, task.id, slot, session),
    )
    return task


def test_a_skipped_run_is_never_told_as_caught_up_in_full(database: sqlite3.Connection) -> None:
    routines.save(
        database,
        routine_id="digest",
        name="Digest",
        instruction="Do it",
        schedule="0 * * * *",
        timezone="UTC",
        enabled=True,
        next_at=WOKE + HOUR,
        now=WOKE - 4 * HOUR,
        max_delay_seconds=3600,
        trigger_json='{"kind": "schedule", "cron": "0 * * * *"}',
        follows_rep=False,
    )
    slot = WOKE - 2 * HOUR
    sleep_id = sleep(database, routines_due=[("digest", slot, 1)])
    database.execute(
        "INSERT INTO routine_runs (routine_id,scheduled_at,occurrence,skip_reason)"
        " VALUES ('digest',?,'late',?)",
        (slot, "The occurrence is outside its catch-up window."),
    )

    told = record(database, sleep_id)
    assert told.startswith(
        f"Caught up after your {COMPUTER} slept 2 h 45 min, but some of it was skipped"
    )
    assert "Digest skipped (too late to run)" in told


def test_only_slots_the_computer_slept_through_count_as_rounds_missed_asleep(
    database: sqlite3.Connection,
) -> None:
    asleep_from = WOKE - 3 * HOUR
    for hour, reason in ((1, rounds.ASLEEP), (2, rounds.NOT_RUNNING)):
        rounds.missed(database, f"slot-{hour}", asleep_from + hour * HOUR, reason, now=WOKE)
    running = sleep(database, slept=3 * HOUR)
    found = sleep(database, WOKE + 60, slept=3 * HOUR, noticed="starting")

    assert catching(database, running).rounds_missed == 1
    assert catching(database, found).rounds_missed == 0
    assert "1 Round missed while asleep" in record(database, running)


def test_the_sleep_is_told_as_about_when_it_slept_or_unknown_when_found_at_start(
    database: sqlite3.Connection,
) -> None:
    same_day = sleep(database)
    overnight = sleep(database, WOKE + 24 * HOUR, slept=14 * HOUR)
    found = sleep(database, WOKE + 48 * HOUR, noticed="starting")

    zoned = {each.id: each.detail or "" for each in trail_sleeps.records(database, BERLIN)}
    assert zoned[f"sleep:{same_day}"].startswith(
        "Asleep from about 10:30 am to 1:15 pm on Fri 9 Oct"
    )
    assert zoned[f"sleep:{overnight}"].startswith(
        "Asleep from about 11:15 pm on Fri 9 Oct to 1:15 pm on Sat 10 Oct"
    )
    assert zoned[f"sleep:{found}"].startswith(
        "Found as Atlas started, so when it slept isn't known"
    )


def test_every_sleep_is_read_in_the_same_few_queries_however_many_are_kept(
    database: sqlite3.Connection,
) -> None:
    workspace = slack(database)
    readers = [(workspace.id, f"slack:channel-{each}") for each in range(20)]

    def queries() -> int:
        statements: list[str] = []
        database.set_trace_callback(statements.append)
        trail_sleeps.records(database, UTC)
        database.set_trace_callback(None)
        return len(statements)

    sleep(database, readers=readers)
    one = queries()
    for day in range(1, 30):
        sleep(database, WOKE + day * 24 * HOUR, readers=readers)

    assert queries() == one


def test_a_long_sleep_only_claims_the_number_of_occurrences_it_counted(
    database: sqlite3.Connection,
) -> None:
    sleep_id = sleep(database, routines_due=[("digest", WOKE - HOUR, 1000)])
    assert "1000 or more runs due" in record(database, sleep_id)
