"""Past-chat search (`SearchPastChats`) reads each message together with its chat's title, so a
message that names neither whom nor what is found by what its chat is about."""

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import chat_list, sessions
from atlas.store.db import MIGRATIONS, connect, migrate, open_database
from atlas.store.session_search import MessageMatch, matching_messages

UPGRADE = "202612011200_past_chat_search_reads_the_chats_title.sql"


def _chat(database: sqlite3.Connection, session_id: str, title: str, *words: str) -> None:
    sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=1)
    for said in words:
        sessions.add_message(database, session_id, sessions.Message("user", said), now=1)
    sessions.set_title(database, session_id, title, source="llm")


def _search(database: sqlite3.Connection, query: str) -> list[MessageMatch]:
    return matching_messages(
        database, query, roles=("user", "assistant"), leave_out="now", limit=20
    )


def _index_holds_its_messages(database: sqlite3.Connection) -> None:
    # Checks the index against what it reads (messages and their chat's title), not only itself.
    database.execute("INSERT INTO messages_fts (messages_fts, rank) VALUES ('integrity-check', 1)")


def test_a_message_is_found_by_its_chats_title() -> None:
    with closing(connect()) as database:
        _chat(database, "acme", "Acme renewal pricing", "yes, send it at 40% off")
        database.commit()

        found = _search(database, "Acme 40% off")

        assert [(hit.session_id, hit.title) for hit in found] == [("acme", "Acme renewal pricing")]
        _index_holds_its_messages(database)


def test_a_title_only_match_shows_the_messages_own_words() -> None:
    with closing(connect()) as database:
        _chat(database, "acme", "Acme renewal pricing", "yes, send it at 40% off")
        database.commit()

        [hit] = _search(database, "acme")

        assert hit.snippet == "yes, send it at 40% off"


def test_a_renamed_chat_is_found_by_its_new_title_only() -> None:
    with closing(connect()) as database:
        _chat(database, "acme", "Acme renewal pricing", "yes, send it at 40% off")
        sessions.set_title(database, "acme", "Globex expansion", source="rep")
        database.commit()

        assert [hit.session_id for hit in _search(database, "globex")] == ["acme"]
        assert _search(database, "acme") == []
        _index_holds_its_messages(database)


def test_a_message_holding_the_words_ranks_above_a_title_only_match() -> None:
    with closing(connect()) as database:
        _chat(database, "titled", "Acme renewal pricing", "ok")
        long_message = " ".join(["We went over the quarter's numbers and the plan."] * 40)
        _chat(database, "said", "Weekly pipeline review", f"{long_message} Acme asked for a call.")
        database.commit()

        found = _search(database, "acme")

        assert [hit.session_id for hit in found] == ["said", "titled"]


def test_deleting_a_chat_leaves_nothing_of_it_in_the_index() -> None:
    with closing(connect()) as database:
        _chat(database, "acme", "Acme renewal pricing", "yes, send it at 40% off")
        _chat(database, "other", "Globex expansion", "send the deck")
        database.commit()

        sessions.delete_session(database, "acme")

        assert _search(database, "acme") == []
        assert database.execute(
            "SELECT count(*) FROM messages_fts WHERE messages_fts MATCH 'acme OR off'"
        ).fetchone() == (0,)
        _index_holds_its_messages(database)


def test_deleting_a_chat_with_no_title_leaves_nothing_of_it_in_the_index() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "untitled", source="chat", model="gpt-6-luna", now=1)
        sessions.add_message(database, "untitled", sessions.Message("user", "send the deck"), now=1)
        database.commit()

        sessions.delete_session(database, "untitled")

        assert _search(database, "deck") == []
        _index_holds_its_messages(database)


def test_not_leaves_out_only_messages_holding_its_words() -> None:
    with closing(connect()) as database:
        _chat(database, "titled", "Acme renewal pricing", "send the deck")
        _chat(database, "said", "Globex expansion", "send the Acme deck")
        database.commit()

        found = _search(database, "deck NOT acme")

        assert [(hit.session_id, hit.snippet) for hit in found] == [
            ("titled", "send the >>>deck<<<")
        ]


def test_a_search_matches_the_index_once_not_again_for_each_chat() -> None:
    # The cost is FTS5 reading its index in C, which SQLite's step counter can't see: with each
    # chat's best message as the outer loop, the whole match runs again for every chat (21.7 s
    # against 0.94 s on 400,000 messages, scripts/probe_past_chat_search.py). So this reads the
    # plan: the index has to be the outer loop.
    with closing(connect()) as database:
        _chat(database, "acme", "Acme renewal pricing", "yes, send it at 40% off")
        database.commit()
        said: list[str] = []
        database.set_trace_callback(said.append)
        _search(database, "acme")
        database.set_trace_callback(None)
        [search] = [statement for statement in said if "bm25(" in statement]

        loops = [
            detail
            for _, parent, _, detail in database.execute(f"EXPLAIN QUERY PLAN {search}")
            if parent == 0 and detail.startswith(("SCAN", "SEARCH"))
        ]

    assert loops[0].startswith("SCAN messages_fts "), loops


def test_the_chat_lists_search_still_reads_only_the_messages_words() -> None:
    with closing(connect()) as database:
        _chat(database, "acme", "Acme renewal pricing", "yes, send it at 40% off")
        database.commit()

        assert chat_list.search_chat_sessions(database, "renewal", limit=10) == []
        assert [hit.id for hit in chat_list.search_chat_sessions(database, "40", limit=10)] == [
            "acme"
        ]


def test_a_title_only_match_shows_a_message_with_words_of_its_own_before_a_tool_call() -> None:
    with closing(connect()) as database:
        _chat(
            database,
            "acme",
            "Acme renewal pricing",
            "We went over the renewal terms with their finance lead. Yes, send it at 40% off.",
        )
        call = sessions.ToolCall("call-1", "UpdateOpenItems", '{"action": "read"}')
        sessions.add_message(
            database, "acme", sessions.Message("assistant", "", tool_calls=[call]), now=2
        )
        database.commit()

        [hit] = _search(database, "acme")

        assert hit.snippet == (
            "We went over the renewal terms with their finance lead. Yes, send it at 40% off."
        )


def test_a_title_only_match_never_comes_back_without_words() -> None:
    with closing(connect()) as database:
        _chat(database, "acme", "Acme renewal pricing", "yes, send it at 40% off")
        sessions.add_message(database, "acme", sessions.Message("assistant", ""), now=2)
        database.commit()

        found = _search(database, "acme")

        assert [hit.snippet for hit in found] == ["yes, send it at 40% off"]


def test_a_long_chat_found_by_its_title_leaves_room_for_other_chats() -> None:
    with closing(connect()) as database:
        _chat(database, "long", "Acme renewal pricing", *["ok"] * 30)
        _chat(database, "other", "Acme pilot", "the pilot starts with the sales team on Monday")
        database.commit()

        found = matching_messages(database, "acme", roles=("user",), leave_out="now", limit=5)

        assert sorted(hit.session_id for hit in found) == ["long", "other"]


@pytest.mark.no_database
def test_chats_kept_before_the_upgrade_are_found_by_their_titles(tmp_path: Path) -> None:
    before = tmp_path / "before-titles-in-search"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < UPGRADE:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        _chat(database, "acme", "Acme renewal pricing", "yes, send it at 40% off")
        database.commit()

        migrate(database)

        assert [hit.session_id for hit in _search(database, "acme")] == ["acme"]
        _index_holds_its_messages(database)
        sessions.set_title(database, "acme", "Globex expansion", source="rep")
        sessions.delete_session(database, "acme")
        _index_holds_its_messages(database)
