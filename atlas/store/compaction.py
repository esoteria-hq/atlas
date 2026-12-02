"""Compacting the profile's database once (`atlas compact`, run with its engine and worker
stopped): one made before incremental auto-vacuum is copied whole into a new file with it on
(`VACUUM INTO`), which then takes its place, so the pages deleted work left are given back to the
disk and later ones are given back as they free up (`db.give_back_free_pages`). The copy needs room
for what the database holds, not twice its size; without it, or while something still has the
database open, nothing changes. The copy is on the disk before it replaces the database, and the
replacing is on the disk before `compact` returns, so a crash or power loss leaves one whole
database, the old or the new
(docs/adr/2026-11-05-atlas-own-finished-work-goes-after-30-days.md)."""

import os
import shutil
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from atlas import paths
from atlas.store.db import (
    FREE_PAGES_AT_ONCE,
    INCREMENTAL_AUTO_VACUUM,
    connect,
    give_back_free_pages,
    leave_wal,
)
from atlas.units import MIB

# What the copy may need beyond the pages in use: its own new pointer pages and the disk's slack.
_SPARE = 64 * MIB


@dataclass(frozen=True)
class Compacted:
    """Whether the database was compacted, and what happened, in words for the operator."""

    compacted: bool
    said: str


def _free_bytes(folder: Path) -> int:
    return shutil.disk_usage(folder).free


def _sync(path: Path) -> None:
    """Flush `path` (a file, or a folder's entries) to the disk."""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def compact(*, disk_free: Callable[[Path], int] = _free_bytes) -> Compacted:
    """Compact the profile's database: rebuilt with incremental auto-vacuum when it was made
    before it, else its free pages given back. Running it again only gives back what is free."""
    path = paths.database()
    with closing(connect()) as database:
        if database.execute("PRAGMA auto_vacuum").fetchone()[0] == INCREMENTAL_AUTO_VACUUM:
            while give_back_free_pages(database, pages=FREE_PAGES_AT_ONCE):
                pass
            return Compacted(True, "Gave the database's free pages back to the disk.")
        page_size, pages, free = (
            database.execute(f"PRAGMA {name}").fetchone()[0]
            for name in ("page_size", "page_count", "freelist_count")
        )
        needed = (pages - free) * page_size + _SPARE
        if disk_free(path.parent) < needed:
            return Compacted(
                False,
                f"No room for the copy: it needs {needed // MIB} MB free beside the database.",
            )
        # A running engine or worker would go on writing to the file the copy replaces.
        if not leave_wal(database):
            return Compacted(False, "The database is still open: stop its engine and worker first.")
        copy = path.with_name(path.name + ".compacting")
        copy.unlink(missing_ok=True)
        try:
            database.execute(f"PRAGMA auto_vacuum={INCREMENTAL_AUTO_VACUUM}")
            database.execute("VACUUM INTO ?", (str(copy),))
            with closing(sqlite3.connect(copy)) as copied:
                checked = copied.execute("PRAGMA integrity_check").fetchone()[0]
            # VACUUM INTO doesn't sync what it writes.
            _sync(copy)
        except BaseException:
            copy.unlink(missing_ok=True)
            database.execute("PRAGMA journal_mode=WAL")
            raise
        if checked != "ok":
            copy.unlink(missing_ok=True)
            database.execute("PRAGMA journal_mode=WAL")
            return Compacted(False, f"The copy failed its check ({checked}); nothing changed.")
    os.replace(copy, path)
    _sync(path.parent)
    connect().close()
    return Compacted(True, f"Compacted the database to {path.stat().st_size // MIB} MB.")
