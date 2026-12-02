"""How work started and whose words direct it: each task's origin (the user's request, a routine
they accepted, a later check finishing a user's task, Atlas's own work), who made each routine,
and the user's own directions apart from the instructions Atlas or a routine began a run with."""

import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import execution_cards, routines, task_directions, tasks
from atlas.store.db import MIGRATIONS, connect, migrate, open_database
from tests.store.work_origins import (
    NOW,
    asked,
    run_of,
    saved_routine,
    scheduled_from,
    woken,
)


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


def test_the_users_chat_and_compose_requests_are_user_requests(
    database: sqlite3.Connection,
) -> None:
    chat = asked(database, "Move Acme to Negotiation in HubSpot")
    compose = asked(database, "Reply to Dana", trigger="compose")

    assert execution_cards.origin(database, chat.id).origin == "user_request"
    assert execution_cards.origin(database, compose.id).origin == "user_request"
    assert not execution_cards.atlas_initiated(database, chat.id)


def test_a_run_of_a_routine_the_user_saved_is_a_routine_run(
    database: sqlite3.Connection,
) -> None:
    routine = saved_routine(database)
    run = run_of(database, routine)

    assert routines.made_by(database, routine.id) == routines.MadeBy("routine", None)
    assert execution_cards.origin(database, run.id) == execution_cards.WorkOrigin(
        "routine", routine.id
    )
    assert not execution_cards.atlas_initiated(database, run.id)


def test_atlas_waking_on_a_change_is_atlas_initiated(database: sqlite3.Connection) -> None:
    wake_up = woken(database)

    assert execution_cards.origin(database, wake_up.id).origin == "atlas_initiated"
    assert execution_cards.atlas_initiated(database, wake_up.id)


def test_a_check_atlas_schedules_to_finish_the_users_task_continues_that_task(
    database: sqlite3.Connection,
) -> None:
    request = asked(database, "Update the CRM when the contract arrives")
    routine = scheduled_from(database, request)
    check = run_of(database, routine, check=True)

    assert routines.made_by(database, routine.id) == routines.MadeBy(
        "task_continuation", request.id
    )
    assert routines.made_by(database, routine.id).by == "atlas"  # pyright: ignore[reportOptionalMemberAccess] - the routine was made above
    assert execution_cards.origin(database, check.id) == execution_cards.WorkOrigin(
        "task_continuation", routine.id, request.id
    )
    # An Open item's check finishing the user's task keeps that task's authority (#A7).
    assert not execution_cards.atlas_initiated(database, check.id)


def test_a_check_scheduled_from_a_continuation_continues_the_original_task(
    database: sqlite3.Connection,
) -> None:
    request = asked(database, "Chase the signed contract until it arrives")
    first = run_of(database, scheduled_from(database, request), check=True)
    again = scheduled_from(database, first, "Look for the contract again tomorrow")

    assert routines.made_by(database, again.id) == routines.MadeBy("task_continuation", request.id)


def test_a_follow_up_atlas_schedules_from_its_own_wake_up_stays_atlas_initiated(
    database: sqlite3.Connection,
) -> None:
    wake_up = woken(database)
    routine = scheduled_from(database, wake_up, "Look at the deal again on Friday")
    check = run_of(database, routine, check=True)

    assert routines.made_by(database, routine.id) == routines.MadeBy("atlas_initiated", wake_up.id)
    assert execution_cards.atlas_initiated(database, check.id)


def test_a_check_scheduled_from_a_wake_up_with_no_direction_stays_atlas_initiated(
    database: sqlite3.Connection,
) -> None:
    wake_up = woken(database, directed=False)
    routine = scheduled_from(database, wake_up, "Look at the deal again on Friday")
    check = run_of(database, routine, check=True)

    assert task_directions.rep_instructions(database, wake_up) in ([], [""])
    assert routines.made_by(database, routine.id) == routines.MadeBy("atlas_initiated", wake_up.id)
    assert execution_cards.origin(database, check.id).origin == "atlas_initiated"


def test_the_users_directions_are_their_own_words_oldest_first(
    database: sqlite3.Connection,
) -> None:
    request = asked(database, "Draft a note to Acme")
    task_directions.add_authority(
        database, request.id, "Actually, make it to Dana only", now=NOW + 5
    )

    assert task_directions.user_directions(database, request, began_with_theirs=True) == [
        task_directions.Direction("Draft a note to Acme", NOW, "typed"),
        task_directions.Direction("Actually, make it to Dana only", NOW + 5, "typed"),
    ]


def test_a_routine_runs_instruction_and_accepted_limits_are_no_words_of_the_users(
    database: sqlite3.Connection,
) -> None:
    run = run_of(database, saved_routine(database))
    task_directions.add_authority(database, run.id, "Skip the closed ones", now=NOW + 9)

    assert task_directions.user_directions(database, run, began_with_theirs=False) == [
        task_directions.Direction("Skip the closed ones", NOW + 9, "typed")
    ]


def test_old_release_authority_inserts_still_work_and_cannot_mint_typed_approval(
    database: sqlite3.Connection,
) -> None:
    request = asked(database, "Draft a note to Acme")
    # The released writer names these three columns; rollback must retain that exact SQL shape.
    database.execute(
        "INSERT INTO task_authority (task_id,instruction,created_at) VALUES (?,?,?)",
        (request.id, "send it", NOW + 1),
    )
    with closing(connect()) as restarted:
        directions = task_directions.user_directions(restarted, request, began_with_theirs=True)
        assert [direction.input_kind for direction in directions] == ["typed", "spoken"]


@pytest.mark.no_database
def test_routines_made_before_their_origin_was_kept_take_it_from_where_they_came_from(
    tmp_path: Path,
) -> None:
    added = "202610161804_routines_remember_who_made_them.sql"
    # Each reads the origin the added migration keeps, so it runs after it.
    reads_it = ["202611151400_next_checks_live_on_the_item.sql", "202611181201_round_work_kept.sql"]
    old = tmp_path / "old-migrations"
    old.mkdir()
    for source in MIGRATIONS.iterdir():
        if source.is_file() and source.name not in (added, *reads_it):
            (old / source.name).write_bytes(source.read_bytes())
    with closing(open_database()) as database:
        migrate(database, old)
        request = asked(database, "Update the CRM when the contract arrives")
        from_chat = _scheduled_before_origins(database, request)
        wake_up = woken(database)
        from_wake_up = _scheduled_before_origins(database, wake_up)
        from_check = _scheduled_before_origins(database, run_of(database, from_chat, check=True))
        users = saved_routine(database)
        database.commit()

        assert migrate(database) == [added, *reads_it]

        assert routines.made_by(database, users.id) == routines.MadeBy("routine", None)
        assert routines.made_by(database, from_chat.id) == routines.MadeBy(
            "task_continuation", request.id
        )
        assert routines.made_by(database, from_wake_up.id) == routines.MadeBy(
            "atlas_initiated", wake_up.id
        )
        assert routines.made_by(database, from_check.id) == routines.MadeBy(
            "task_continuation", request.id
        )


def _scheduled_before_origins(database: sqlite3.Connection, task: tasks.Task) -> routines.Routine:
    """A routine Atlas scheduled from `task` as an engine before this change saved one: its
    automation and first origin, with no origin of its own."""
    routine = saved_routine(database, "Look again later")
    root = tasks.root(database, task)
    database.execute(
        "INSERT INTO routine_automation(routine_id,subject,reason,goal,scope_json,match_key) "
        "VALUES(?,?,?,?,?,?)",
        (routine.id, "s", "r", root.instruction, json.dumps({}), uuid.uuid4().hex),
    )
    database.execute(
        "INSERT INTO routine_origins(routine_id,creator_task_id,owner_task_id,dispatch_key,"
        "request,trigger,created_at) VALUES(?,?,?,?,?,?,?)",
        (routine.id, task.id, root.id, uuid.uuid4().hex, root.instruction, task.trigger, NOW),
    )
    return routine
