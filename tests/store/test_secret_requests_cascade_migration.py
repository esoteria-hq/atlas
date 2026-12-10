"""Upgrading `secret_requests` adds ON DELETE CASCADE foreign keys on `sessions` and `tasks`,
drops orphaned rows, preserves valid rows with their rowids, and cascades deletes."""

import shutil
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import secret_requests, sessions, tasks
from atlas.store.db import MIGRATIONS, migrate, open_database

CASCADE = "202612101900_secret_requests_cascade.sql"


@pytest.mark.no_database
def test_secret_requests_cascade_migration_drops_orphans_keeps_valid_rows_and_cascades(
    tmp_path: Path,
) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < CASCADE:
            shutil.copy(migration, before)

    with closing(open_database()) as database:
        migrate(database, before)
        session_id = "session-1"
        sessions.create_session(database, session_id, source="chat", model="gpt-5", now=1.0)
        msg_id = sessions.add_message(
            database, session_id, sessions.Message("user", "Run Stripe"), now=1.0
        )
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=msg_id,
            instruction="Run Stripe",
            trigger="chat",
            toolset="chat",
            owner="atlas",
            now=1.0,
        )
        with database:
            database.execute(
                "INSERT INTO secret_requests(rowid,id,session_id,tool_call_id,task_id,name,label,"
                "description,state,asked_at,settled_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    11,
                    "valid-with-task",
                    session_id,
                    "call-1",
                    task.id,
                    "STRIPE_API_KEY",
                    "Stripe API key",
                    "For invoices",
                    "waiting",
                    10.0,
                    None,
                ),
            )
            database.execute(
                "INSERT INTO secret_requests(rowid,id,session_id,tool_call_id,task_id,name,label,"
                "description,state,asked_at,settled_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    22,
                    "valid-null-task",
                    session_id,
                    "call-2",
                    None,
                    "OPENAI_KEY",
                    "OpenAI key",
                    "Optional",
                    "saved",
                    20.0,
                    25.0,
                ),
            )
            database.execute(
                "INSERT INTO secret_requests(rowid,id,session_id,tool_call_id,task_id,name,label,"
                "description,state,asked_at,settled_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    33,
                    "orphan-session",
                    "missing-session",
                    "call-3",
                    None,
                    "ORPHAN_S",
                    "Orphan session",
                    "",
                    "waiting",
                    30.0,
                    None,
                ),
            )
            database.execute(
                "INSERT INTO secret_requests(rowid,id,session_id,tool_call_id,task_id,name,label,"
                "description,state,asked_at,settled_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    44,
                    "orphan-task",
                    session_id,
                    "call-4",
                    "missing-task",
                    "ORPHAN_T",
                    "Orphan task",
                    "",
                    "ended",
                    40.0,
                    45.0,
                ),
            )

        applied = migrate(database)
        assert CASCADE in applied
        assert migrate(database) == []

        rows = database.execute(
            "SELECT rowid,id,session_id,tool_call_id,task_id,name,label,description,state,"
            "asked_at,settled_at FROM secret_requests ORDER BY rowid"
        ).fetchall()
        assert rows == [
            (
                11,
                "valid-with-task",
                session_id,
                "call-1",
                task.id,
                "STRIPE_API_KEY",
                "Stripe API key",
                "For invoices",
                "waiting",
                10.0,
                None,
            ),
            (
                22,
                "valid-null-task",
                session_id,
                "call-2",
                None,
                "OPENAI_KEY",
                "OpenAI key",
                "Optional",
                "saved",
                20.0,
                25.0,
            ),
        ]

        with database:
            database.execute("DELETE FROM tasks WHERE id = ?", (task.id,))
        assert secret_requests.find(database, "valid-with-task") is None
        assert secret_requests.find(database, "valid-null-task") is not None

        with database:
            database.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        assert secret_requests.find(database, "valid-null-task") is None
