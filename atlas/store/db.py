"""WAL connections, nested transactions and migrations with explicit atomic batches."""

import json
import sqlite3
import threading
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from atlas import paths

MIGRATIONS = Path(__file__).parent / "migrations"
# SQLite's auto_vacuum mode that keeps free pages until `PRAGMA incremental_vacuum` gives them back.
INCREMENTAL_AUTO_VACUUM = 2
# Free pages given back to the disk at a time (4 MB of 4 KB pages): each give-back is one write
# holding the database's lock, kept short so a running engine's writes wait little behind it.
FREE_PAGES_AT_ONCE = 1024
# The thread whose `transaction` block is open on each connection, by the connection's id
# (a sqlite3 connection takes no attributes or weak references).
_transaction_threads: dict[int, int] = {}


def connect() -> sqlite3.Connection:
    """Open the profile's database in WAL mode with every migration applied. OPEN_ITEMS.md and
    CLOSED_ITEMS.md are rendered from the Open items, which a migration may change, so they are
    rendered again after one when there are any."""
    connection = open_database()
    if migrate(connection) and connection.execute("SELECT 1 FROM open_items LIMIT 1").fetchone():
        from atlas.store import open_items_file

        open_items_file.write(connection)
    return connection


def open_database() -> sqlite3.Connection:
    """Open the profile's database as it is, creating it if missing; `connect()` migrates it.

    WAL mode, foreign keys enforced. A write waits up to five seconds for another writer. The
    connection may be opened on one thread and used on another (the API opens it before its event
    loop starts), but only one thread may use it at a time. A transaction is only ever one a
    `transaction` block began: a write outside one lands at once, never in a transaction Python's
    sqlite3 opens by itself and nothing closes, which holds the write lock (2026-10-22).
    """
    path = paths.database()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    # Set only on a database with nothing in it yet, the only one it takes on: on any other it is
    # a write that waits behind another writer's lock and changes nothing (an older database turns
    # it on through `compact`).
    (pages,) = connection.execute("PRAGMA page_count").fetchone()
    if pages == 0:
        connection.execute(f"PRAGMA auto_vacuum={INCREMENTAL_AUTO_VACUUM}")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def leave_wal(connection: sqlite3.Connection) -> bool:
    """Switch the database out of WAL into DELETE journaling, which SQLite does only while no other
    connection, in any process, has it open (an idle one too, as an engine's or worker's is for
    their whole life, and never one a crashed process held); False, still in WAL, while one has.
    Waits for no other connection."""
    (patience,) = connection.execute("PRAGMA busy_timeout").fetchone()
    connection.execute("PRAGMA busy_timeout=0")
    try:
        return connection.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete"
    except sqlite3.OperationalError:
        return False
    finally:
        connection.execute(f"PRAGMA busy_timeout={int(patience)}")


def give_back_free_pages(connection: sqlite3.Connection, *, pages: int) -> bool:
    """Give up to `pages` of the database's free pages back to the disk, in one short write;
    whether free pages are left. Only a database kept with incremental auto-vacuum (one created
    since it was the default, or one `compact` rebuilt) gives any back; another keeps its free
    pages for later writes (docs/adr/2026-11-05-atlas-own-finished-work-goes-after-30-days.md)."""
    (mode,) = connection.execute("PRAGMA auto_vacuum").fetchone()
    if mode != INCREMENTAL_AUTO_VACUUM:
        return False
    # Each row the pragma steps through frees one page, so every row is read.
    connection.execute(f"PRAGMA incremental_vacuum({int(pages)})").fetchall()
    (left,) = connection.execute("PRAGMA freelist_count").fetchone()
    return bool(left)


@contextmanager
def transaction(connection: sqlite3.Connection) -> Generator[None]:
    """Make the block's writes land together, or not at all if it raises.

    The outermost block takes the write lock at once (BEGIN IMMEDIATE), so it waits for another
    writer instead of failing midway. Blocks nest: an inner block that raises undoes only its own
    writes. Never await inside one: the connection is shared by everything on the event loop.
    A block on a thread other than the one whose block is open is refused before it writes: it
    would join that transaction and end when it does (`open_database`, 2026-11-18).
    """
    thread = threading.get_ident()
    if connection.in_transaction:
        if _transaction_threads.get(id(connection), thread) != thread:
            raise RuntimeError("This connection is in another thread's transaction.")
        with _savepoint(connection):
            yield
        return
    connection.execute("BEGIN IMMEDIATE")
    _transaction_threads[id(connection)] = thread
    try:
        yield
    except BaseException:
        del _transaction_threads[id(connection)]
        connection.execute("ROLLBACK")
        raise
    del _transaction_threads[id(connection)]
    connection.execute("COMMIT")


@contextmanager
def _savepoint(connection: sqlite3.Connection) -> Generator[None]:
    connection.execute("SAVEPOINT nested")
    try:
        yield
    except BaseException:
        connection.execute("ROLLBACK TO nested")
        connection.execute("RELEASE nested")
        raise
    connection.execute("RELEASE nested")


def migrate(connection: sqlite3.Connection, folder: Path = MIGRATIONS) -> list[str]:
    """Apply unapplied migrations in name order, with declared batches in one transaction.

    Applied names, not order, decide what runs, so a migration merged later with an earlier
    timestamp still runs (CODING_STANDARDS.md). Returns the names applied, empty when the database
    is up to date. A migration that fails is rolled back, unrecorded, and its error carries a note
    naming its files; earlier transactions stay applied. `batches.json` may group adjacent files
    atomically, including their applied-name records, so a failed batch leaves none applied.
    Missing, overlapping or interleaved batch members are rejected before any migration runs.

    Transactions run with foreign keys off, so they may rebuild a table others refer to
    (SQLite changes a CHECK only by rebuilding) without cascading away their rows. Before commit,
    every row must still name a row that exists, or the transaction fails (IntegrityError).
    """
    connection.execute(
        "CREATE TABLE IF NOT EXISTS applied_migrations (name TEXT PRIMARY KEY, applied_at TEXT)"
    )
    applied = {name for (name,) in connection.execute("SELECT name FROM applied_migrations")}
    migration_files = tuple(folder.glob("*.sql"))
    pending = sorted(path for path in migration_files if path.name not in applied)
    groups = _migration_groups(folder, pending, migration_files)
    (enforced,) = connection.execute("PRAGMA foreign_keys").fetchone()
    # The pragma is a no-op inside a transaction, so it is set around each one.
    connection.execute("PRAGMA foreign_keys=OFF")
    try:
        for group in groups:
            _apply(connection, group)
    finally:
        connection.execute(f"PRAGMA foreign_keys={'ON' if enforced else 'OFF'}")
    return [migration.name for migration in pending]


def _migration_groups(
    folder: Path, pending: list[Path], migration_files: tuple[Path, ...]
) -> list[list[Path]]:
    manifest = folder / "batches.json"
    if not manifest.exists():
        return [[migration] for migration in pending]
    batches = cast(list[list[str]], json.loads(manifest.read_text()))
    available = sorted(path.name for path in migration_files)
    assigned: set[str] = set()
    grouped: dict[str, list[Path]] = {}
    for batch in batches:
        if not batch or len(set(batch)) != len(batch) or assigned.intersection(batch):
            raise ValueError("migration batch members must be unique")
        if not set(batch).issubset(available):
            raise ValueError("migration batch names a missing file")
        positions = sorted(available.index(name) for name in batch)
        if positions != list(range(positions[0], positions[-1] + 1)):
            raise ValueError("migration batch members must be adjacent in name order")
        assigned.update(batch)
        members = [migration for migration in pending if migration.name in batch]
        grouped.update((migration.name, members) for migration in members)
    groups: list[list[Path]] = []
    included: set[str] = set()
    for migration in pending:
        if migration.name not in included:
            group = grouped.get(migration.name, [migration])
            groups.append(group)
            included.update(member.name for member in group)
    return groups


def _apply(connection: sqlite3.Connection, migrations: list[Path]) -> None:
    now = datetime.now(UTC).isoformat()  # noqa: TID251 - written before the clock rule
    try:
        # One executescript keeps a batch atomic; further calls would commit it implicitly. It
        # takes the write lock before its first read: a deploy migrates while the profile's engine
        # runs, and a transaction that read before the engine wrote can't write after it
        # ("database is locked", 2026-11-16), where the engine's write waits for this one.
        script = "\n".join(
            f"{migration.read_text()}\n"
            f"INSERT INTO applied_migrations VALUES ('{migration.name}', '{now}');"
            for migration in migrations
        )
        connection.executescript(f"BEGIN IMMEDIATE;\n{script}")
        if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")
        connection.commit()
    except sqlite3.Error as error:
        connection.rollback()
        names = ", ".join(migration.name for migration in migrations)
        label = "migration" if len(migrations) == 1 else "migration batch"
        error.add_note(f"while applying {label} {names}")
        raise
