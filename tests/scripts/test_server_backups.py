"""A deploy copies each profile's database before migrating it and can put the copy back; the
daily backups carry a profile's database and files and restore whole
(docs/adr/2026-10-25-a-deploy-copies-each-database-before-migrating.md)."""

import os
import sqlite3
import tarfile
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

from infra.server import backups


@pytest.fixture(autouse=True)
def any_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    """The developer's own disk may be nearly full; the room check has its own test."""
    monkeypatch.setattr(backups, "SPARE_DISK", 0.0)


@pytest.fixture
def live(tmp_path: Path) -> sqlite3.Connection:
    """A profile's database as the engine holds it: WAL, with writes still in the WAL file."""
    home = tmp_path / ".atlas"
    home.mkdir()
    connection = sqlite3.connect(home / "atlas.db", isolation_level=None)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA wal_autocheckpoint=0")
    connection.execute("CREATE TABLE notes (body TEXT)")
    connection.executemany("INSERT INTO notes VALUES (?)", [("one",), ("two",)])
    return connection


def notes(database: Path) -> list[str]:
    with sqlite3.connect(database) as reading:
        return [body for (body,) in reading.execute("SELECT body FROM notes ORDER BY rowid")]


def test_a_pre_release_copy_holds_what_the_live_engine_wrote_even_in_its_wal(
    live: sqlite3.Connection, tmp_path: Path
) -> None:
    database = tmp_path / ".atlas" / "atlas.db"

    copy = backups.take_pre_release_copy(database, "abc123def456")

    assert copy == database.with_name("atlas.db.pre-abc123def456")
    assert notes(copy) == ["one", "two"]
    assert not copy.with_name(copy.name + "-wal").exists()


def test_putting_a_pre_release_copy_back_undoes_what_came_after_it(
    live: sqlite3.Connection, tmp_path: Path
) -> None:
    database = tmp_path / ".atlas" / "atlas.db"
    copy = backups.take_pre_release_copy(database, "abc123def456")
    live.execute("ALTER TABLE notes RENAME TO old_notes")
    live.execute("CREATE TABLE notes (body TEXT, said_by TEXT)")
    live.execute("INSERT INTO notes VALUES ('three', 'rep')")
    live.close()

    backups.restore_database(copy, database)

    assert notes(database) == ["one", "two"]
    with sqlite3.connect(database) as reading:
        (mode,) = reading.execute("PRAGMA journal_mode").fetchone()
    assert mode == "wal"


def test_this_deploys_copy_and_the_live_releases_are_kept(
    live: sqlite3.Connection, tmp_path: Path
) -> None:
    database = tmp_path / ".atlas" / "atlas.db"
    for at, release in enumerate(["aaa", "bbb"]):
        copy = backups.take_pre_release_copy(database, release)
        os.utime(copy, (1_000_000 + at, 1_000_000 + at))
    database.with_name("atlas.db.pre-bbb.partial").write_bytes(b"cut short")

    backups.take_pre_release_copy(database, "ccc")

    kept = sorted(path.name for path in database.parent.glob("atlas.db.pre-*"))
    assert kept == ["atlas.db.pre-bbb", "atlas.db.pre-ccc"]


def test_a_failed_deploy_leaves_the_live_releases_copy_to_roll_back_with(
    live: sqlite3.Connection, tmp_path: Path
) -> None:
    # bbb went live, ccc's deploy copied then failed: a later `rollback --restore-databases` from
    # bbb still finds bbb's copy (CI's server workflow, 2026-11-05).
    database = tmp_path / ".atlas" / "atlas.db"
    for at, release in enumerate(["aaa", "bbb", "ccc"]):
        copy = backups.take_pre_release_copy(database, release)
        os.utime(copy, (1_000_000 + at, 1_000_000 + at))

    assert backups.pre_release_copy(database, "bbb").exists()


def _disk_holding(database: Path, free_without_copies: int) -> Callable[[Path], SimpleNamespace]:
    """A disk whose free room is `free_without_copies` less what the pre-release copies hold."""

    def usage(_: Path) -> SimpleNamespace:
        held = sum(path.stat().st_size for path in database.parent.glob("atlas.db.pre-*"))
        return SimpleNamespace(total=10**9, used=0, free=free_without_copies - held)

    return usage


def test_when_an_older_copy_is_what_leaves_no_room_it_goes_first(
    live: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / ".atlas" / "atlas.db"
    live.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    old = backups.take_pre_release_copy(database, "aaa")
    os.utime(old, (1_000_000, 1_000_000))
    live_copy = backups.take_pre_release_copy(database, "bbb")
    os.utime(live_copy, (1_000_001, 1_000_001))
    room = 2 * database.stat().st_size + old.stat().st_size // 2
    monkeypatch.setattr(backups.shutil, "disk_usage", _disk_holding(database, room))

    backups.take_pre_release_copy(database, "ccc")

    kept = sorted(path.name for path in database.parent.glob("atlas.db.pre-*"))
    assert kept == ["atlas.db.pre-bbb", "atlas.db.pre-ccc"]


def test_the_live_releases_copy_never_goes_to_make_room(
    live: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / ".atlas" / "atlas.db"
    live.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    live_copy = backups.take_pre_release_copy(database, "aaa")
    # Dropping the live release's copy would make room; it stays, and this copy is refused.
    room = database.stat().st_size + live_copy.stat().st_size // 2
    monkeypatch.setattr(backups.shutil, "disk_usage", _disk_holding(database, room))

    with pytest.raises(backups.BackupError, match="no room"):
        backups.take_pre_release_copy(database, "bbb")

    assert [path.name for path in database.parent.glob("atlas.db.pre-*")] == ["atlas.db.pre-aaa"]


def test_a_copy_that_would_fill_the_disk_is_refused(
    live: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / ".atlas" / "atlas.db"
    monkeypatch.setattr(backups, "SPARE_DISK", 0.15)

    def nearly_full(_: Path) -> SimpleNamespace:
        return SimpleNamespace(total=100, used=86, free=14)

    monkeypatch.setattr(backups.shutil, "disk_usage", nearly_full)

    with pytest.raises(backups.BackupError, match="no room"):
        backups.take_pre_release_copy(database, "abc123def456")

    assert list(database.parent.glob("atlas.db.pre-*")) == []


@pytest.fixture
def home(live: sqlite3.Connection, tmp_path: Path) -> Path:
    """A profile's ATLAS_HOME with its files: config, memories, the Rolodex and a secret."""
    home = tmp_path / ".atlas"
    (home / "config.yaml").write_text("timezone: Europe/London\n")
    (home / "memories").mkdir()
    (home / "memories" / "USER.md").write_text("Sam sells to hospitals.\n")
    (home / "rolodex" / "people").mkdir(parents=True)
    (home / "rolodex" / "people" / "lee.md").write_text("# Lee\n")
    (home / "credentials").mkdir()
    (home / "credentials" / "google.json").write_text('{"refresh_token": "secret"}')
    return home


def test_a_daily_backup_restores_whole_into_a_scratch_home(home: Path, tmp_path: Path) -> None:
    backup = backups.take(home, tmp_path / "backups" / "sam", release="abc123def456", profile="sam")
    restored = tmp_path / "scratch"

    checked = backups.restore_into(backup, restored)

    assert notes(restored / "atlas.db") == ["one", "two"]
    assert checked.rows == {"notes": 2}
    assert (restored / "memories" / "USER.md").read_text() == "Sam sells to hospitals.\n"
    assert (restored / "rolodex" / "people" / "lee.md").read_text() == "# Lee\n"
    assert (restored / "config.yaml").read_text() == "timezone: Europe/London\n"
    assert not (restored / "credentials").exists()


def test_a_database_the_profile_swapped_for_a_link_is_never_copied(
    home: Path, tmp_path: Path
) -> None:
    """Root takes the copy; a profile's user, who owns its home, could point its database at
    another profile's, or at the gateway's Accounts store."""
    other = tmp_path / "kim.db"
    with sqlite3.connect(other) as writing:
        writing.execute("CREATE TABLE secrets (body TEXT)")
    writing.close()
    database = home / "atlas.db"
    database.rename(home / "moved.db")
    database.symlink_to(other)

    with pytest.raises(backups.BackupError, match="isn't a regular file"):
        backups.take(home, tmp_path / "backups" / "sam", release="abc123def456", profile="sam")
    with pytest.raises(backups.BackupError, match="isn't a regular file"):
        backups.take_pre_release_copy(database, "abc123def456")

    assert not any((tmp_path / "backups" / "sam").glob("*/atlas.db.gz"))
    assert not list(home.glob("atlas.db.pre-*"))


def test_a_backup_whose_database_was_damaged_does_not_restore(home: Path, tmp_path: Path) -> None:
    backup = backups.take(home, tmp_path / "backups" / "sam", release="abc123def456", profile="sam")
    (backup / "atlas.db.gz").write_bytes(b"not a database")

    with pytest.raises(backups.BackupError):
        backups.restore_into(backup, tmp_path / "scratch")


def test_a_backup_whose_files_were_changed_does_not_restore(home: Path, tmp_path: Path) -> None:
    backup = backups.take(home, tmp_path / "backups" / "sam", release="abc123def456", profile="sam")
    (home / "memories" / "USER.md").write_text("Sam sells to schools.\n")
    with tarfile.open(backup / "files.tar.gz", "w:gz") as files:
        files.add(home / "memories", "memories")

    with pytest.raises(backups.BackupError, match="memories/USER.md"):
        backups.restore_into(backup, tmp_path / "scratch")


def test_pruning_keeps_the_newest_backups_and_clears_unfinished_ones(tmp_path: Path) -> None:
    folder = tmp_path / "backups" / "sam"
    for day in ("20261020T021500Z", "20261021T021500Z", "20261022T021500Z"):
        (folder / day).mkdir(parents=True)
        (folder / day / "manifest.json").write_text("{}")
    (folder / "20261023T021500Z.partial").mkdir()

    backups.prune(folder, keep=2)

    assert sorted(path.name for path in folder.iterdir()) == [
        "20261021T021500Z",
        "20261022T021500Z",
    ]
