"""The profile database: migrations applied once each, in name order, each free to rebuild a table
others refer to, foreign keys enforced, and no transaction open but one a block asked for."""

import json
import sqlite3
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest

from atlas.store.db import connect, migrate, open_database, transaction
from atlas.store.rolodex_page_index import open_index
from tests.waits import HANG_GUARD


def write_migration(folder: Path, name: str, sql: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(sql)


def test_migrate_applies_every_migration_in_name_order(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    write_migration(
        folder, "202610091300_add_deal_stage.sql", "ALTER TABLE trial_deals ADD stage TEXT;"
    )
    write_migration(
        folder, "202610091200_create_trial_deals.sql", "CREATE TABLE trial_deals (id INTEGER);"
    )

    with closing(connect()) as db:
        applied = migrate(db, folder)
        db.execute("INSERT INTO trial_deals (id, stage) VALUES (1, 'won')")

    assert applied == ["202610091200_create_trial_deals.sql", "202610091300_add_deal_stage.sql"]


def test_a_migration_merged_later_with_an_earlier_timestamp_still_runs(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    write_migration(
        folder, "202610091200_create_trial_deals.sql", "CREATE TABLE trial_deals (id INTEGER);"
    )
    with closing(connect()) as db:
        migrate(db, folder)
        write_migration(
            folder, "202610090900_create_contacts.sql", "CREATE TABLE contacts (id INTEGER);"
        )

        applied = migrate(db, folder)
        db.execute("INSERT INTO contacts (id) VALUES (1)")

    assert applied == ["202610090900_create_contacts.sql"]


@pytest.mark.no_database
def test_migrating_twice_changes_nothing_the_second_time(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    write_migration(
        folder,
        "202610091200_seed_jobs.sql",
        "CREATE TABLE jobs (name TEXT); INSERT INTO jobs VALUES ('reply-watch');",
    )
    with closing(open_database()) as db:
        migrate(db, folder)

        applied = migrate(db, folder)
        jobs = db.execute("SELECT name FROM jobs").fetchall()

    assert (applied, jobs) == ([], [("reply-watch",)])


def test_a_failing_migration_is_rolled_back_and_runs_again_next_time(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    write_migration(
        folder, "202610091200_create_trial_deals.sql", "CREATE TABLE trial_deals (id INTEGER);"
    )
    write_migration(folder, "202610091300_broken.sql", "CREATE TABLE notes (id INTEGER); NOPE;")
    with closing(connect()) as db:
        with pytest.raises(sqlite3.OperationalError) as caught:
            migrate(db, folder)
        write_migration(folder, "202610091300_broken.sql", "CREATE TABLE notes (id INTEGER);")

        applied = migrate(db, folder)

    assert caught.value.__notes__ == ["while applying migration 202610091300_broken.sql"]
    assert applied == ["202610091300_broken.sql"]


def test_the_database_enforces_foreign_keys(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    write_migration(
        folder,
        "202610091200_create_accounts.sql",
        "CREATE TABLE accounts (id TEXT PRIMARY KEY);"
        "CREATE TABLE contacts (account_id TEXT NOT NULL REFERENCES accounts (id));",
    )
    with closing(connect()) as db:
        migrate(db, folder)

        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO contacts (account_id) VALUES ('missing')")


ACCOUNTS = (
    "CREATE TABLE accounts (id TEXT PRIMARY KEY, kind TEXT CHECK (kind IN ('a')));"
    "CREATE TABLE contacts (account_id TEXT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE);"
    "INSERT INTO accounts VALUES ('acme', 'a'); INSERT INTO contacts VALUES ('acme');"
)


def test_a_migration_rebuilding_a_table_others_refer_to_keeps_their_rows(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    write_migration(folder, "202610091200_create_accounts.sql", ACCOUNTS)
    write_migration(
        folder,
        "202610091300_accounts_take_b.sql",
        "CREATE TABLE accounts_rebuilt (id TEXT PRIMARY KEY, kind TEXT CHECK (kind IN ('a', 'b')));"
        "INSERT INTO accounts_rebuilt SELECT * FROM accounts; DROP TABLE accounts;"
        "ALTER TABLE accounts_rebuilt RENAME TO accounts;",
    )
    with closing(connect()) as db:
        migrate(db, folder)
        db.execute("INSERT INTO accounts VALUES ('globex', 'b')")

        contacts = db.execute("SELECT account_id FROM contacts").fetchall()
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO contacts (account_id) VALUES ('missing')")

    assert contacts == [("acme",)]


def test_a_migration_that_leaves_a_row_naming_nothing_is_rolled_back(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    write_migration(folder, "202610091200_create_accounts.sql", ACCOUNTS)
    write_migration(folder, "202610091300_drop_accounts.sql", "DELETE FROM accounts;")
    with closing(connect()) as db:
        with pytest.raises(sqlite3.IntegrityError) as caught:
            migrate(db, folder)

        accounts = db.execute("SELECT id FROM accounts").fetchall()

    assert caught.value.__notes__ == ["while applying migration 202610091300_drop_accounts.sql"]
    assert accounts == [("acme",)]


def test_additive_ddl_migrations_skip_full_database_foreign_key_scan(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    write_migration(
        folder,
        "202610091200_seed_existing.sql",
        "CREATE TABLE parents (id TEXT PRIMARY KEY);"
        "CREATE TABLE children (id TEXT PRIMARY KEY, parent_id TEXT REFERENCES parents(id));"
        "INSERT INTO parents VALUES ('p1');",
    )
    with closing(open_database()) as db:
        migrate(db, folder)
        # Plant a pre-existing broken FK in an untouched table to prove additive DDL does not
        # trigger an O(database) full PRAGMA foreign_key_check scan.
        db.execute("PRAGMA foreign_keys=OFF")
        db.execute("INSERT INTO children VALUES ('c1', 'missing')")
        db.execute("PRAGMA foreign_keys=ON")

        write_migration(
            folder,
            "202610091300_add_columns_and_table.sql",
            "ALTER TABLE parents ADD COLUMN label TEXT;\n"
            "CREATE TABLE side_notes (id TEXT PRIMARY KEY, body TEXT);\n"
            "CREATE INDEX idx_side_notes_body ON side_notes(body);\n",
        )
        applied = migrate(db, folder)

        assert applied == ["202610091300_add_columns_and_table.sql"]

        # Adding a REFERENCES column with a bad default still checks the altered table.
        write_migration(
            folder,
            "202610091400_bad_fk_default.sql",
            "ALTER TABLE parents ADD COLUMN ref_id TEXT DEFAULT 'missing'"
            " REFERENCES side_notes(id);",
        )
        with pytest.raises(sqlite3.IntegrityError):
            migrate(db, folder)


@pytest.mark.parametrize(
    "batches",
    [
        [["missing.sql"]],
        [["202610091200_one.sql"], ["202610091200_one.sql"]],
        [["202610091200_one.sql", "202610091400_three.sql"]],
    ],
)
@pytest.mark.no_database
def test_invalid_atomic_batches_are_rejected_before_any_migration(
    tmp_path: Path,
    batches: list[list[str]],
) -> None:
    folder = tmp_path / "migrations"
    for name in ["202610091200_one.sql", "202610091300_two.sql", "202610091400_three.sql"]:
        write_migration(folder, name, "SELECT 1;")
    (folder / "batches.json").write_text(json.dumps(batches))
    with closing(open_database()) as database:
        with pytest.raises(ValueError, match="migration batch"):
            migrate(database, folder)
        assert database.execute("SELECT name FROM applied_migrations").fetchall() == []


def test_a_write_outside_a_transaction_lands_at_once_and_holds_nothing_open() -> None:
    with closing(connect()) as engine, closing(connect()) as worker:
        engine.execute("UPDATE jobs SET every_seconds = every_seconds")

        assert not engine.in_transaction
        worker.execute("BEGIN IMMEDIATE")
        worker.execute("ROLLBACK")


def test_a_block_on_another_thread_is_refused_and_the_open_transaction_lands_alone() -> None:
    with closing(open_database()) as database:
        database.execute("CREATE TABLE said (word TEXT)")
        engine_began, sign_in_inside, engine_committed = (threading.Event() for _ in range(3))
        refused: list[BaseException] = []

        def sign_in() -> None:
            engine_began.wait(HANG_GUARD)
            try:
                with transaction(database):
                    database.execute("INSERT INTO said VALUES ('sign-in')")
                    with transaction(database):
                        database.execute("INSERT INTO said VALUES ('connection')")
                        sign_in_inside.set()
                        engine_committed.wait(HANG_GUARD)
            except Exception as error:  # noqa: BLE001 - the assertion below names what it is
                refused.append(error)
            finally:
                sign_in_inside.set()

        other_thread = threading.Thread(target=sign_in)
        other_thread.start()
        with transaction(database):
            database.execute("INSERT INTO said VALUES ('engine')")
            engine_began.set()
            assert sign_in_inside.wait(HANG_GUARD)
        engine_committed.set()
        other_thread.join(HANG_GUARD)

        assert [(type(error), str(error)) for error in refused] == [
            (RuntimeError, "This connection is in another thread's transaction.")
        ]
        assert database.execute("SELECT word FROM said").fetchall() == [("engine",)]
        assert not database.in_transaction


def test_a_migration_that_reads_before_it_writes_runs_while_the_engine_writes(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "migrations"
    write_migration(
        folder,
        "202610091200_create_trial_counts.sql",
        "CREATE TABLE trial_counts (n INTEGER); INSERT INTO trial_counts VALUES (0);"
        " CREATE TABLE trial_engine_notes (note TEXT);",
    )
    write_migration(
        folder,
        "202610091300_count_after_reading.sql",
        "CREATE TEMP TABLE seen AS SELECT n, engine_writes() AS wrote FROM trial_counts;"
        " UPDATE trial_counts SET n = n + 1; DROP TABLE seen;",
    )
    engine_wrote: list[bool] = []
    with closing(connect()) as deploy, closing(connect()) as engine:
        engine.execute("PRAGMA busy_timeout = 0")

        def engine_writes() -> int:
            try:
                engine.execute("INSERT INTO trial_engine_notes VALUES ('meanwhile')")
            except sqlite3.OperationalError:
                engine_wrote.append(False)
                return 0
            engine_wrote.append(True)
            return 1

        deploy.create_function("engine_writes", 0, engine_writes)

        applied = migrate(deploy, folder)
        counted = deploy.execute("SELECT n FROM trial_counts").fetchall()

    assert applied == [
        "202610091200_create_trial_counts.sql",
        "202610091300_count_after_reading.sql",
    ]
    assert counted == [(1,)]
    assert engine_wrote == [False]


def test_the_copy_tests_take_holds_what_migrating_an_empty_database_builds(
    database_in_memory: sqlite3.Connection,
) -> None:
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as migrated:
        migrated.execute("PRAGMA foreign_keys=ON")
        migrate(migrated)

        assert _contents(database_in_memory) == _contents(migrated)
    assert database_in_memory.execute("PRAGMA foreign_keys").fetchone() == (1,)


@pytest.mark.no_database
def test_open_database_uses_wal_and_normal_synchronous() -> None:
    with closing(open_database()) as database:
        assert database.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert database.execute("PRAGMA synchronous").fetchone() == (1,)
        assert database.execute("PRAGMA foreign_keys").fetchone() == (1,)


@pytest.mark.no_database
def test_rolodex_index_uses_wal_and_normal_synchronous(tmp_path: Path) -> None:
    index_file = tmp_path / "rolodex_index.db"
    with closing(open_index(index_file)) as fresh:
        assert fresh.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert fresh.execute("PRAGMA synchronous").fetchone() == (1,)
    with closing(open_index(index_file)) as reopened:
        assert reopened.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert reopened.execute("PRAGMA synchronous").fetchone() == (1,)


def _contents(database: sqlite3.Connection) -> dict[str, object]:
    first, last = (
        datetime.fromisoformat(at).timestamp()
        for at in database.execute(
            "SELECT min(applied_at), max(applied_at) FROM applied_migrations"
        ).fetchone()
    )

    def kept(value: object) -> object:
        migrating = isinstance(value, int | float) and first - 1 <= value <= last + 1
        return "when migrated" if migrating else value

    objects = database.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name")
    found = objects.fetchall()
    rows = {
        name: sorted(
            (tuple(map(kept, row)) for row in database.execute(f'SELECT * FROM "{name}"')),
            key=repr,
        )
        for kind, name, _ in found
        if kind == "table" and name != "applied_migrations" and not name.startswith("sqlite_")
    }
    applied = sorted(name for (name,) in database.execute("SELECT name FROM applied_migrations"))
    return {"objects": found, "rows": rows, "applied": applied}
