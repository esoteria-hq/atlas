"""Persisted nested tasks keep their root chat's cloud-computer folder after an upgrade."""

from contextlib import closing
from datetime import UTC, datetime

from atlas.store import sessions, task_folders, tasks
from atlas.store.db import connect


def test_a_persisted_nested_subagent_keeps_the_root_chats_folder() -> None:
    now = datetime(2026, 11, 2, tzinfo=UTC)
    with closing(connect()) as database:
        parent_id = None
        for session_id in ("root", "child", "grandchild"):
            sessions.create_session(
                database,
                session_id,
                source="chat" if parent_id is None else "job",
                model="gpt-6-luna",
                now=now.timestamp(),
            )
            message_id = sessions.add_message(
                database, session_id, sessions.Message("user", "Research Acme"), now=now.timestamp()
            )
            task = tasks.begin(
                database,
                session_id=session_id,
                message_id=message_id,
                instruction="Research Acme",
                trigger="chat" if parent_id is None else "job",
                toolset="chat" if parent_id is None else "child",
                owner="engine",
                now=now.timestamp(),
                parent_id=parent_id,
            )
            parent_id = task.id
        sessions.set_title(database, "root", "Research Acme", source="rep")

        assert task_folders.folder_of(database, "grandchild", now=now) == "chats/Research Acme"
        assert task_folders.folder_of(database, "child", now=now) == "chats/Research Acme"
        assert task_folders.folder_of(database, "root", now=now) == "chats/Research Acme"


def test_a_chat_not_named_yet_takes_its_folder_from_the_first_words_of_its_first_message() -> None:
    now = datetime(2026, 11, 4, tzinfo=UTC)
    message = (
        "Build a lead list of logistics companies in Ohio with more than two hundred staff,"
        " and their heads of sales"
    )
    with closing(connect()) as database:
        sessions.create_session(database, "unnamed", source="chat", model="m", now=now.timestamp())
        sessions.add_message(
            database, "unnamed", sessions.Message("user", message), now=now.timestamp()
        )

        folder = task_folders.folder_of(database, "unnamed", now=now)

        assert folder == "chats/Build a lead list of logistics companies in"
        sessions.set_title(database, "unnamed", "Ohio logistics leads", source="llm")
        assert task_folders.folder_of(database, "unnamed", now=now) == folder
