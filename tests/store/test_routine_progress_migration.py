"""A profile upgrading to 202611251000_routine_progress_goes_with_its_card.sql keeps each routine
run's progress, and a routine run with progress can then be deleted, its progress with it: before,
the database refused the delete, and the hourly expiry of Atlas's finished work failed on it every
pass (ESO-395)."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import tasks
from atlas.store.db import MIGRATIONS, migrate, open_database
from atlas.store.sessions import Message, add_message, create_session

CHANGE = "202611251000_routine_progress_goes_with_its_card.sql"


def _routine_run(database: sqlite3.Connection, session_id: str) -> str:
    """A routine run's task with its card and the progress it kept; its task id."""
    create_session(database, session_id, source="job", model="gpt-6-luna", now=0)
    message_id = add_message(database, session_id, Message("user", "Watch the mail"), now=0)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Watch the mail",
        trigger="job",
        toolset="routine",
        owner="test",
        now=0,
    )
    database.execute(
        "INSERT INTO execution_cards(task_id,title,scheduled_at) VALUES(?,'Mail watch',0)",
        (task.id,),
    )
    database.execute(
        "INSERT INTO routine_progress(task_id,progress_json,quiet,observation)"
        " VALUES(?,'{\"seen\":3}',1,'three new')",
        (task.id,),
    )
    return task.id


@pytest.mark.no_database
def test_progress_is_kept_and_then_goes_with_its_run(tmp_path: Path) -> None:
    old = tmp_path / "old-migrations"
    old.mkdir()
    for source in MIGRATIONS.iterdir():
        if source.is_file() and source.name != CHANGE:
            (old / source.name).write_bytes(source.read_bytes())
    with closing(open_database()) as database:
        migrate(database, old)
        refused = _routine_run(database, "refused")
        kept = _routine_run(database, "kept")
        database.commit()
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            database.execute("DELETE FROM tasks WHERE id=?", (refused,))

        assert migrate(database) == [CHANGE]

        assert database.execute(
            "SELECT progress_json,quiet,observation FROM routine_progress WHERE task_id=?",
            (kept,),
        ).fetchall() == [('{"seen":3}', 1, "three new")]
        database.execute("DELETE FROM tasks WHERE id=?", (refused,))
        assert database.execute(
            "SELECT task_id FROM routine_progress ORDER BY task_id"
        ).fetchall() == [(kept,)]
