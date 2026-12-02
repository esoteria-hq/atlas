"""Which hidden session holds the ask-box conversation of a person's page, a Rolodex page (by its
path) or a document."""

import sqlite3
from typing import Literal

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Sessions, Step

type PageKind = Literal["person", "document", "rolodex"]


def session(database: sqlite3.Connection, kind: PageKind, page_id: str) -> str | None:
    row = database.execute(
        "SELECT session_id FROM page_asks WHERE kind=? AND page_id=?", (kind, page_id)
    ).fetchone()
    return row[0] if row else None


def bind(database: sqlite3.Connection, kind: PageKind, page_id: str, session_id: str) -> None:
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO page_asks(kind,page_id,session_id) VALUES(?,?,?)",
            (kind, page_id, session_id),
        )


def page_of(database: sqlite3.Connection, session_id: str) -> tuple[PageKind, str] | None:
    """The page owning a hidden ask session, if a person's page or a document owns it."""
    row = database.execute(
        "SELECT kind,page_id FROM page_asks WHERE session_id=?", (session_id,)
    ).fetchone()
    return (row[0], row[1]) if row else None


def sessions(database: sqlite3.Connection) -> list[str]:
    """The hidden sessions behind the ask boxes on a meeting's, a person's or a document's page:
    what the user asked there, which Forget everything forgets with their chats."""
    rows = database.execute(
        "SELECT chat_session_id FROM meetings WHERE chat_session_id IS NOT NULL"
        " UNION SELECT session_id FROM page_asks"
    ).fetchall()
    return [row[0] for row in rows]


def unbind_all(database: sqlite3.Connection) -> None:
    """Every page's ask box starts again with no conversation."""
    with transaction(database):
        database.execute("UPDATE meetings SET chat_session_id=NULL")
        database.execute("DELETE FROM page_asks")


# The ask boxes unbound after their sessions went, which `sessions` reads.
FORGETTING = (
    Sessions("page asks", sessions, the_users=True),
    Step("page asks", Phase.AFTER_THE_SESSIONS, lambda forgetting: unbind_all(forgetting.database)),
)
