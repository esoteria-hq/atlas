"""Work the Round started before its fact was kept on the work is marked when the profile upgrades
(202611181201_round_work_kept.sql) exactly as the engine marks it as the work is admitted
(`round_started`): each piece of work below is built by the engine's own writers, its facts are
then wiped as an engine before this change kept none, and the backfill must give each the answer
the engine gave."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import round_started, task_directions, tasks
from atlas.store.db import MIGRATIONS, migrate, open_database
from tests.store.test_round_started import (
    check_fires,
    opened_by,
    round_wake_up,
    started_by_the_round,
)
from tests.store.test_round_work_made_the_users import ran
from tests.store.work_origins import NOW, asked, scheduled_from, woken

KEPT = "202611181201_round_work_kept.sql"


def _the_rounds_own(database: sqlite3.Connection) -> dict[str, tuple[tasks.Task, bool]]:
    """The Round's work, and the work made from it, with whether each is the Round's."""
    wake_up, item_id = started_by_the_round(database)
    check = check_fires(database, item_id, wake_up)
    routine = scheduled_from(database, wake_up, "Read Brex's spend")
    carried = asked(database, "News for the card.", trigger="event", directed=False)
    database.execute("UPDATE tasks SET session_id=? WHERE id=?", (wake_up.session_id, carried.id))
    database.execute("INSERT INTO execution_followups VALUES(?,?)", (carried.id, wake_up.id))
    round_started.admitted(database, carried.id)
    # What a Round item's check writes and sets up is the Round's too, and so on down.
    written = opened_by(database, check, "acme-payment")
    from_the_check = scheduled_from(database, check, "Read Brex's spend again")
    deeper = ran(database, from_the_check, "scheduled:2")
    written_by_the_run = opened_by(database, deeper, "acme-refund")
    return {
        "the Round's Wake-up": (wake_up, True),
        "its item's check": (check, True),
        "the scheduled run of a routine it set up": (ran(database, routine, "scheduled:1"), True),
        "that routine's Run now": (ran(database, routine, "manual:1"), False),
        "work carrying on its card": (carried, True),
        "the check of an item its check first wrote": (
            check_fires(database, written.id, check),
            True,
        ),
        "the run of a routine its check set up": (deeper, True),
        "the check of an item that run first wrote": (
            check_fires(database, written_by_the_run.id, deeper),
            True,
        ),
    }


def _what_the_user_made_theirs(database: sqlite3.Connection) -> dict[str, tuple[tasks.Task, bool]]:
    """The Round's work the user answered, and what follows from their answer."""
    answered, answered_item = started_by_the_round(database, "globex-renewal")
    task_directions.add_authority(database, answered.id, "Yes.", now=NOW)
    wake_up, item_id = started_by_the_round(database, "umbrella-renewal")
    first = check_fires(database, item_id, wake_up)
    task_directions.add_authority(database, first.id, "Yes, look.", now=NOW)
    routine = scheduled_from(database, wake_up, "Read Brex's spend for Umbrella")
    run = ran(database, routine, "scheduled:1")
    task_directions.add_authority(database, run.id, "Go on.", now=NOW)
    # An item the Round's Wake-up wrote after the user answered it, and one it wrote before.
    after, _ = started_by_the_round(database, "hooli-renewal")
    task_directions.add_authority(database, after.id, "Yes.", now=NOW)
    written_after = opened_by(database, after, "hooli-payment")
    before, _ = started_by_the_round(database, "soylent-renewal")
    written_before = opened_by(database, before, "soylent-payment")
    task_directions.add_authority(database, before.id, "Yes.", now=NOW + 60)
    return {
        "a Wake-up of the Round's the user answered": (answered, False),
        "the check after the user answered the Round's Wake-up": (
            check_fires(database, answered_item, answered),
            False,
        ),
        "the check after the user answered a Round item's check": (
            check_fires(database, item_id, first),
            False,
        ),
        "a Round routine's run the user answered": (run, False),
        "the check of an item the Round's Wake-up wrote after the user answered it": (
            check_fires(database, written_after.id, after),
            False,
        ),
        "the check of an item the Round's Wake-up wrote before the user answered it": (
            check_fires(database, written_before.id, before),
            True,
        ),
    }


def _not_the_rounds(database: sqlite3.Connection) -> dict[str, tuple[tasks.Task, bool]]:
    """Work on an item the user's chat opened, and Atlas's own work outside the Round."""
    users = opened_by(database, asked(database, "Follow Initech's renewal"), "initech-renewal")
    on_users = round_wake_up(database, users.id)
    routine = scheduled_from(database, on_users, "Read Brex's spend for Initech")
    noticed = woken(database, directed=False)
    from_the_news = scheduled_from(database, noticed, "Read Brex's spend after the news")
    return {
        "a Wake-up the Round started on an item the user's chat opened": (on_users, False),
        "the run of a routine that Wake-up set up": (ran(database, routine, "scheduled:1"), False),
        "a check the Round set on the user's item": (
            check_fires(database, users.id, asked(database, "Go over.", trigger="round")),
            False,
        ),
        "a Wake-up an app's change woke": (noticed, False),
        "the run of a routine that Wake-up set up on its own": (
            ran(database, from_the_news, "scheduled:1"),
            False,
        ),
    }


@pytest.mark.no_database
def test_the_backfill_marks_what_the_engine_marks_as_work_is_admitted(tmp_path: Path) -> None:
    old = tmp_path / "old-migrations"
    old.mkdir()
    for source in MIGRATIONS.iterdir():
        if source.is_file() and source.name != KEPT:
            (old / source.name).write_bytes(source.read_bytes())
    with closing(open_database()) as database:
        migrate(database, old)
        cases = {
            **_the_rounds_own(database),
            **_what_the_user_made_theirs(database),
            **_not_the_rounds(database),
        }
        expected = {name: rounds for name, (_, rounds) in cases.items()}
        runtime = {
            name: round_started.by_the_round(database, task) for name, (task, _) in cases.items()
        }
        # An engine before this change kept none of it.
        database.execute("UPDATE tasks SET round_work=0")
        database.execute("UPDATE open_items SET round_work=0, taken_by_the_user=0")
        database.execute("UPDATE routines SET round_work=0")
        database.commit()

        assert migrate(database) == [KEPT]

        backfilled = {
            name: round_started.by_the_round(database, task) for name, (task, _) in cases.items()
        }
    assert runtime == expected
    assert backfilled == runtime, "\n".join(
        f"{name}: engine {runtime[name]}, backfill {backfilled[name]}"
        for name in cases
        if backfilled[name] != runtime[name]
    )
