"""Compacting a profile's database once, with its engine and worker stopped: a database from before
incremental auto-vacuum is rebuilt with it, giving its free pages back, and is refused when the
disk has no room for the copy or something still has the database open."""

import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

from atlas import paths
from atlas.store import compaction
from atlas.store.db import connect, give_back_free_pages


def _old_database_with_free_pages() -> int:
    """The profile's database as one made before incremental auto-vacuum, with work deleted from
    it; its size in bytes."""
    with closing(connect()) as database:
        database.execute("PRAGMA auto_vacuum=0")
        database.execute("VACUUM")
        database.execute("CREATE TABLE old_work (words TEXT)")
        database.executemany("INSERT INTO old_work VALUES (?)", [("x" * 4000,)] * 2000)
        database.execute("DELETE FROM old_work")
        assert database.execute("PRAGMA freelist_count").fetchone()[0] > 1000
    return paths.database().stat().st_size


def test_an_old_database_is_rebuilt_smaller_with_incremental_auto_vacuum() -> None:
    before = _old_database_with_free_pages()

    result = compaction.compact()

    assert result.compacted
    assert paths.database().stat().st_size < before / 2
    with closing(connect()) as database:
        assert database.execute("PRAGMA auto_vacuum").fetchone()[0] == 2
        assert database.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
        assert database.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_a_database_with_incremental_auto_vacuum_gives_its_free_pages_back() -> None:
    with closing(connect()) as database:
        database.execute("CREATE TABLE old_work (words TEXT)")
        database.executemany("INSERT INTO old_work VALUES (?)", [("x" * 4000,)] * 500)
        database.execute("DELETE FROM old_work")
        assert database.execute("PRAGMA freelist_count").fetchone()[0] > 400

        while give_back_free_pages(database, pages=100):
            pass

        assert database.execute("PRAGMA freelist_count").fetchone()[0] == 0


def test_no_room_on_the_disk_for_the_copy_changes_nothing() -> None:
    before = _old_database_with_free_pages()

    result = compaction.compact(disk_free=lambda _: 1024)

    assert not result.compacted
    assert "room" in result.said
    assert paths.database().stat().st_size == before


def test_a_database_still_open_elsewhere_is_left_alone() -> None:
    before = _old_database_with_free_pages()
    with closing(sqlite3.connect(paths.database())) as engine:
        engine.execute("BEGIN")
        engine.execute("SELECT count(*) FROM sessions").fetchone()

        result = compaction.compact()

    assert not result.compacted
    assert "open" in result.said
    assert paths.database().stat().st_size == before


@pytest.mark.no_database
def test_a_new_database_is_made_with_incremental_auto_vacuum() -> None:
    with closing(connect()) as database:
        assert database.execute("PRAGMA auto_vacuum").fetchone()[0] == 2


def _path_of(fd: int) -> str:
    if sys.platform == "darwin":
        import fcntl

        return fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).rstrip(b"\0").decode()
    return os.readlink(f"/proc/self/fd/{fd}")


def test_the_copy_reaches_the_disk_before_it_takes_the_databases_place(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _old_database_with_free_pages()
    database, folder = paths.database().resolve(), paths.database().resolve().parent
    synced: list[tuple[str, bool]] = []
    fsync = os.fsync

    def recorded(fd: int) -> None:
        # Each sync, and whether the database is still the old one (not rebuilt) as it runs.
        with closing(sqlite3.connect(database)) as now:
            old = now.execute("PRAGMA auto_vacuum").fetchone()[0] == 0
        synced.append((str(Path(_path_of(fd)).resolve()), old))
        fsync(fd)

    monkeypatch.setattr(os, "fsync", recorded)

    assert compaction.compact().compacted

    copy = str(database.with_name(database.name + ".compacting"))
    assert (copy, True) in synced
    assert (str(folder), False) in synced


def test_a_copy_that_cannot_reach_the_disk_leaves_the_database_as_it_was(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = _old_database_with_free_pages()
    fsync = os.fsync

    def failing(fd: int) -> None:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(os, "fsync", failing)

    with pytest.raises(OSError):
        compaction.compact()

    monkeypatch.setattr(os, "fsync", fsync)
    assert paths.database().stat().st_size == before
    assert not paths.database().with_name(paths.database().name + ".compacting").exists()
    with closing(connect()) as database:
        assert database.execute("PRAGMA auto_vacuum").fetchone()[0] == 0
        assert database.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert database.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
