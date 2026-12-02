"""Chat display metadata survives a rollback without breaking the previous message reader."""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from atlas.store import chat_list, db, reactions, session_search, sessions
from atlas.store.display_metadata import DisplayMetadata, display_of, mark_sent


@dataclass
class PreviousDisplayMetadata:
    """The metadata constructor shipped before SendToUser, including its closed field set."""

    interrupted: bool = False
    out_of_band: bool = False
    ok: bool | None = None
    summary: str = ""
    rating: str | None = None
    posted: bool = False
    from_atlas: bool = False
    hidden: bool = False


def test_previous_reader_can_open_messages_after_sends_reactions_and_ratings() -> None:
    with closing(db.connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="test", now=1)
        user_id = sessions.add_message(database, "chat", sessions.Message("user", "Hi"), now=1)
        reply_id = sessions.add_message(
            database,
            "chat",
            sessions.Message("assistant", "Hello", display_metadata=DisplayMetadata(private=True)),
            now=2,
        )
        mark_sent(database, reply_id)
        reactions.react(database, "chat", reactions.address(user_id), "👍")
        assert sessions.rate_reply(database, "chat", user_id, "up")

        previous = [
            PreviousDisplayMetadata(**json.loads(stored or "{}"))
            for (stored,) in database.execute("SELECT display_metadata FROM messages ORDER BY id")
        ]
        assert previous[1].rating == "up"
        assert reactions.reaction_of(database, user_id) == "👍"
        assert sessions.active_messages(database, "chat")[1].display_metadata == DisplayMetadata(
            private=True, sent=True, rating="up"
        )
        assert sessions.display_history(database, "chat")[0].display_metadata.reaction == "👍"
        assert len(chat_list.search_chat_sessions(database, "Hello", limit=10)) == 1
        reactions.react(database, "chat", reactions.address(user_id), "👍")
        assert reactions.reaction_of(database, user_id) is None


def test_chat_search_never_returns_private_model_words() -> None:
    with closing(db.connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="test", now=1)
        sessions.add_message(database, "chat", sessions.Message("user", "Find Acme"), now=1)
        sessions.add_message(
            database,
            "chat",
            sessions.Message(
                "assistant", "confidentialthought", display_metadata=DisplayMetadata(private=True)
            ),
            now=2,
        )
        assert chat_list.search_chat_sessions(database, "confidentialthought", limit=10) == []
        assert len(chat_list.search_chat_sessions(database, "Acme", limit=10)) == 1
        sessions.add_message(
            database,
            "chat",
            sessions.Message(
                "assistant",
                "publicanswer",
                display_metadata=DisplayMetadata(private=True, sent=True),
            ),
            now=3,
        )
        assert len(chat_list.search_chat_sessions(database, "publicanswer", limit=10)) == 1


def test_chat_search_keeps_hidden_wakes_private_after_old_engine_writes() -> None:
    with closing(db.connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="test", now=1)
        hidden_id = sessions.add_message(
            database,
            "chat",
            sessions.Message(
                "user", "hiddenwakewords", display_metadata=DisplayMetadata(hidden=True)
            ),
            now=1,
        )
        assert chat_list.search_chat_sessions(database, "hiddenwakewords", limit=10) == []
        database.execute(
            "UPDATE messages SET content=? WHERE id=?", ("oldenginehiddenwords", hidden_id)
        )
        assert chat_list.search_chat_sessions(database, "oldenginehiddenwords", limit=10) == []


def test_migration_preserves_chat_fields_already_saved_by_this_branch() -> None:
    with closing(sqlite3.connect(":memory:")) as database:
        database.execute("CREATE TABLE messages (display_metadata TEXT)")
        database.execute(
            "INSERT INTO messages VALUES (?)",
            ('{"private":true,"sent":true,"reaction":"👍","rating":"up"}',),
        )
        migration = db.MIGRATIONS / "202611031700_chat_display_metadata.sql"
        database.executescript(migration.read_text())
        stored, chat_stored = database.execute(
            "SELECT display_metadata, chat_display_metadata FROM messages"
        ).fetchone()
        assert PreviousDisplayMetadata(**json.loads(stored)).rating == "up"
        assert display_of(stored, chat_stored) == DisplayMetadata(
            private=True, sent=True, reaction="👍", rating="up"
        )


def test_chat_search_indexes_only_successful_public_sends_and_not_their_private_steps() -> None:
    with closing(db.connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="test", now=1)
        user_id = sessions.add_message(
            database, "chat", sessions.Message("user", "Find Acme"), now=1
        )
        for call_id, name, content, ok in (
            ("read", "Read", "privatefilebody", True),
            ("failed", "SendToUser", "failedsendwords", False),
            ("sent", "SendToUser", "Public\nconfirmed café details", True),
            ("dynamic", "CallDynamicTool", "dynamicpublicwords", True),
        ):
            arguments: dict[str, object] = {"content": content}
            if name == "CallDynamicTool":
                arguments = {"namespace": "atlas", "toolName": "SendToUser", "arguments": arguments}
            sessions.add_message(
                database,
                "chat",
                sessions.Message(
                    "assistant",
                    "internalnotes",
                    tool_calls=[sessions.ToolCall(call_id, name, json.dumps(arguments))],
                    display_metadata=DisplayMetadata(private=True),
                ),
                now=2,
            )
            sessions.add_message(
                database,
                "chat",
                sessions.Message(
                    "tool",
                    content if name == "Read" else '{"sent":true}',
                    tool_call_id=call_id,
                    tool_name=name,
                    display_metadata=DisplayMetadata(ok=ok),
                ),
                now=3,
            )
        for private in ("privatefilebody", "failedsendwords", "internalnotes"):
            assert chat_list.search_chat_sessions(database, private, limit=10) == []
        found = chat_list.search_chat_sessions(database, '"confirmed café" det', limit=10)
        assert [hit.id for hit in found] == ["chat"]
        assert "confirmed café" in "".join(part.text for part in found[0].snippet)
        assert len(chat_list.search_chat_sessions(database, "dynamicpublicwords", limit=10)) == 1
        assert chat_list.search_chat_sessions(database, "sent", limit=10) == []
        retained = session_search.matching_messages(
            database, '"privatefilebody"', roles=["tool"], leave_out="other", limit=10
        )
        assert len(retained) == 1
        database.execute(
            "UPDATE messages SET display_metadata=? WHERE role='assistant'",
            ('{"rating":"up"}',),
        )
        assert len(chat_list.search_chat_sessions(database, "dynamicpublicwords", limit=10)) == 1
        sessions.deactivate_from(database, "chat", user_id)
        assert chat_list.search_chat_sessions(database, "dynamicpublicwords", limit=10) == []
        assert sessions.delete_session(database, "chat")
        assert chat_list.search_chat_sessions(database, "dynamicpublicwords", limit=10) == []
