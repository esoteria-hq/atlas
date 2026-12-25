"""A page's stamp, kept between commits by its tables' counts of their own changes
(`page_table_changes`), is always the stamp read afresh: one that isn't leaves the user on a page
that looks up to date and isn't."""

import itertools
import json
import random
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from typing import Any, get_args

import pytest

from atlas import paths
from atlas.api.contracts.page_changes import ChangedPage
from atlas.api.page_stamps import (
    _COUNTED,  # pyright: ignore[reportPrivateUsage] - what each kept stamp says it rests on
    _QUERIES,  # pyright: ignore[reportPrivateUsage] - the reads those stamps make
    PageStampCache,
)
from atlas.store.db import connect, open_database

PAGES: tuple[ChangedPage, ...] = get_args(ChangedPage.__value__)
NOW = 1_800_000_000.0


class Looks:
    """The page-change loop's stamps, kept from look to look, beside ones read afresh."""

    def __init__(self, reader: sqlite3.Connection) -> None:
        self.reader = reader
        self._kept = PageStampCache()
        self._version = 0

    def kept(self) -> dict[ChangedPage, object]:
        self._version += 1
        self._kept.refresh(self.reader, (0, self._version), PAGES)
        return {page: self._kept.page_stamp(page) for page in PAGES}

    def afresh(self) -> dict[ChangedPage, object]:
        fresh = PageStampCache()
        fresh.refresh(self.reader, (0, 0), PAGES)
        return {page: fresh.page_stamp(page) for page in PAGES}


@pytest.fixture
def looks() -> Iterator[Looks]:
    connect().close()
    with closing(open_database()) as reader:
        reader.execute("PRAGMA query_only=ON")
        yield Looks(reader)


@pytest.fixture
def writer(looks: Looks) -> Iterator[sqlite3.Connection]:
    """Another process's connection: it knows nothing of the engine or of the stamps."""
    with closing(sqlite3.connect(paths.database(), isolation_level=None)) as database:
        database.execute("PRAGMA foreign_keys=ON")
        yield database


def _add(database: sqlite3.Connection, table: str, **columns: object) -> None:
    database.execute(
        f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join('?' * len(columns))})",
        tuple(columns.values()),
    )


def _task(database: sqlite3.Connection, task_id: str, parent_id: str | None = None) -> None:
    _add(
        database,
        "tasks",
        id=task_id,
        session_id="chat",
        message_id=1,
        instruction="Look into it",
        trigger="chat",
        toolset="chat",
        parent_id=parent_id,
        status="running",
        created_at=NOW,
        updated_at=NOW,
    )


def _step(database: sqlite3.Connection, task_id: str, call_id: str) -> None:
    database.execute(
        "INSERT INTO task_steps VALUES (?,?,'Read','{}','started',NULL)", (task_id, call_id)
    )


@pytest.fixture
def shown(writer: sqlite3.Connection) -> sqlite3.Connection:
    """A task with a card, its child, one that answers the card, a routine's run and a chat's own
    task, each with a step; and an approval."""
    _add(
        writer,
        "sessions",
        id="chat",
        source="chat",
        model="gpt-5.4",
        started_at=NOW,
        last_activity_at=NOW,
    )
    for task_id in ("carded", "child", "answers", "run", "own"):
        _task(writer, task_id, "carded" if task_id == "child" else None)
        _step(writer, task_id, "call-1")
        writer.execute("INSERT INTO task_todos VALUES (?,1,'[]',?)", (task_id, NOW))
    _add(writer, "execution_cards", task_id="carded", title="Renewal", scheduled_at=NOW)
    writer.execute("INSERT INTO execution_followups VALUES ('answers','carded')")
    _add(
        writer,
        "approvals",
        id="email",
        session_id="chat",
        tool_call_id="call-1",
        account="dana@northwind.io",
        kind="email.send",
        payload="{}",
        summary="Email Dana",
        created_at=NOW,
    )
    writer.execute(
        "INSERT INTO routines (id,name,instruction,schedule,timezone,enabled,next_at,created_at)"
        " VALUES ('daily','Daily','Look','0 9 * * *','UTC',1,?,?)",
        (NOW, NOW),
    )
    writer.execute("INSERT INTO routine_runs VALUES ('daily','run',?,'one',NULL)", (NOW,))
    return writer


def _columns_read(database: sqlite3.Connection, sql: str) -> set[tuple[str, str]]:
    read: set[tuple[str, str]] = set()

    def noted(action: int, table: str | None, column: str | None, *_: object) -> int:
        if action == sqlite3.SQLITE_READ and table and column:
            read.add((table, column))
        return sqlite3.SQLITE_OK

    tables = {name for (name,) in database.execute("SELECT name FROM sqlite_master")}
    database.set_authorizer(noted)
    try:
        database.execute(f"EXPLAIN {sql}").fetchall()
    finally:
        database.set_authorizer(None)
    return {(table, column) for table, column in read if table in tables}


def test_a_kept_stamp_names_every_table_it_reads(looks: Looks) -> None:
    for key, tables in _COUNTED.items():
        read = {table for table, _ in _columns_read(looks.reader, _QUERIES[key])}
        assert set(tables) == read, f"{key} rests on tables `_COUNTED` doesn't name"


def test_every_table_a_kept_stamp_rests_on_counts_its_changes(looks: Looks) -> None:
    triggers = {
        name
        for (name,) in looks.reader.execute("SELECT name FROM sqlite_master WHERE type='trigger'")
    }
    counted = {name for (name,) in looks.reader.execute("SELECT name FROM page_table_changes")}
    for table in sorted({table for tables in _COUNTED.values() for table in tables}):
        assert table in counted, f"{table} has no row in page_table_changes"
        missing = {f"page_{table}_{event}" for event in ("insert", "update", "delete")} - triggers
        assert not missing, f"a migration that rebuilds {table} has to create {missing} again"


def test_every_column_a_kept_stamp_reads_moves_it(looks: Looks, shown: sqlite3.Connection) -> None:
    shown.execute("PRAGMA foreign_keys=OFF")
    shown.execute("PRAGMA ignore_check_constraints=ON")
    tasks = {"tasks": "id", "task_steps": "task_id", "task_todos": "task_id"}
    columns = {each for key in _COUNTED for each in _columns_read(looks.reader, _QUERIES[key])}
    for table, column in sorted(columns):
        if column == "ROWID":
            continue
        wheres = (
            [f"{tasks[table]}='{task}'" for task in ("carded", "answers", "run")]
            if table in tasks
            else ["1"]
        )
        for where in wheres:
            looks.kept()
            row, was = shown.execute(
                f'SELECT rowid,"{column}" FROM {table} WHERE {where} LIMIT 1'
            ).fetchone()
            for value in (99, was):
                shown.execute(f'UPDATE {table} SET "{column}"=? WHERE rowid=?', (value, row))
                assert looks.kept() == looks.afresh(), f"{table}.{column} changed and no page heard"


def test_a_chats_own_steps_read_no_finished_work_again(
    looks: Looks, shown: sqlite3.Connection
) -> None:
    looks.kept()
    read: list[str] = []
    looks.reader.set_trace_callback(read.append)
    _step(shown, "own", "call-2")
    shown.execute("UPDATE task_steps SET status='completed',output='Found' WHERE task_id='own'")
    shown.execute("UPDATE tasks SET spent_usd=1,updated_at=updated_at+1 WHERE id='own'")
    looks.kept()
    again = {key for key in _COUNTED if _QUERIES[key] in read}
    assert again == set()

    _step(shown, "carded", "call-2")
    looks.kept()
    assert {key for key in _COUNTED if _QUERIES[key] in read} == {
        "card_task_steps",
        "routine_task_steps",
    }


def test_a_change_undone_with_its_transaction_and_one_made_after_it(
    looks: Looks, shown: sqlite3.Connection
) -> None:
    before = looks.kept()
    shown.execute("BEGIN")
    shown.execute("UPDATE tasks SET status='failed' WHERE id='carded'")
    shown.execute("ROLLBACK")
    assert looks.kept() == before
    shown.execute("BEGIN")
    shown.execute("SAVEPOINT nested")
    shown.execute("UPDATE tasks SET status='failed' WHERE id='carded'")
    shown.execute("ROLLBACK TO nested")
    shown.execute("UPDATE tasks SET status='completed' WHERE id='carded'")
    shown.execute("COMMIT")
    assert looks.kept() == looks.afresh() != before


@pytest.mark.parametrize("lost", ["triggers", "count"])
def test_a_table_that_stopped_counting_is_read_after_every_commit(
    looks: Looks, shown: sqlite3.Connection, lost: str
) -> None:
    before = looks.kept()
    if lost == "triggers":
        shown.execute("DROP TRIGGER page_tasks_update")
    else:
        shown.execute("DELETE FROM page_table_changes WHERE name='tasks'")
    shown.execute("UPDATE tasks SET status='completed' WHERE id='carded'")
    assert looks.kept() == looks.afresh() != before


@pytest.mark.parametrize(
    "replacing",
    [
        "INSERT OR REPLACE INTO tasks (id,session_id,message_id,instruction,trigger,toolset,status,"
        "created_at,updated_at) VALUES ('child','chat',1,'Look','chat','chat','ready',1,1)",
        "INSERT OR REPLACE INTO tasks (id,session_id,message_id,instruction,trigger,toolset,status,"
        "created_at,updated_at,delegation_key)"
        " VALUES ('other','chat',1,'Look','chat','chat','ready',1,1,'handed on')",
        "UPDATE OR REPLACE tasks SET delegation_key='handed on' WHERE id='own'",
        "UPDATE OR REPLACE tasks SET id='child' WHERE id='own'",
    ],
)
def test_a_child_task_replaced_by_a_chats_own_is_heard(
    looks: Looks, shown: sqlite3.Connection, replacing: str
) -> None:
    shown.execute("UPDATE tasks SET delegation_key='handed on' WHERE id='child'")
    shown.execute("DELETE FROM task_steps WHERE task_id='own'")
    shown.execute("DELETE FROM task_todos WHERE task_id='own'")
    before = looks.kept()
    shown.execute(replacing)
    assert looks.kept() == looks.afresh() != before


def test_a_table_rebuilt_while_the_engine_runs_is_read_again(
    looks: Looks, shown: sqlite3.Connection
) -> None:
    before = looks.kept()
    (table,) = shown.execute("SELECT sql FROM sqlite_master WHERE name='task_todos'").fetchone()
    triggers = shown.execute(
        "SELECT sql FROM sqlite_master WHERE type='trigger' AND tbl_name='task_todos'"
    ).fetchall()
    shown.execute("BEGIN")
    shown.execute(table.replace("task_todos", "rebuilt", 1))
    shown.execute(
        "INSERT INTO rebuilt SELECT task_id,revision+1,items_json,updated_at FROM task_todos"
    )
    shown.execute("DROP TABLE task_todos")
    shown.execute("ALTER TABLE rebuilt RENAME TO task_todos")
    for (trigger,) in triggers:
        shown.execute(trigger)
    shown.execute("COMMIT")
    assert looks.kept() == looks.afresh() != before


class _AnyWrites:
    """Random inserts, updates and deletes over every table, of values their columns could hold."""

    def __init__(self, database: sqlite3.Connection, rng: random.Random) -> None:
        self._database = database
        self._rng = rng
        names = [
            name
            for (name,) in database.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                " AND name NOT LIKE '%!_fts%' ESCAPE '!' AND name!='page_table_changes'"
                " AND name!='applied_migrations' ORDER BY name"
            )
        ]
        self.tables = {
            name: database.execute(f"PRAGMA table_info({name})").fetchall() for name in names
        }
        self._keys = {
            name: ",".join(f'"{row[1]}"' for row in columns if row[5])
            if "WITHOUT ROWID" in self._sql(name)
            else "rowid"
            for name, columns in self.tables.items()
        }
        self._parents = {
            name: {
                row[3]: (row[2], row[4] or "id")
                for row in database.execute(f"PRAGMA foreign_key_list({name})")
            }
            for name in names
        }

    def _value(self, table: str, column: tuple[Any, ...]) -> object:
        name, kind = column[1], column[2].upper()
        parent = self._parents[table].get(name)
        tasks = "task_id" in name or name in ("execution_id", "parent_id", "card_id")
        sessions = name.endswith("session_id")
        if parent or tasks or sessions:
            of, key = parent or (("tasks", "id") if tasks else ("sessions", "id"))
            if not column[3] and self._rng.random() < 0.2:
                return None
            found = self._database.execute(f'SELECT "{key}" FROM {of} ORDER BY 1').fetchall()
            return self._rng.choice(found)[0] if found else None
        if "json" in name or name == "payload":
            return json.dumps({"n": self._rng.randrange(9)})
        return (
            self._rng.randrange(9) if kind in ("INTEGER", "REAL") else f"{self._rng.randrange(9)}"
        )

    def one(self, table: str) -> str | None:
        """One write to `table`; what it was, or None when the schema refused it."""
        columns = self.tables[table]
        doing = self._rng.choices(("insert", "update", "delete"), (5, 5, 1))[0]
        key = self._keys[table]
        found = self._database.execute(f"SELECT {key} FROM {table} ORDER BY {key}").fetchall()
        row = self._rng.choice(found) if found else ()
        some = f"WHERE ({key})=({','.join('?' * len(row))})" if row else "WHERE 0"
        conflict = self._rng.choice(("REPLACE", "ABORT"))
        try:
            if doing == "insert":
                values = [self._value(table, column) for column in columns]
                self._database.execute(
                    f"INSERT OR {conflict} INTO {table} VALUES ({','.join('?' * len(columns))})",
                    values,
                )
            elif doing == "update":
                column = self._rng.choice(columns)
                self._database.execute(
                    f'UPDATE OR {conflict} {table} SET "{column[1]}"=? {some}',
                    (self._value(table, column), *row),
                )
            else:
                self._database.execute(f"DELETE FROM {table} {some}", row)
        except (sqlite3.IntegrityError, sqlite3.OperationalError):
            return None
        (changed,) = self._database.execute("SELECT changes()").fetchone()
        return doing if changed else None

    def _sql(self, table: str) -> str:
        (sql,) = self._database.execute(
            "SELECT sql FROM sqlite_master WHERE name=?", (table,)
        ).fetchone()
        return str(sql).upper()


@pytest.mark.parametrize("seed", range(3))
def test_a_kept_stamp_is_the_one_read_afresh_whatever_was_written(
    looks: Looks, shown: sqlite3.Connection, seed: int
) -> None:
    rng = random.Random(seed)
    shown.execute("PRAGMA ignore_check_constraints=ON")
    writes = _AnyWrites(shown, rng)
    counted = sorted({table for tables in _COUNTED.values() for table in tables})
    missing = {(each, doing) for each in counted for doing in ("insert", "update", "delete")}
    looks.kept()
    # A routine's run can be written only while there is a routine.
    later = iter(lambda: rng.choice([*counted, "routines"]), None)
    for written, table in enumerate(itertools.chain(writes.tables, later), start=1):
        shown.execute("BEGIN")
        done = [(each, writes.one(each)) for each in (table, rng.choice(counted))]
        if rng.random() < 0.15:
            shown.execute("ROLLBACK")
        else:
            shown.execute("COMMIT")
            missing.difference_update(done)
        assert looks.kept() == looks.afresh(), f"{done} left a page's stamp as it was"
        if written >= len(writes.tables) + 400 and not missing:
            break
        assert written < 5_000, f"the writes never reached {missing}"
