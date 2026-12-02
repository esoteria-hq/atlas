"""A profile that had chats before the memory upkeep began reads from where each chat stood then,
not from the first message of every chat ever."""

import shutil
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import db, memory_upkeep, sessions

DISCUSSIONS = ("card_discussion",)


@pytest.mark.no_database
def test_an_upgraded_profile_reads_only_what_its_chats_say_from_now(tmp_path: Path) -> None:
    previous = tmp_path / "previous-migrations"
    previous.mkdir()
    for migration in db.MIGRATIONS.glob("*.sql"):
        if migration.name < "202611011000":
            shutil.copy(migration, previous / migration.name)
    shutil.copy(db.MIGRATIONS / "batches.json", previous / "batches.json")
    with closing(db.open_database()) as database:
        db.migrate(database, previous)
        old_chat = _old_chat(database, "old")
        read_chat = _old_chat(database, "read")
        memory_upkeep.mark_read(database, {read_chat: 0}, now=1)
        today_chat = _old_chat(database, "today")
        database.execute(
            "UPDATE messages SET created_at=? WHERE session_id=?",
            (time.time(), today_chat),
        )
        # Asked of the marks themselves: today's reader reads columns this schema hasn't got yet.
        (past_the_marks,) = database.execute(
            "SELECT COUNT(*) FROM messages m LEFT JOIN memory_upkeep_read r"
            " ON r.session_id = m.session_id WHERE m.id > COALESCE(r.read_to, 0)"
        ).fetchone()
        assert past_the_marks == 3

        db.migrate(database)
        # A chat the upkeep had begun reading keeps its progress, unread words and all, and so
        # does one written in the last day, which the upkeep hadn't reached yet.
        unread = memory_upkeep.new_messages(database, DISCUSSIONS, budget=40_000, reply_chars=1_000)
        assert {m.session_id for m in unread} == {read_chat, today_chat}
        memory_upkeep.mark_read(database, {m.session_id: m.id for m in unread}, now=time.time())

        said = sessions.add_message(
            database, old_chat, sessions.Message("user", "Acme renews in May."), now=3
        )
        [new] = memory_upkeep.new_messages(database, DISCUSSIONS, budget=40_000, reply_chars=1_000)
        assert new.id == said


def _old_chat(database: sqlite3.Connection, session: str) -> str:
    """A chat written in the schema before the memory-upkeep upgrade."""
    database.execute(
        "INSERT INTO sessions(id,source,model,started_at,last_activity_at,message_count)"
        " VALUES(?,'chat','gpt-6-luna',1,1,1)",
        (session,),
    )
    (message,) = database.execute(
        "INSERT INTO messages(session_id,role,content,created_at) VALUES(?,'user','Look',1)"
        " RETURNING id",
        (session,),
    ).fetchone()
    database.execute(
        "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,status,"
        "created_at,updated_at) VALUES(?,?,?,'Look into the change','chat','chat','ready',1,1)",
        (f"task-{session}", session, message),
    )
    return session
