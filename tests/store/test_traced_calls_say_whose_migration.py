"""A profile upgrading to 202612071200_traced_calls_say_whose_and_redirected.sql knows which calls
of a run still going were its own, so that run's marks count them when the engine settles it;
running the upgrade again changes nothing, and an insert that names neither column still works."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import runs, sessions
from atlas.store.db import MIGRATIONS, migrate, open_database
from atlas.store.usage import Usage

CHANGE = "202612071200_traced_calls_say_whose_and_redirected.sql"


def _run(database: sqlite3.Connection, session_id: str) -> str:
    return runs.begin(
        database,
        session_id=session_id,
        task_id=None,
        trigger="chat",
        toolset="chat",
        surface=None,
        prompt_version=None,
        model="gpt-6-luna",
        now=10,
    ).id


def _traced_naming_neither(
    database: sqlite3.Connection, call_id: str, run_id: str | None, key: str, value: str
) -> None:
    database.execute(
        "INSERT INTO trace_calls (id, run_id, job_run_id, model, request, status,"
        " started_at, coding_job_id) VALUES (?, ?, ?, ?, ?, 'going', ?, ?)",
        (call_id, run_id, None, "gpt-6-luna", f'{{"{key}": "{value}"}}', 11, None),
    )


def _whose(database: sqlite3.Connection) -> dict[str, tuple[int, int]]:
    rows = database.execute("SELECT id, runs_own, redirected FROM trace_calls").fetchall()
    return {call_id: (own, redirected) for call_id, own, redirected in rows}


@pytest.mark.no_database
def test_a_going_runs_own_calls_are_its_own_after_the_upgrade_and_no_other_call_is(
    tmp_path: Path,
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for source in MIGRATIONS.iterdir():
        if source.is_file() and source.name != CHANGE:
            (before / source.name).write_bytes(source.read_bytes())
    with closing(open_database()) as database:
        migrate(database, before)
        sessions.create_session(database, "s-1", source="chat", model="gpt-6-luna", now=1)
        going, ended = _run(database, "s-1"), _run(database, "s-1")
        runs.end(database, ended, ending="answered", detail=None, usage=Usage(), now=12)
        _traced_naming_neither(database, "own", going, "prompt_cache_key", "dana:s-1")
        _traced_naming_neither(database, "own-video", going, "scope", "dana:s-1")
        _traced_naming_neither(database, "title", going, "prompt_cache_key", "dana:title")
        _traced_naming_neither(database, "near-miss", going, "prompt_cache_key", "dana:xs-1")
        _traced_naming_neither(database, "ended-own", ended, "prompt_cache_key", "dana:s-1")
        _traced_naming_neither(database, "outside-any-run", None, "prompt_cache_key", "dana:s-1")
        database.commit()

        assert migrate(database) == [CHANGE]
        upgraded = _whose(database)
        assert upgraded == {
            "own": (1, 0),
            "own-video": (1, 0),
            "title": (0, 0),
            "near-miss": (0, 0),
            "ended-own": (0, 0),
            "outside-any-run": (0, 0),
        }

        assert migrate(database) == []
        written = MIGRATIONS.joinpath(CHANGE).read_text()
        database.execute(written[written.index("UPDATE") :])
        assert _whose(database) == upgraded

        _traced_naming_neither(
            database, "naming-neither-column", going, "prompt_cache_key", "dana:s-1"
        )
        assert _whose(database)["naming-neither-column"] == (0, 0)
