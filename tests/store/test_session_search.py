"""Searching the user's chats finds only what their chat list shows: never a brief's session."""

from contextlib import closing

from atlas.store import chat_list, sessions, tasks
from atlas.store.db import connect


def test_a_word_in_a_briefs_session_finds_only_the_users_chats() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "brief", source="chat", model="gpt-6-luna", now=1)
        sessions.add_message(database, "brief", sessions.Message("user", "Brief about Acme"), now=1)
        task = tasks.begin(
            database,
            session_id="brief",
            message_id=1,
            instruction="Brief about Acme",
            trigger="chat",
            toolset="chat",
            owner="runner",
            now=1,
        )
        database.execute(
            "INSERT INTO briefs (id, kind, occurrence, for_date, title, created_at, task_id,"
            " skill_id, skill_version, body) VALUES ('b1', 'morning', 'b1', '2026-10-09',"
            " 'Acme', 1, ?, 'morning', '1', 'Acme renews in March.')",
            (task.id,),
        )
        sessions.create_session(database, "chat", source="chat", model="gpt-6-luna", now=2)
        sessions.add_message(database, "chat", sessions.Message("user", "Call Acme today"), now=2)
        database.commit()

        found = chat_list.search_chat_sessions(database, "acme", limit=10)

        assert [hit.id for hit in found] == ["chat"]
