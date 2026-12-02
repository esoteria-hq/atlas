"""Open items saved before items kept notes carry over: an item whose heading had grown into a
progress log keeps every word, its heading cut to 120 characters and the whole of it moved to its
notes, and migrating again changes nothing."""

import shutil
from contextlib import closing
from pathlib import Path

import pytest

from atlas import paths
from atlas.store import open_items
from atlas.store.db import MIGRATIONS, connect, migrate, open_database

NOTES = "202611111300_open_items_keep_notes.sql"
LOG = "Benchling's questionnaire went past its deadline. " * 12


@pytest.mark.no_database
def test_a_heading_grown_into_a_log_moves_to_the_notes_and_a_second_run_changes_nothing(
    tmp_path: Path,
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < NOTES:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        for identifier, text in (("long", LOG.strip()), ("short", "Kush's intro call")):
            database.execute(
                "INSERT INTO open_items(id,goal_key,text,done_when,next,waiting_on,check_at,"
                "created_at,updated_at) VALUES(?,?,?,'d','','them',NULL,1,1)",
                (identifier, identifier, text),
            )
        database.commit()

        migrate(database)
        long, short = open_items.get(database, "long"), open_items.get(database, "short")
        assert long is not None and short is not None
        assert len(long.text) <= 120 and LOG.startswith(long.text.rstrip("…"))
        assert long.notes == LOG.strip()
        assert (short.text, short.notes) == ("Kush's intro call", "")

        assert migrate(database) == []
        assert open_items.get(database, "long") == long


@pytest.mark.no_database
def test_open_items_md_reads_as_the_migrated_items_once_the_engine_opens_its_database(
    tmp_path: Path,
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < NOTES:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        database.execute(
            "INSERT INTO open_items(id,goal_key,text,done_when,next,waiting_on,check_at,"
            "created_at,updated_at) VALUES('long','long',?,'d','','them',NULL,1,1)",
            (LOG.strip(),),
        )
        database.commit()
    paths.open_items_file().parent.mkdir(parents=True, exist_ok=True)
    paths.open_items_file().write_text(f"# Open items\n\n## {LOG.strip()} (id: long)\n")

    with closing(connect()) as database:
        long = open_items.get(database, "long")
    assert long is not None
    assert f"## {long.text} (id: long)\n" in paths.open_items_file().read_text()
