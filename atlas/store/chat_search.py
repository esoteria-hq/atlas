"""The user’s chat-list search: only public messages, with FTS prefix matching and snippets."""

import sqlite3
from contextlib import closing

from atlas.store.search import MATCH_END, MATCH_START, match_words
from atlas.store.sessions import SNIPPET_TOKENS


def matching_chats(
    connection: sqlite3.Connection, query: str, *, limit: int, visible_chats: str
) -> dict[str, str]:
    """The user's chat sessions with a message holding every word of `query`, best match first.

    Words match as typed so far (`search.match_words`), and nothing in the query is read as
    search syntax. Only public messages are searched; legacy tool output keeps its first 8K
    characters. Messages an edit replaced are not searched. Each session comes once, with its
    best match's snippet.
    """
    words = match_words(query)
    if not words:
        return {}
    snippets: dict[str, str] = {}
    with closing(
        connection.execute(
            "SELECT messages.session_id, "
            f"snippet(chat_messages_fts, 0, ?, ?, '…', {SNIPPET_TOKENS})"
            " FROM chat_messages_fts JOIN messages ON messages.id = chat_messages_fts.rowid"
            " JOIN sessions ON sessions.id = messages.session_id"
            f" WHERE chat_messages_fts MATCH ? AND {visible_chats}"
            " ORDER BY chat_messages_fts.rank",
            (MATCH_START, MATCH_END, f"content : ({words})"),
        )
    ) as matches:
        for session_id, snippet in matches:
            snippets.setdefault(session_id, snippet)
            if len(snippets) == limit:
                break
    return snippets
