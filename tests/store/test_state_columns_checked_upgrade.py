"""A profile holding every state its secret requests, money checks, compaction attempts and
demonstrations were ever written in (those no longer written among them) upgrades to the CHECKs
that close them: every row is kept as it was, the indexes, triggers and views that read the tables
still work, and a state no release wrote is refused
(.scratch/state-machines/issues/15-unchecked-state-columns.md)."""

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store.db import MIGRATIONS, migrate, open_database

UPGRADE = "202611101500_state_columns_are_checked.sql"

# Every value a release wrote, read off the writers and their history.
SECRET_REQUEST_STATES = ("waiting", "saved", "declined", "ended")
# `ignored` is also what 202611041000 set a status card's check to.
FINANCIAL_CARD_STATES = (
    "pending",
    "retry",
    "researching",
    "assessed",
    "ignored",
    "stopped",
    "blocked",
)
# `tidied` was written on 2026-10-15 only (1750a7419 to 9eb01e36d).
COMPACTION_OUTCOMES = (
    "started",
    "failed",
    "summarized",
    "applied",
    "stale",
    "rejected",
    "pruned",
    "tidied",
)
# The last four are from when a demonstration became a draft skill Atlas saved.
DEMONSTRATION_STATES = (
    "recording",
    "captured",
    "learning",
    "cancelled",
    "failed",
    "generating",
    "draft",
    "saving",
    "saved",
)

TABLES = ("secret_requests", "financial_cards", "compaction_attempts", "demonstrations")


@pytest.mark.no_database
def test_every_state_ever_written_upgrades_with_its_rows_triggers_and_views(
    tmp_path: Path,
) -> None:
    before = tmp_path / "before-checks"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name != UPGRADE:
            shutil.copy(migration, before)
    shutil.copy(MIGRATIONS / "batches.json", before)
    with closing(open_database()) as database:
        migrate(database, before)
        _hold_every_state(database)
        rows = {table: _rows(database, table) for table in TABLES}
        others = _schema_besides_the_tables(database)

        assert migrate(database) == [UPGRADE]

        assert {table: _rows(database, table) for table in TABLES} == rows
        # Their indexes and trigger made again as they were; the view and other tables' triggers
        # untouched.
        assert _schema_besides_the_tables(database) == others
        # The money checks the change queue follows: not stopped, ignored or blocked.
        followed = {key for (key,) in database.execute("SELECT card_key FROM financial_followed")}
        assert followed == {
            f"execution:{state}"
            for state in FINANCIAL_CARD_STATES
            if state not in ("stopped", "ignored", "blocked")
        }
        # A money check's state change is still queued for the desktop.
        database.execute("DELETE FROM financial_changes")
        database.execute(
            "UPDATE financial_cards SET state='researching' WHERE card_key='execution:pending'"
        )
        changed = database.execute("SELECT card_key FROM financial_changes").fetchall()
        assert changed == [("execution:pending",)]


@pytest.mark.no_database
@pytest.mark.parametrize(
    ("table", "write"),
    [
        ("secret_requests", "UPDATE secret_requests SET state='lost'"),
        ("financial_cards", "UPDATE financial_cards SET state='lost'"),
        ("compaction_attempts", "UPDATE compaction_attempts SET outcome='lost'"),
        ("demonstrations", "UPDATE demonstrations SET state='lost'"),
    ],
)
def test_a_state_no_release_wrote_is_refused(table: str, write: str) -> None:
    with closing(open_database()) as database:
        migrate(database)
        _hold_every_state(database)
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            database.execute(write)


def _hold_every_state(database: sqlite3.Connection) -> None:
    database.execute(
        "INSERT INTO sessions(id,source,model,started_at,last_activity_at)"
        " VALUES('s1','chat','model',1,1)"
    )
    for state in SECRET_REQUEST_STATES:
        database.execute(
            "INSERT INTO secret_requests (id,session_id,tool_call_id,task_id,name,label,"
            "description,state,asked_at,settled_at) VALUES (?,'s1',?,NULL,'KEY','Key','',?,1,?)",
            (f"secret-{state}", f"call-{state}", state, None if state == "waiting" else 2),
        )
    for state in FINANCIAL_CARD_STATES:
        database.execute(
            "INSERT INTO financial_cards (card_key,kind,card_id,seed,state,attempts)"
            " VALUES (?,'execution',?,'{}',?,1)",
            (f"execution:{state}", f"task-{state}", state),
        )
    for outcome in COMPACTION_OUTCOMES:
        database.execute(
            "INSERT INTO compaction_attempts (boundary,session_id,task_id,attempts,outcome,model,"
            "before_tokens,updated_at,trigger) VALUES (?,'s1',NULL,1,?,'model',1000,1,'manual')",
            (f"boundary-{outcome}", outcome),
        )
    for state in DEMONSTRATION_STATES:
        database.execute(
            "INSERT INTO demonstrations (id,session_id,task_id,epoch,goal,state,started_at,"
            "deadline,cleanup_pending) VALUES (?,'s1','t1',1,'Log a call',?,1,601,1)",
            (f"demo-{state}", state),
        )
    database.commit()


def _rows(database: sqlite3.Connection, table: str) -> list[tuple[object, ...]]:
    return database.execute(f"SELECT rowid,* FROM {table} ORDER BY rowid").fetchall()


def _schema_besides_the_tables(database: sqlite3.Connection) -> set[tuple[str, str, str]]:
    """Every index, trigger and view, those of the rebuilt tables included, and every other
    table, as SQL."""
    return {
        (kind, name, sql)
        for kind, name, sql in database.execute(
            "SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL"
        )
        if not (kind == "table" and name in TABLES)
    }
