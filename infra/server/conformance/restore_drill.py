"""A profile's backup restores whole: `profile-backup` takes it and puts it down in a scratch
folder, then this checks the result itself, never trusting the code it checks: the database sound
(`PRAGMA integrity_check`), each table holding the rows of what it was taken from, each file the
same bytes.

With `--create` (CI) a test profile is stopped and backed up, so its database at rest is what
the restore must match; otherwise the newest backup on the server is put down and matched against
the backup unpacked by hand, and the live profiles are left alone.
"""

import gzip
import shutil
import sqlite3
import tarfile
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from probes import Failed
from probes import run as _run

BACKUPS = Path("/var/backups/atlas/profiles")
Check = tuple[str, Callable[[], None]]


class _Profile(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def home(self) -> Path: ...


def checks(profile: _Profile, *, create: bool) -> list[Check]:
    if create:
        return [(f"{profile.name}'s backup restores whole", lambda: _drill_stopped(profile))]
    newest = sorted(BACKUPS.glob("*/*/manifest.json"), key=lambda found: found.parent.name)
    if not newest:
        return []
    backup = newest[-1].parent
    return [(f"the newest backup, {backup}, restores whole", lambda: _drill_kept(backup))]


def compare(source: Path, restored: Path) -> None:
    """Raises Failed unless the ATLAS_HOME-shaped `restored` holds a sound database with the rows
    of the database `source`/atlas.db, and every other file in it is the same as `source`'s."""
    problems = _integrity(restored / "atlas.db")
    if problems != "ok":
        raise Failed(f"the restored database isn't sound: {problems}")
    rows, expected = _rows(restored / "atlas.db"), _rows(source / "atlas.db")
    if rows != expected:
        names = rows.keys() | expected.keys()
        differ = sorted(name for name in names if rows.get(name) != expected.get(name))
        raise Failed(f"restored rows differ in {', '.join(differ)}")
    for path in restored.rglob("*"):
        if path.is_file() and path.name != "atlas.db":
            original = source / path.relative_to(restored)
            if not original.is_file() or original.read_bytes() != path.read_bytes():
                raise Failed(f"{path.relative_to(restored)} isn't the profile's own")


def _drill_stopped(profile: _Profile) -> None:
    units = (f"atlas-serve@{profile.name}.service", f"atlas-worker@{profile.name}.service")
    with tempfile.TemporaryDirectory(prefix="atlas-restore-drill-") as scratch:
        _run("systemctl", "stop", *units)
        try:
            # Kept with the server's backups, so each later smoke check restores it too.
            taken = _run("profile-backup", "take", profile.name).stdout.split()[-1]
            _run("profile-backup", "restore", taken, "--into", f"{scratch}/restored")
            compare(profile.home / ".atlas", Path(scratch) / "restored")
        finally:
            _run("systemctl", "start", *units)


def _drill_kept(backup: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="atlas-restore-drill-") as scratch:
        _run("profile-backup", "restore", str(backup), "--into", f"{scratch}/restored")
        # The backup unpacked by hand: what the restore must have put down.
        taken = Path(scratch) / "taken"
        taken.mkdir()
        with gzip.open(backup / "atlas.db.gz") as packed, (taken / "atlas.db").open("wb") as raw:
            shutil.copyfileobj(packed, raw)
        with tarfile.open(backup / "files.tar.gz", "r:gz") as files:
            files.extractall(taken, filter="data")
        compare(taken, Path(scratch) / "restored")


def _integrity(database: Path) -> str:
    connection = sqlite3.connect(database)
    try:
        return "; ".join(row for (row,) in connection.execute("PRAGMA integrity_check"))
    finally:
        connection.close()


def _rows(database: Path) -> dict[str, int]:
    connection = sqlite3.connect(database)
    try:
        tables = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "AND sql NOT LIKE 'CREATE VIRTUAL TABLE%'"
        ).fetchall()
        return {
            name: connection.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
            for (name,) in tables
        }
    finally:
        connection.close()
