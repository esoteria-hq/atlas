"""A profile made while the first teammate was named for its role gets the name Atlas, and any name
the user gave stays."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import db, teammates

MIGRATION = (
    Path(db.__file__).parent / "migrations" / "202612221200_primary_teammate_is_atlas.sql"
).read_text(encoding="utf-8")


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(db.connect()) as database:
        yield database


def _named(database: sqlite3.Connection, name: str) -> teammates.Teammate:
    primary = teammates.ensure_primary(database, now=1)
    database.execute("UPDATE teammates SET name = ? WHERE id = ?", (name, primary.id))
    database.execute(
        "UPDATE sessions SET title = ?, title_source = 'derived' WHERE id = ?",
        (name, primary.session_id),
    )
    return primary


def _now(database: sqlite3.Connection, primary: teammates.Teammate) -> tuple[str, str]:
    title = database.execute(
        "SELECT title FROM sessions WHERE id = ?", (primary.session_id,)
    ).fetchone()
    again = teammates.get_teammate(database, primary.id)
    assert again is not None
    return again.name, str(title[0])


@pytest.mark.parametrize(("before", "after"), [("Primary", "Atlas"), ("Jarvis", "Jarvis")])
def test_only_the_name_nobody_chose_changes(
    database: sqlite3.Connection, before: str, after: str
) -> None:
    primary = _named(database, before)
    database.executescript(MIGRATION)
    assert _now(database, primary) == (after, after)


def test_a_teammate_already_called_atlas_keeps_it(database: sqlite3.Connection) -> None:
    primary = _named(database, "Primary")
    teammates.create_teammate(database, teammates.TeammateCreateOptions(name="atlas"), now=2)
    database.executescript(MIGRATION)
    assert _now(database, primary) == ("Primary", "Primary")


def test_the_old_name_still_finds_them(database: sqlite3.Connection) -> None:
    primary = teammates.ensure_primary(database, now=1)
    found = teammates.find_by_name(database, "primary")
    assert found is not None and found.id == primary.id
