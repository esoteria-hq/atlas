"""The user’s chat-list search: only public messages, with FTS prefix matching and snippets."""

import sqlite3
from contextlib import closing

from atlas.store.search import MATCH_END, MATCH_START, match_words
from atlas.store.sessions import SNIPPET_TOKENS


def matching_chats(
    connection: sqlite3.Connection, query: str, *, limit: int, visible_chats: str
) -> dict[str, str]:
    """The user's chat sessions with a message holding every word of `query`, best match first,
    each once with its best match's snippet. Nothing in `query` is read as search syntax; only
    public messages no edit replaced are searched. A match in what a tool answered finds its chat
    and shows no snippet: its words are the machine's (JSON), never written for the user. A tool's
    row searched by other words than its answer is a message Atlas sent, shown as any is."""
    words = match_words(query)
    if not words:
        return {}
    snippets: dict[str, str] = {}
    with closing(
        connection.execute(
            "SELECT messages.session_id, CASE WHEN messages.role = 'tool'"
            " AND chat_messages_fts.content = substr(messages.content, 1, 8192) THEN '' ELSE "
            f"snippet(chat_messages_fts, 0, ?, ?, '…', {SNIPPET_TOKENS}) END"
            " FROM chat_messages_fts JOIN messages ON messages.id = chat_messages_fts.rowid"
            " JOIN sessions ON sessions.id = messages.session_id"
            f" WHERE chat_messages_fts MATCH ? AND {visible_chats}"
            " ORDER BY chat_messages_fts.rank",
            (MATCH_START, MATCH_END, f"content : ({words})"),
        )
    ) as matches:
        for session_id, snippet in matches:
            snippets[session_id] = snippets.get(session_id) or snippet
            if len(snippets) == limit:
                break
    return snippets
