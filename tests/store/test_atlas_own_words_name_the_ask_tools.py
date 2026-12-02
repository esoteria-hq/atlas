"""Atlas's own words that named the ask tools by their old names read back with the new ones
after the migration: a message marked as Atlas's own, the message that starts a routine's run or a
wake-up, and the instructions of those tasks and of a Subagent's. The user's typed words, a chat
request, a card discussion's question and an answer typed in a run's session, stay as they were."""

import sqlite3
from contextlib import closing

from atlas.store import db, tasks
from atlas.store.sessions import DisplayMetadata, Message, Source, add_message, create_session

MIGRATION = db.MIGRATIONS / "202610161842_atlas_own_words_name_the_ask_tools_for_the_user.sql"
OLD_WORDS = "If the deal is unclear, ask with ask_rep; for a sign-in use `browser_ask_rep`."
NEW_WORDS = "If the deal is unclear, ask with ask_user; for a sign-in use `browser_ask_user`."
NOW = "\n\n[Now: Friday, October 16, 2026, 18:42 (UTC)]"


def _started(
    connection: sqlite3.Connection,
    session_id: str,
    source: Source,
    message: Message,
    *,
    surface: str | None = None,
) -> tasks.Task:
    create_session(
        connection, session_id, source=source, model="gpt-6-luna", now=1.0, surface=surface
    )
    message_id = add_message(connection, session_id, message, now=1.0)
    return tasks.begin(
        connection,
        session_id=session_id,
        message_id=message_id,
        instruction=message.content,
        trigger=source,
        toolset="chat" if source == "chat" else "proactive",
        owner="test",
        now=1.0,
    )


def _content(connection: sqlite3.Connection, message_id: int) -> tuple[str, str | None]:
    return connection.execute(
        "SELECT content, api_content FROM messages WHERE id = ?", (message_id,)
    ).fetchone()


def _instruction(connection: sqlite3.Connection, task: tasks.Task) -> str:
    (instruction,) = connection.execute(
        "SELECT instruction FROM tasks WHERE id = ?", (task.id,)
    ).fetchone()
    return instruction


def test_atlas_own_messages_and_task_instructions_name_the_new_tools() -> None:
    with closing(db.connect()) as connection:
        run = _started(
            connection,
            "routine-run",
            "job",
            Message("user", OLD_WORDS, api_content=OLD_WORDS + NOW),
        )
        woken = _started(connection, "wake-up", "event", Message("user", OLD_WORDS))
        chat = _started(connection, "chat", "chat", Message("user", "Hello"))
        own = add_message(
            connection,
            "chat",
            Message("user", OLD_WORDS, display_metadata=DisplayMetadata(from_atlas=True)),
            now=2.0,
        )
        subagent = tasks.begin(
            connection,
            session_id="chat",
            message_id=chat.message_id,
            instruction=OLD_WORDS,
            trigger="chat",
            toolset="child",
            owner="test",
            now=2.0,
            parent_id=chat.id,
        )
        connection.executescript(MIGRATION.read_text())

        assert _content(connection, run.message_id) == (NEW_WORDS, NEW_WORDS + NOW)
        assert _content(connection, woken.message_id) == (NEW_WORDS, None)
        assert _content(connection, own) == (NEW_WORDS, None)
        assert _instruction(connection, run) == NEW_WORDS
        assert _instruction(connection, woken) == NEW_WORDS
        assert _instruction(connection, subagent) == NEW_WORDS


def test_the_users_typed_words_stay_as_typed() -> None:
    typed = "Rename ask_rep in my notes, and leave task_report.pdf alone"
    with closing(db.connect()) as connection:
        chat = _started(connection, "chat", "chat", Message("user", typed))
        discussion = _started(
            connection, "discussion", "job", Message("user", typed), surface="chat"
        )
        run = _started(connection, "routine-run", "job", Message("user", "Due at 9:00"))
        answer = add_message(
            connection, "routine-run", Message("user", typed), now=2.0, task_id=run.id
        )
        connection.executescript(MIGRATION.read_text())

        assert _content(connection, chat.message_id) == (typed, None)
        assert _content(connection, discussion.message_id) == (typed, None)
        assert _content(connection, answer) == (typed, None)
        assert _instruction(connection, chat) == typed
        assert _instruction(connection, discussion) == typed


def test_words_that_only_hold_the_old_name_are_left_alone() -> None:
    words = "Read task_report.pdf first."
    with closing(db.connect()) as connection:
        run = _started(connection, "routine-run", "job", Message("user", words))
        connection.executescript(MIGRATION.read_text())

        assert _content(connection, run.message_id) == (words, None)
        assert _instruction(connection, run) == words
