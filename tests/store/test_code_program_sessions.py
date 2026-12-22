"""The move from one outside conversation a chat to one for each program that worked in it."""

import sqlite3
from pathlib import Path

from atlas.store import db

MIGRATION = Path(db.__file__).parent / "migrations" / "202612222300_code_program_sessions.sql"


def test_each_chats_conversation_moves_to_the_program_it_belongs_to() -> None:
    database = sqlite3.connect(":memory:")
    database.executescript(
        """
        CREATE TABLE sessions (id TEXT PRIMARY KEY);
        CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, task_id TEXT);
        CREATE TABLE code_sessions (session_id TEXT PRIMARY KEY, harness TEXT NOT NULL,
            external_session_id TEXT, updated_at REAL NOT NULL);
        INSERT INTO messages VALUES (4, 'codex-chat', 't'), (9, 'codex-chat', 't'),
            (11, 'imported', NULL), (12, 'imported', NULL),
            (13, 'imported', 'own'), (14, 'imported', 'own'), (15, 'imported-codex', NULL);
        INSERT INTO code_sessions VALUES
            ('codex-chat', 'codex', 'thread-1', 1.0),
            ('new-chat', 'claude_code', 'claude-1', 2.0),
            ('imported', 'atlas', 'import:claude:0f-1:a', 3.0),
            ('imported-codex', 'atlas', 'import:codex:rollout-2', 4.0),
            ('atlas-chat', 'atlas', NULL, 5.0);
        """
    )

    database.executescript(MIGRATION.read_text())

    moved = database.execute(
        "SELECT session_id, harness, program_session_id, seen_through FROM code_program_sessions"
        " ORDER BY updated_at"
    ).fetchall()
    assert moved == [
        ("codex-chat", "codex", "thread-1", 9),
        ("new-chat", "claude_code", "claude-1", 0),
        ("imported", "claude_code", "0f-1:a", 12),
        ("imported-codex", "codex", "rollout-2", 15),
    ]
    # The release before still reads its column (docs/guides/engine/store.md, expand then contract).
    columns = [row[1] for row in database.execute("PRAGMA table_info(code_sessions)")]
    assert "external_session_id" in columns
