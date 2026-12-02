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
from tests.waits import HANG_GUARD


def write_migration(folder: Path, name: str, sql: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(sql)


def test_previous_release_can_still_read_routine_findings_after_upgrade() -> None:
    with closing(connect()) as database:
        assert (
            database.execute(
                "SELECT task_id,session_id,heading,words,notify,found_at,told_at "
                "FROM routine_findings"
            ).fetchall()
            == []
        )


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
    with closing(open_database()) as db:  # without the real migrations, which make jobs too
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
    # Each migration is its own transaction: the one before the failure stayed applied, and the
    # failed one left nothing behind (its retry creates `notes` again).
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


@pytest.mark.parametrize("prior", ["wiki", "cloud", "rolodex"])
def test_usage_upgrade_keeps_categories_from_either_preceding_branch(
    tmp_path: Path, prior: str
) -> None:
    from atlas.store.db import MIGRATIONS
    from atlas.store.usage import Task, Usage, model_calls, record_usage

    previous = tmp_path / "previous"
    previous.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        # A preceding branch stopped before the request-scope rebuild, so held nothing after it.
        if migration.name == "202610101459_preserve_usage_categories.sql" or (
            migration.name >= "202610110003_usage_for_request_scope.sql"
        ):
            continue
        if prior == "cloud" and (
            "llm_wiki" in migration.name or "rolodex_reading_usage" in migration.name
        ):
            continue
        (previous / migration.name).write_text(migration.read_text())
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as database:
        migrate(database, previous)
        categories: dict[str, Task] = {"wiki": "llm_wiki", "cloud": "vision", "rolodex": "rolodex"}
        category = categories[prior]
        session_id = None if prior == "rolodex" else "legacy"
        # Written as that branch's code wrote it: today's has columns its database lacked.
        database.execute(
            "INSERT INTO usage (session_id, task, model, input_tokens, cached_tokens,"
            " cache_write_tokens, output_tokens, reasoning_tokens, cost_usd, created_at)"
            " VALUES (?, ?, 'gpt-6-luna', 0, 0, 0, 0, 0, 0.125, 1)",
            (session_id, category),
        )
        migrate(database)
        assert database.execute(
            "SELECT task,cost_usd FROM usage WHERE session_id IS ?", (session_id,)
        ).fetchall() == [(category, 0.125)]
        for task in ("llm_wiki", "vision", "request_scope"):
            record_usage(
                database, "legacy", task=task, model="gpt-6-luna", usage=Usage(cost_usd=0.25), now=2
            )
        assert len(model_calls(database, "legacy")) == (3 if prior == "rolodex" else 4)
        assert migrate(database) == []


@pytest.mark.no_database
def test_removing_dollar_limits_preserves_existing_tasks_steps_and_costs(tmp_path: Path) -> None:
    from atlas.store import allowances, tasks
    from atlas.store.db import MIGRATIONS
    from atlas.store.sessions import Message, add_message, create_session

    retired = "202610112359_remove_task_spending_limit.sql"
    # A later rebuild of the tasks table copies its columns in order, so on any real profile it
    # ran after the limit was gone: the old profile lacks it too, and it runs after the removal.
    rebuilds = sorted(
        source.name
        for source in MIGRATIONS.glob("*.sql")
        if source.name > retired and "CREATE TABLE tasks_rebuilt" in source.read_text()
    )
    # So does a column added to the table after the last rebuild, which a rebuild never copies,
    # and every migration after it, which may read it.
    later = sorted(source.name for source in MIGRATIONS.glob("*.sql") if source.name > rebuilds[-1])
    added = [
        name for name in later if "ALTER TABLE tasks ADD COLUMN" in (MIGRATIONS / name).read_text()
    ]
    rebuilds += [name for name in later if added and name >= added[0]]
    old = tmp_path / "old-migrations"
    old.mkdir()
    for source in MIGRATIONS.iterdir():
        if source.is_file() and source.name not in {retired, *rebuilds}:
            (old / source.name).write_bytes(source.read_bytes())
    with closing(open_database()) as database:
        migrate(database, old)
        create_session(database, "session", source="chat", model="gpt-6-luna", now=1)
        message = add_message(database, "session", Message("user", "Research Acme"), now=1)
        parent = tasks.begin(
            database,
            session_id="session",
            message_id=message,
            instruction="Research Acme",
            trigger="chat",
            toolset="chat",
            owner="engine",
            now=1,
        )
        child = tasks.begin(
            database,
            session_id="session",
            message_id=message,
            instruction="Read pricing",
            trigger="chat",
            toolset="chat",
            owner="engine",
            now=1,
            parent_id=parent.id,
        )
        assert tasks.start_step(database, parent, "read", "WebSearch", '{"query":"Acme"}')
        tasks.complete_step(database, parent, "read", '{"summary":"Found pricing"}')
        token = allowances.execution_allowance.set(
            allowances.ExecutionAllowance(database, child.id)
        )
        try:
            allowances.settle(allowances.reserve(10), 6)
            allowances.settle(allowances.reserve(20), None)
        finally:
            allowances.execution_allowance.reset(token)
        database.execute("UPDATE tasks SET limit_usd=0.000001")
        database.commit()
        before = tasks.list_tasks(database)
        steps = tasks.steps(database, parent.id)
        costs = allowances.totals(database, parent.id)

        assert migrate(database) == [retired, *rebuilds]

        assert tasks.list_tasks(database) == before
        assert tasks.steps(database, parent.id) == steps
        assert allowances.totals(database, parent.id) == costs == (6, 20)
        assert "limit_usd" not in {row[1] for row in database.execute("PRAGMA table_info(tasks)")}
        assert database.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.no_database
def test_continuity_upgrade_keeps_originals_and_only_wakes_safe_legacy_iteration_holds(
    tmp_path: Path,
) -> None:
    from atlas.store import tasks
    from atlas.store.db import MIGRATIONS
    from atlas.store.sessions import create_session, display_history

    previous = tmp_path / "before-continuity"
    previous.mkdir()
    for source in MIGRATIONS.iterdir():
        if source.is_file() and (source.suffix != ".sql" or source.name < "202610120000"):
            (previous / source.name).write_bytes(source.read_bytes())
    with closing(open_database()) as database:
        migrate(database, previous)
        create_session(database, "legacy", source="chat", model="gpt-6-luna", now=1)
        # Historical rows must use their historical schema, before today's writer can run.
        original, artifact, summary = 1, 2, 3
        database.executemany(
            "INSERT INTO messages(id,session_id,role,content,summary,created_at) "
            "VALUES(?,'legacy',?,?,?,?)",
            [
                (original, "user", "Research contract-731", False, 1),
                (artifact, "assistant", "saved/contracts/731.txt dated 2026-09-30", False, 2),
                (summary, "user", "Older contract research.", True, 3),
            ],
        )
        database.execute("UPDATE sessions SET message_count=3,last_activity_at=3 WHERE id='legacy'")
        database.execute(
            "UPDATE messages SET active=0,compacted=1 WHERE id IN (?,?)", (original, artifact)
        )
        eligible, protected, uncertain = "eligible", "protected", "uncertain"
        for identity, instruction, stopped in (
            (eligible, "Research contract-731", False),
            (protected, "Stopped research", True),
            (uncertain, "Reconcile research", False),
        ):
            database.execute(
                "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,status,"
                "owner,epoch,lease_until,created_at,updated_at,iterations,stop_requested,"
                "wait_reason) "
                "VALUES(?,'legacy',?,?,'chat','chat','waiting','old-engine',1,63,3,3,90,?,'iterations')",
                (identity, original, instruction, stopped),
            )
        database.execute(
            "INSERT INTO task_steps VALUES(?,'effect-731','terminal','{}','started',NULL)",
            (uncertain,),
        )
        database.commit()
        migrate(database)
        resumed = tasks.find(database, eligible)
        assert resumed is not None and resumed.status == "ready" and resumed.iterations == 0
        for task_id in (protected, uncertain):
            held = tasks.find(database, task_id)
            assert held is not None and held.status == "waiting" and held.iterations == 90
        assert [message.content for message in display_history(database, "legacy")] == [
            "Research contract-731",
            "saved/contracts/731.txt dated 2026-09-30",
        ]
        assert database.execute(
            "SELECT message_id FROM compaction_coverage WHERE summary_id=? ORDER BY message_id",
            (summary,),
        ).fetchall() == [(original,), (artifact,)]
        assert database.execute("PRAGMA foreign_key_check").fetchall() == []
        assert migrate(database) == []


def test_a_write_outside_a_transaction_lands_at_once_and_holds_nothing_open() -> None:
    """On 2026-10-22 one write outside `transaction` left a profile's engine inside a transaction
    Python's sqlite3 opened for it and nothing closed: it held the write lock, every other writer
    waited, and its own writes were lost when it restarted."""
    with closing(connect()) as engine, closing(connect()) as worker:
        engine.execute("UPDATE jobs SET every_seconds = every_seconds")

        assert not engine.in_transaction
        worker.execute("BEGIN IMMEDIATE")
        worker.execute("ROLLBACK")


def test_a_block_on_another_thread_is_refused_and_the_open_transaction_lands_alone() -> None:
    """A connection is used by one thread at a time. On 2026-11-18 an eval served a sign-in's
    return on a second event loop's thread while the engine's loop held a transaction on the
    same connection: the sign-in's blocks nested into it as savepoints, the engine's COMMIT
    ended them all, and saving the connection failed with "no such savepoint: nested". The
    second thread's block is refused before it writes, and the engine's transaction is its own."""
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
    """A deploy migrates a profile's database while its engine runs. On 2026-11-16 a migration
    that read before it wrote failed with "database is locked": the engine wrote in between, and
    a transaction that began reading can't write after another writer moved on. The migration
    takes the write lock first, so the engine's write waits for it instead."""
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
    assert engine_wrote == [False]  # it waited behind the migration, as it does behind any write


def test_mail_first_fills_seen_done_before_the_list_are_filled_again() -> None:
    from atlas.store import rolodex_readings

    with closing(connect()) as database:
        rolodex_readings.saw_fill(database, "google dana@example.com", 1.0, 1)
        rolodex_readings.saw_fill(database, "imessage", 0.0, 1)
        # As a profile that had them before this migration was applied finds it.
        database.execute(
            "DELETE FROM applied_migrations WHERE name = ?",
            ("202610241600_mail_first_fills_read_again.sql",),
        )

        migrate(database)

        assert rolodex_readings.fills_seen(database) == {"imessage": (0.0, 1)}


def test_the_copy_tests_take_holds_what_migrating_an_empty_database_builds(
    database_in_memory: sqlite3.Connection,
) -> None:
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as migrated:
        migrated.execute("PRAGMA foreign_keys=ON")
        migrate(migrated)

        assert _contents(database_in_memory) == _contents(migrated)
    assert database_in_memory.execute("PRAGMA foreign_keys").fetchone() == (1,)


def _contents(database: sqlite3.Connection) -> dict[str, object]:
    """Every object's definition and every table's rows; of the migrations applied, their names,
    not when. A row's moment within the migrating itself (a migration stamping the time it ran)
    reads as that, not as the moment."""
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
