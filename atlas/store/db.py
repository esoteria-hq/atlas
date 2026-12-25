"""WAL connections, nested transactions and migrations with explicit atomic batches."""

import asyncio
import json
import logging
import re
import sqlite3
import threading
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from atlas import paths

logger = logging.getLogger(__name__)

MIGRATIONS = Path(__file__).parent / "migrations"
# SQLite's auto_vacuum mode that keeps free pages until `PRAGMA incremental_vacuum` gives them back.
INCREMENTAL_AUTO_VACUUM = 2
FREE_PAGES_AT_ONCE = 1024
# Cap WAL retention after checkpoints so large deletes/vacuums don't leave a bloated -wal file.
JOURNAL_SIZE_LIMIT = 64 * 1024 * 1024
# By connection id: a sqlite3 connection takes no attributes or weak references.
_transaction_threads: dict[int, int] = {}
_write_lock = threading.Lock()
_write_listeners: dict[Path | int, list[Callable[[], None]]] = {}


class _WatchedConnection(sqlite3.Connection):
    """A SQLite connection that notifies subscribers when an auto-commit write changes rows."""

    atlas_db_path: Path | None = None

    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        if self.in_transaction or self.atlas_db_path is None:
            return super().execute(sql, parameters)
        before = self.total_changes
        cursor = super().execute(sql, parameters)
        if self.total_changes != before:
            _notify_key(self.atlas_db_path)
        return cursor

    def executemany(self, sql: str, seq_of_parameters: Any, /) -> sqlite3.Cursor:
        if self.in_transaction or self.atlas_db_path is None:
            return super().executemany(sql, seq_of_parameters)
        before = self.total_changes
        cursor = super().executemany(sql, seq_of_parameters)
        if self.total_changes != before:
            _notify_key(self.atlas_db_path)
        return cursor

    def executescript(self, sql_script: str, /) -> sqlite3.Cursor:
        if self.in_transaction or self.atlas_db_path is None:
            return super().executescript(sql_script)
        before = self.total_changes
        cursor = super().executescript(sql_script)
        if self.total_changes != before:
            _notify_key(self.atlas_db_path)
        return cursor


def _watch_key(connection: sqlite3.Connection) -> Path | int:
    if isinstance(connection, _WatchedConnection) and connection.atlas_db_path is not None:
        return connection.atlas_db_path
    return id(connection)


def _notify_key(key: Path | int) -> None:
    with _write_lock:
        listeners = list(_write_listeners.get(key, ()))
    for listener in listeners:
        try:
            listener()
        except Exception:
            logger.exception("a database write listener failed")


def subscribe(connection: sqlite3.Connection, listener: Callable[[], None]) -> Callable[[], None]:
    """Call `listener` whenever any connection in this process commits a row change to
    `connection`'s database. Returns a callable that unsubscribes it."""
    key = _watch_key(connection)
    with _write_lock:
        _write_listeners.setdefault(key, []).append(listener)

    def unsubscribe() -> None:
        with _write_lock:
            current = _write_listeners.get(key)
            if not current:
                return
            try:
                current.remove(listener)
            except ValueError:
                return
            if not current:
                del _write_listeners[key]

    return unsubscribe


def change_stamp(connection: sqlite3.Connection) -> tuple[int, int]:
    """Monotonic change pair `(total_changes, data_version)` covering both this connection's
    writes and commits made by other connections or processes."""
    return (
        connection.total_changes,
        int(connection.execute("PRAGMA data_version").fetchone()[0]),
    )


def connect() -> sqlite3.Connection:
    """Open the profile's database in WAL mode with every migration applied."""
    connection = open_database()
    if migrate(connection) and connection.execute("SELECT 1 FROM open_items LIMIT 1").fetchone():
        from atlas.store import open_items_file

        open_items_file.write(connection)
    return connection


def open_database() -> sqlite3.Connection:
    """Open the profile's database as it is, creating it if missing; `connect()` migrates it. One
    thread at a time may use it, from any thread; a write outside a `transaction` block lands at
    once."""
    return open_at(paths.database())


def open_at(path: Path) -> sqlite3.Connection:
    """Open a SQLite file at `path` with WAL mode, bounded WAL size, incremental auto-vacuum on
    fresh files, and foreign keys enforced."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Else Python's sqlite3 opens transactions itself that nothing closes, holding the write lock.
    connection = sqlite3.connect(
        path, check_same_thread=False, isolation_level=None, factory=_WatchedConnection
    )
    connection.atlas_db_path = path.resolve()
    # SQLite takes auto_vacuum only on a database with nothing in it yet.
    (pages,) = connection.execute("PRAGMA page_count").fetchone()
    if pages == 0:
        connection.execute(f"PRAGMA auto_vacuum={INCREMENTAL_AUTO_VACUUM}")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute(f"PRAGMA journal_size_limit={JOURNAL_SIZE_LIMIT}")
    connection.execute("PRAGMA synchronous=NORMAL")
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def database_path(connection: sqlite3.Connection) -> Path | None:
    """Filesystem path of `connection`'s main database, or None for in-memory connections."""
    if isinstance(connection, _WatchedConnection) and connection.atlas_db_path is not None:
        return connection.atlas_db_path
    for _seq, name, filename in connection.execute("PRAGMA database_list").fetchall():
        if name == "main" and filename and filename != ":memory:":
            return Path(filename)
    return None


async def run_off_loop[T](
    connection: sqlite3.Connection,
    work: Callable[[sqlite3.Connection], T],
    *,
    read_only: bool = False,
) -> T:
    """Run synchronous SQLite work on a worker thread with a dedicated connection when `connection`
    is file-backed and outside a transaction; fall back to `connection` directly for `:memory:` or
    open transactions."""
    if connection.in_transaction:
        return work(connection)
    path = database_path(connection)
    if path is None:
        return work(connection)

    def _run() -> T:
        with closing(open_at(path)) as dedicated:
            if read_only:
                dedicated.execute("PRAGMA query_only=ON")
            return work(dedicated)

    return await asyncio.to_thread(_run)


def open_readonly(path: Path, *, immutable: bool = False) -> sqlite3.Connection:
    """Open an existing SQLite file read-only without running migrations (for backup checks)."""
    suffix = "?mode=ro&immutable=1" if immutable else "?mode=ro"
    return sqlite3.connect(path.resolve().as_uri() + suffix, uri=True)


def backup_database(source: Path, destination: Path) -> None:
    """Take a consistent online SQLite snapshot of `source` into `destination`."""
    from contextlib import closing

    with (
        closing(sqlite3.connect(str(source), timeout=10.0)) as src,
        closing(sqlite3.connect(str(destination))) as dst,
    ):
        src.backup(dst)


def leave_wal(connection: sqlite3.Connection) -> bool:
    """Switch the database out of WAL into DELETE journaling, which SQLite does only while no other
    connection, in any process, has it open; False, still in WAL, while one has. Waits for no other
    connection."""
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
    whether free pages are left. Only a database kept with incremental auto-vacuum gives any back
    (docs/adr/2026-11-05-atlas-own-finished-work-goes-after-30-days.md)."""
    (mode,) = connection.execute("PRAGMA auto_vacuum").fetchone()
    if mode != INCREMENTAL_AUTO_VACUUM:
        return False
    (before,) = connection.execute("PRAGMA freelist_count").fetchone()
    if not before:
        return False
    # Each row the pragma steps through frees one page, so every row is read.
    connection.execute(f"PRAGMA incremental_vacuum({int(pages)})").fetchall()
    (left,) = connection.execute("PRAGMA freelist_count").fetchone()
    if not left:
        with suppress(sqlite3.OperationalError):
            connection.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchall()
    return bool(left)


@contextmanager
def transaction(connection: sqlite3.Connection) -> Generator[None]:
    """Make the block's writes land together, or not at all if it raises. Blocks nest: an inner
    block that raises undoes only its own writes. Never await inside one; a block on a thread other
    than the one whose block is open is refused before it writes."""
    thread = threading.get_ident()
    if connection.in_transaction:
        if _transaction_threads.get(id(connection), thread) != thread:
            raise RuntimeError("This connection is in another thread's transaction.")
        with _savepoint(connection):
            yield
        return
    before = connection.total_changes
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
    if connection.total_changes != before:
        _notify_key(_watch_key(connection))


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
    timestamp still runs. Returns the names applied, empty when the database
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
    if pending:
        while give_back_free_pages(connection, pages=FREE_PAGES_AT_ONCE):
            pass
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


_SQL_COMMENTS_AND_STRINGS = re.compile(
    r"--[^\n]*|/\*[\s\S]*?\*/|'(?:''|[^'])*'",
)
_ADDITIVE_CREATE = re.compile(
    r"^CREATE\s+(?:(?:TEMP|TEMPORARY)\s+)?(?:UNIQUE\s+)?(?:TABLE|INDEX|VIEW)\b",
    re.IGNORECASE,
)
_CREATE_TABLE_AS = re.compile(r"\bAS\s+SELECT\b", re.IGNORECASE)
_ALTER_ADD_COLUMN = re.compile(
    r'^ALTER\s+TABLE\s+(?:"([^"]+)"|`([^`]+)`|\[([^\]]+)\]|([A-Za-z_][A-Za-z0-9_]*))\s+ADD\b',
    re.IGNORECASE,
)
_REFERENCES_KW = re.compile(r"\bREFERENCES\b", re.IGNORECASE)


def _additive_ddl_fk_tables(sql: str) -> list[str] | None:
    """Return specific tables needing `PRAGMA foreign_key_check(table)` when `sql` contains only
    additive DDL (`CREATE TABLE/INDEX/VIEW` without `AS SELECT`, or `ALTER TABLE ... ADD`), or
    `None` when a full-database `PRAGMA foreign_key_check` is required."""
    stripped = _SQL_COMMENTS_AND_STRINGS.sub(
        lambda m: "''" if m.group(0).startswith("'") else " ", sql
    )
    tables: list[str] = []
    for raw in stripped.split(";"):
        stmt = raw.strip()
        if not stmt:
            continue
        if _ADDITIVE_CREATE.match(stmt):
            if _CREATE_TABLE_AS.search(stmt):
                return None
            continue
        alter = _ALTER_ADD_COLUMN.match(stmt)
        if alter:
            table = next(name for name in alter.groups() if name is not None)
            if _REFERENCES_KW.search(stmt) and table not in tables:
                tables.append(table)
            continue
        return None
    return tables


def _apply(connection: sqlite3.Connection, migrations: list[Path]) -> None:
    now = datetime.now(UTC).isoformat()  # noqa: TID251 - stamps an applied migration, nothing compares it
    try:
        texts = [migration.read_text(encoding="utf-8") for migration in migrations]
        fk_tables = _additive_ddl_fk_tables("\n;\n".join(texts))
        # One executescript keeps a batch atomic; further calls would commit it implicitly.
        # It takes the write lock first: SQLite can't turn a read into a write after another writer.
        script = "\n".join(
            f"{text}\nINSERT INTO applied_migrations VALUES ('{migration.name}', '{now}');"
            for migration, text in zip(migrations, texts, strict=True)
        )
        connection.executescript(f"BEGIN IMMEDIATE;\n{script}")
        if fk_tables is None:
            if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")
        else:
            for table in fk_tables:
                quoted = table.replace('"', '""')
                if (
                    connection.execute(f'PRAGMA foreign_key_check("{quoted}")').fetchone()
                    is not None
                ):
                    raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")
        connection.commit()
    except sqlite3.Error as error:
        connection.rollback()
        names = ", ".join(migration.name for migration in migrations)
        label = "migration" if len(migrations) == 1 else "migration batch"
        error.add_note(f"while applying {label} {names}")
        raise
