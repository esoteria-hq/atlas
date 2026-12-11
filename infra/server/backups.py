"""Copies of a profile's data the server can put back, made by root: the pre-release copy a deploy
takes of each database before migrating it, the daily backups of a profile's database and files
while it runs, and the backup `profilectl reset` takes of a stopped profile before wiping it, in a
folder of its own (`RESETS`), which also carries the files a reset for the next tester deletes
(`reset_files`)
(docs/adr/2026-10-25-a-deploy-copies-each-database-before-migrating.md).

Every database copy goes through SQLite's backup API, never a file copy: a live database in WAL
mode keeps recent writes in its `-wal` file, and a file copied mid-write is torn. Each copy is
checked whole (`PRAGMA integrity_check`) before it takes its name, so a copy that exists is
complete. Root's SQLite gives the `-wal` and `-shm` files it makes the database's owner.
"""

import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import tarfile
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from atlas import paths
from atlas.server_disk import DISK_FULL
from atlas.units import MIB

# The copy this deploy takes and the newest one before it, the live release's: should this deploy
# fail, its databases go back to theirs and the live release runs on, still able to roll back.
KEEP_PRE_RELEASE = 2
# A copy never leaves less than this share of the disk free: what is left past where the disk
# counts as full.
SPARE_DISK = 1 - DISK_FULL
PRE_RELEASE = ".pre-"
MANIFEST = "manifest.json"
# The folder in a profile's backups that `profilectl reset` backs it up into: the daily round never
# prunes it, so a reset's backup never pushes out a day's, and it goes with the profile's other
# backups when the profile is deleted.
RESETS = "resets"
# The files SQLite keeps beside a database in WAL mode.
SIDE_FILES = ("-wal", "-shm")


class BackupError(Exception):
    """A copy couldn't be taken, checked or put back; the message says which and why."""


def online_copy(source: Path, target: Path, *, journal_mode: str = "DELETE") -> None:
    """`target` becomes a consistent copy of the SQLite database `source`, which may be in use,
    in `journal_mode` (one file for DELETE). Raises BackupError if the copy isn't sound, or if
    `source` or a file beside it isn't a regular file (root copies what a profile's user owns,
    and must never follow a link it made to another's database); `target` is then left as it
    was."""
    held = _open_regular(source)
    try:
        ensure_room(target.parent, os.fstat(held).st_size)
        partial = target.with_name(target.name + ".partial")
        _remove_database(partial)
        reading = sqlite3.connect(f"file:{source}?mode=rw", uri=True, timeout=30)
        try:
            writing = sqlite3.connect(partial, isolation_level=None)
            try:
                reading.backup(writing)
                writing.execute(f"PRAGMA journal_mode={journal_mode}")
                problems = integrity(writing)
            finally:
                writing.close()
        finally:
            reading.close()
        if not _same_file(source, held):
            _remove_database(partial)
            raise BackupError(f"{source} was replaced while it was copied")
    finally:
        os.close(held)
    if problems != "ok":
        _remove_database(partial)
        raise BackupError(f"the copy of {source} isn't sound: {problems}")
    _fsync(partial)
    os.replace(partial, target)
    _fsync(target.parent)


def _open_regular(database: Path) -> int:
    """`database` opened without following a link, refused unless it and the files SQLite keeps
    beside it are regular files."""
    try:
        held = os.open(database, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise BackupError(f"{database} doesn't exist") from None
    except OSError:
        raise BackupError(f"{database} isn't a regular file") from None
    sides = [database.with_name(database.name + suffix) for suffix in (*SIDE_FILES, "-journal")]
    if not stat.S_ISREG(os.fstat(held).st_mode) or any(
        side.is_symlink() or (side.exists() and not side.is_file()) for side in sides
    ):
        os.close(held)
        raise BackupError(f"{database} isn't a regular file")
    return held


def _same_file(path: Path, held: int) -> bool:
    try:
        now = os.lstat(path)
    except FileNotFoundError:
        return False
    was = os.fstat(held)
    return (now.st_dev, now.st_ino) == (was.st_dev, was.st_ino)


def integrity(connection: sqlite3.Connection) -> str:
    """ "ok", or SQLite's list of what's wrong with the database."""
    found = [row for (row,) in connection.execute("PRAGMA integrity_check")]
    return "; ".join(found)


def pre_release_copy(database: Path, release: str) -> Path:
    """Where a deploy of `release` keeps a snapshot of `database` before migrating."""
    return database.with_name(f"{database.name}{PRE_RELEASE}{release}")


def take_pre_release_copy(database: Path, release: str) -> Path:
    """`database` copied, as it is now, beside itself for `release`, owned as it is. It and the
    newest copy before it, the live release's, are kept (KEEP_PRE_RELEASE): a failed deploy puts
    its databases back from this one, and `rollback --restore-databases` from the live release
    still has its own. Older copies (and any a cut-short deploy left unfinished) go after it is
    taken, or before when they are what leaves no room for it; the live release's copy never goes
    to make room, so a copy then refused leaves the live database as it was, since nothing
    migrates without one."""
    copy = pre_release_copy(database, release)
    earlier = [path for path in pre_release_copies(database) if path != copy]
    older = earlier[KEEP_PRE_RELEASE - 1 :]
    older += database.parent.glob(f"{database.name}{PRE_RELEASE}*.partial")
    needed = database.stat().st_size
    freed = sum(path.stat().st_size for path in older)
    if not has_room(database.parent, needed) and has_room(database.parent, needed - freed):
        _remove_all(older)
    online_copy(database, copy)
    _own_like(copy, database)
    _remove_all(older)
    return copy


def _remove_all(copies: list[Path]) -> None:
    for old in copies:
        _remove_database(old)


def pre_release_copies(database: Path) -> list[Path]:
    """`database`'s pre-release copies, newest first."""
    found = database.parent.glob(f"{database.name}{PRE_RELEASE}*")
    copies = [path for path in found if not path.name.endswith((".partial", *SIDE_FILES))]
    return sorted(copies, key=lambda path: path.stat().st_mtime, reverse=True)


def restore_database(copy: Path, database: Path) -> None:
    """`database` replaced by `copy`, in WAL mode and owned as it was. Whatever uses `database`
    must be stopped first: a writer still holding it would write into the file replaced."""
    staged = database.with_name(database.name + ".restoring")
    online_copy(copy, staged, journal_mode="WAL")
    # The copy's WAL was checkpointed on close; a `-wal` left beside it is empty or gone.
    _remove_database(staged, keep_main=True)
    if database.exists():
        _own_like(staged, database)
    # The old database's WAL would be replayed onto the copy: it goes first.
    _remove_database(database, keep_main=True)
    os.replace(staged, database)
    _fsync(database.parent)


@dataclass(frozen=True)
class Restored:
    """What a restore put down and checked: each table's rows, and the files by name."""

    rows: dict[str, int]
    files: list[str]


def take(home: Path, folder: Path, *, release: str, profile: str, for_reset: bool = False) -> Path:
    """A backup of the profile named `profile` whose ATLAS_HOME is `home`, in a new folder in
    `folder` named by the time (UTC), with `-2`, `-3`… after it when one of that second exists:
    its database (`atlas.db.gz`, checked whole), its files (`files.tar.gz`: `kept_files`, and
    `for_reset` the `reset_files` too) and `manifest.json` (the profile, each table's rows, each
    file's SHA-256, and what it carries, `carried`). The folder takes its name only once
    complete. Credentials stay out: a backup may leave the server."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    partial = folder / f"{stamp}.partial"
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(mode=0o700)
    carried = [*kept_files(home), *(reset_files(home) if for_reset else ())]
    try:
        _take_into(partial, home, carried, release=release, profile=profile, stamp=stamp)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    target, again = folder / stamp, 1
    while target.exists():
        again += 1
        target = folder / f"{stamp}-{again}"
    partial.rename(target)
    _fsync(folder)
    return target


def _take_into(
    partial: Path, home: Path, carried: list[Path], *, release: str, profile: str, stamp: str
) -> None:
    copy = partial / "atlas.db"
    online_copy(paths.database(home), copy)
    with closing(sqlite3.connect(copy)) as reading:
        rows = row_counts(reading)
    database_sha256 = _sha256(copy)
    with copy.open("rb") as raw, gzip.open(partial / "atlas.db.gz", "wb") as packed:
        shutil.copyfileobj(raw, packed)
    copy.unlink()
    with tarfile.open(partial / "files.tar.gz", "w:gz") as files:
        for kept in carried:
            if kept.exists():
                files.add(kept, kept.relative_to(home).as_posix())
    manifest = {
        "profile": profile,
        "release": release,
        "taken_at": stamp,
        "database": {"sha256": database_sha256, "rows": rows},
        "files": _packed_files(partial / "files.tar.gz"),
        "carries": [each.relative_to(home).as_posix() for each in carried],
    }
    (partial / MANIFEST).write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    for written in partial.iterdir():
        _fsync(written)


def restore_into(backup: Path, target: Path) -> Restored:
    """`backup` put down in `target`, a new folder shaped as an ATLAS_HOME, and checked against
    its manifest: the database whole, with each table's rows, and each file. Raises BackupError
    on any difference; `target` then holds what was put down, for a look."""
    try:
        manifest = json.loads((backup / MANIFEST).read_text())
    except (OSError, ValueError) as unreadable:
        raise BackupError(f"{backup} has no readable manifest: {unreadable}") from unreadable
    target.mkdir(mode=0o700, parents=True)
    database = paths.database(target)
    try:
        with gzip.open(backup / "atlas.db.gz", "rb") as packed, database.open("wb") as raw:
            shutil.copyfileobj(packed, raw)
    except (OSError, EOFError) as damaged:
        raise BackupError(f"{backup}'s database can't be unpacked: {damaged}") from damaged
    if _sha256(database) != manifest["database"]["sha256"]:
        raise BackupError(f"{backup}'s database isn't the one it was taken with")
    with closing(sqlite3.connect(database)) as reading:
        problems, rows = integrity(reading), row_counts(reading)
    if problems != "ok":
        raise BackupError(f"{backup}'s database isn't sound: {problems}")
    if rows != manifest["database"]["rows"]:
        raise BackupError(f"{backup}'s tables hold {rows}, not {manifest['database']['rows']}")
    try:
        with tarfile.open(backup / "files.tar.gz", "r:gz") as files:
            files.extractall(target, filter="data")
    except (OSError, EOFError, tarfile.TarError) as damaged:
        raise BackupError(f"{backup}'s files can't be unpacked: {damaged}") from damaged
    put_down = {
        path.relative_to(target).as_posix(): _sha256(path)
        for path in target.rglob("*")
        if path.is_file() and not path.is_symlink() and path != database
    }
    expected = cast(dict[str, str], manifest["files"])
    if differ := sorted(set(put_down.items()) ^ set(expected.items())):
        names = sorted({name for name, _ in differ})
        raise BackupError(f"{backup}'s files differ from its manifest: {', '.join(names)}")
    return Restored(rows=rows, files=sorted(put_down))


def carried(backup: Path, home: Path) -> list[Path]:
    """The files and folders in `home` that `backup` was taken to carry, whether or not each
    existed then (`kept_files`, and a reset's `reset_files` too): what putting it back replaces,
    so nothing made after it stays beside its older database. A backup taken before manifests
    named them carries `kept_files`."""
    try:
        manifest = json.loads((backup / MANIFEST).read_text())
    except (OSError, ValueError) as unreadable:
        raise BackupError(f"{backup} has no readable manifest: {unreadable}") from unreadable
    if "carries" not in manifest:
        return kept_files(home)
    return [home / each for each in manifest["carries"]]


def profile_of(backup: Path) -> str:
    """The profile `backup` was taken of: its manifest's, or for one taken before manifests named
    it, the folder it was kept in (`/var/backups/atlas/profiles/<name>/<time>`)."""
    try:
        manifest = json.loads((backup / MANIFEST).read_text())
    except (OSError, ValueError) as unreadable:
        raise BackupError(f"{backup} has no readable manifest: {unreadable}") from unreadable
    return str(manifest.get("profile") or backup.resolve().parent.name)


def prune(folder: Path, *, keep: int) -> list[Path]:
    """The backups in `folder` past the newest `keep` removed, and any left unfinished; returns
    what went."""
    if not folder.is_dir():
        return []
    unfinished = [path for path in folder.iterdir() if path.name.endswith(".partial")]
    complete = sorted(path for path in folder.iterdir() if (path / MANIFEST).is_file())
    gone = unfinished + complete[: max(len(complete) - keep, 0)]
    for path in gone:
        shutil.rmtree(path)
    return gone


def newest(folder: Path) -> Path | None:
    """The newest complete backup in `folder`, if any."""
    complete = sorted(path for path in folder.glob("*") if (path / MANIFEST).is_file())
    return complete[-1] if complete else None


def row_counts(connection: sqlite3.Connection) -> dict[str, int]:
    """Each ordinary table's rows (virtual tables' are their shadow tables')."""
    tables = connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
        "AND sql NOT LIKE 'CREATE VIRTUAL TABLE%' ORDER BY name"
    ).fetchall()
    return {
        name: connection.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
        for (name,) in tables
    }


def release() -> str:
    """The live release's commit, 12 characters, as a backup's manifest names it."""
    stamp = paths.release_file()
    return stamp.read_text().strip()[:12] if stamp.is_file() else "unknown"


def kept_files(home: Path) -> list[Path]:
    """What a backup carries besides the database: who the user is and what Atlas knows."""
    return [
        paths.config_file(home),
        paths.memories_dir(home),
        paths.rolodex_dir(home),
    ]


def reset_files(home: Path) -> list[Path]:
    """What a reset's backup carries besides `kept_files`, and a daily one leaves out: the files a
    reset for the next tester deletes with the sessions they belong to (the files Atlas made,
    those sent in chats and the results chats saved), so putting the backup back brings back
    their bytes with their rows."""
    return [paths.published_dir(home), paths.message_files_dir(home), paths.saved_dir(home)]


def size_of(carried: list[Path]) -> int:
    """The bytes of every file in `carried`, folders' included."""
    return sum(
        each.stat().st_size
        for path in carried
        for each in ([path] if path.is_file() else path.rglob("*"))
        if each.is_file() and not each.is_symlink()
    )


def _packed_files(archive: Path) -> dict[str, str]:
    packed: dict[str, str] = {}
    with tarfile.open(archive, "r:gz") as files:
        for member in files:
            if member.isfile() and (body := files.extractfile(member)) is not None:
                packed[member.name] = hashlib.sha256(body.read()).hexdigest()
    return packed


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as body:
        for chunk in iter(lambda: body.read(MIB), b""):
            digest.update(chunk)
    return digest.hexdigest()


def has_room(folder: Path, needed: int) -> bool:
    """Whether `needed` bytes fit in `folder` with SPARE_DISK of the disk left free."""
    usage = shutil.disk_usage(folder)
    return usage.free - needed >= usage.total * SPARE_DISK


def ensure_room(folder: Path, needed: int) -> None:
    """Raises BackupError unless `needed` bytes fit in `folder` with SPARE_DISK left free."""
    if not has_room(folder, needed):
        usage = shutil.disk_usage(folder)
        raise BackupError(
            f"no room for {needed // 2**20} MiB in {folder}: {usage.free // 2**20} MiB free, and "
            f"{SPARE_DISK:.0%} of the disk stays free"
        )


def _remove_database(path: Path, *, keep_main: bool = False) -> None:
    for suffix in (*SIDE_FILES, "-journal", *(() if keep_main else ("",))):
        path.with_name(path.name + suffix).unlink(missing_ok=True)


def _own_like(path: Path, model: Path) -> None:
    held = model.stat()
    os.chmod(path, held.st_mode & 0o777)
    if os.geteuid() == 0:
        os.chown(path, held.st_uid, held.st_gid)


def _fsync(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
