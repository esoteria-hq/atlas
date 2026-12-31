"""The memory upkeep's records: its job, how far it has read each session the user's own words
started, and how far it has read the Glances."""

import sqlite3
from collections.abc import Collection, Generator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import Literal

from atlas.memory import now_focus
from atlas.store import jobs
from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step
from atlas.store.question_steps import SEND_TO_USER
from atlas.store.sessions import shown

JOB = "memory.upkeep"
FORGOTTEN_DURING = "Forget everything ran during it"

type Where = Literal["chat", "compose", "card_discussion"]

_SHOWN = shown("m")
# What Atlas said to the user (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
_SAID_BY_ATLAS = (
    "((m.role = 'assistant' AND m.tool_calls IS NULL AND m.content <> ''"
    " AND (COALESCE(json_extract(m.chat_display_metadata, '$.private'), 0) = 0"
    "  OR json_extract(m.chat_display_metadata, '$.sent') = 1))"
    f" OR (m.role = 'tool' AND m.tool_name = '{SEND_TO_USER}' AND json_valid(m.content)"
    "  AND json_extract(m.content, '$.sent') = 1))"
)
_SENT_WORDS = (
    "(SELECT CASE WHEN json_valid(json_extract(c.value, '$.arguments'))"
    " THEN json_extract(json_extract(c.value, '$.arguments'), '$.content') END"
    " FROM messages a, json_each(a.tool_calls) c"
    " WHERE a.session_id = m.session_id AND a.id < m.id AND a.role = 'assistant'"
    "  AND json_extract(c.value, '$.call_id') = m.tool_call_id"
    " ORDER BY a.id DESC LIMIT 1)"
)


@dataclass(frozen=True)
class NewMessage:
    """The user's own words, or the start of Atlas's reply beside them (`by` "atlas")."""

    id: int
    session_id: str
    by: Literal["user", "atlas"]
    words: str
    at: float
    where: Where
    teammate: str | None = None
    specialist_teammate: bool = False


@contextmanager
def cut_off(database: sqlite3.Connection, *, now: float) -> Generator[None]:
    """The run going is cut off and keeps nothing; the upkeep is due again once Forget everything
    ends."""
    jobs.cut_off_run(database, JOB, now=now, error=FORGOTTEN_DURING)
    try:
        yield
    finally:
        release(database, now=now)


def release(database: sqlite3.Connection, *, now: float) -> None:
    jobs.set_due_now(database, JOB, now=now)


def checked_at(database: sqlite3.Connection) -> float | None:
    """When the upkeep's last completed pass started; None before one finished."""
    return jobs.last_completed(database, JOB)


def next_at(database: sqlite3.Connection) -> float:
    return jobs.find_job(database, JOB).next_run_at


def new_messages(
    database: sqlite3.Connection, discussions: Collection[str], *, budget: int, reply_chars: int
) -> list[NewMessage]:
    """Oldest first, each of Atlas's replies cut to `reply_chars`. Stops once the words pass
    `budget` characters, after a whole message."""
    messages, _ = new_messages_batch(database, discussions, budget=budget, reply_chars=reply_chars)
    return messages


def _collect_messages(
    rows: sqlite3.Cursor, *, budget: int, reply_chars: int
) -> tuple[list[NewMessage], bool]:
    found: list[NewMessage] = []
    used = 0
    more = False
    with closing(rows):
        for (
            id_,
            session_id,
            role,
            said,
            at,
            source,
            discussion,
            tm_name,
            tm_label,
            tm_is_primary,
        ) in rows:
            by: Literal["user", "atlas"] = "user" if role == "user" else "atlas"
            if not isinstance(said, str) or not said:
                continue
            words = said if by == "user" else said[:reply_chars]
            if found and used + len(words) > budget:
                more = True
                break
            used += len(words)
            where: Where = (
                "card_discussion" if discussion else "compose" if source == "compose" else "chat"
            )
            specialist = tm_name is not None and not bool(tm_is_primary)
            teammate = (
                (f"{tm_name} ({tm_label})" if specialist and tm_label else str(tm_name))
                if specialist
                else None
            )
            found.append(
                NewMessage(
                    int(id_),
                    str(session_id),
                    by,
                    words,
                    float(at),
                    where,
                    teammate=teammate,
                    specialist_teammate=specialist,
                )
            )
    return found, more


def new_messages_batch(
    database: sqlite3.Connection, discussions: Collection[str], *, budget: int, reply_chars: int
) -> tuple[list[NewMessage], bool]:
    """Oldest first, each of Atlas's replies cut to `reply_chars`. Returns `(messages, more)`
    where `more` is True when additional unread messages remain past `budget`."""
    marks = ",".join("?" * len(discussions))
    rows = database.execute(
        "WITH own AS MATERIALIZED ("
        " SELECT s.id, s.source,"
        f"  MAX(CASE WHEN t.toolset IN ({marks}) THEN 1 ELSE 0 END) AS discussion"
        " FROM tasks t JOIN sessions s ON s.id = t.session_id"
        " WHERE t.parent_id IS NULL"
        f"  AND (t.trigger IN ('chat', 'compose') OR t.toolset IN ({marks}))"
        " GROUP BY s.id, s.source)"
        " SELECT m.id, m.session_id, m.role,"
        f" CASE WHEN m.role = 'tool' THEN {_SENT_WORDS} ELSE m.content END,"
        " m.created_at, own.source, own.discussion,"
        " tm.name, tm.label, tm.is_primary"
        " FROM own"
        " LEFT JOIN memory_upkeep_read r ON r.session_id = own.id"
        " LEFT JOIN teammates tm ON tm.session_id = own.id AND tm.deleted = 0"
        " CROSS JOIN messages m"
        "  ON m.session_id = own.id AND m.active IN (0, 1) AND m.id > COALESCE(r.read_to, 0)"
        f" WHERE {_SHOWN} AND ("
        "  (m.role = 'user' AND COALESCE(json_extract(m.display_metadata, '$.from_atlas'), 0) = 0"
        "   AND m.handoff_json IS NULL)"
        f"  OR {_SAID_BY_ATLAS})"
        " ORDER BY m.id",
        (*discussions, *discussions),
    )
    return _collect_messages(rows, budget=budget, reply_chars=reply_chars)


def new_session_user_messages(
    database: sqlite3.Connection, session_id: str, discussions: Collection[str], *, budget: int
) -> list[NewMessage]:
    """Unread user messages in `session_id`, oldest first, stopping once words pass `budget`
    characters after a whole message."""
    marks = ",".join("?" * len(discussions))
    rows = database.execute(
        "SELECT m.id, m.session_id, m.role, m.content, m.created_at, s.source,"
        " EXISTS (SELECT 1 FROM tasks t WHERE t.session_id = s.id"
        f"  AND t.parent_id IS NULL AND t.toolset IN ({marks})) AS discussion,"
        " tm.name, tm.label, tm.is_primary"
        " FROM sessions s"
        " LEFT JOIN memory_upkeep_read r ON r.session_id = s.id"
        " LEFT JOIN teammates tm ON tm.session_id = s.id AND tm.deleted = 0"
        " CROSS JOIN messages m"
        "  ON m.session_id = s.id AND m.active IN (0, 1) AND m.id > COALESCE(r.read_to, 0)"
        " WHERE s.id = ?"
        "  AND EXISTS (SELECT 1 FROM tasks t WHERE t.session_id = s.id"
        "   AND t.parent_id IS NULL"
        f"   AND (t.trigger IN ('chat', 'compose') OR t.toolset IN ({marks})))"
        f"  AND {_SHOWN}"
        "  AND m.role = 'user'"
        "  AND COALESCE(json_extract(m.display_metadata, '$.from_atlas'), 0) = 0"
        "  AND m.handoff_json IS NULL"
        " ORDER BY m.id",
        (*discussions, session_id, *discussions),
    )
    found, _ = _collect_messages(rows, budget=budget, reply_chars=0)
    return found


def exists(database: sqlite3.Connection, message_id: int) -> bool:
    row = database.execute("SELECT 1 FROM messages WHERE id = ?", (message_id,)).fetchone()
    return row is not None


def mark_read(database: sqlite3.Connection, read_to: Mapping[str, int], now: float) -> None:
    """Progress never moves back; a session deleted meanwhile is skipped."""
    with transaction(database):
        for session_id, message_id in read_to.items():
            database.execute(
                "INSERT INTO memory_upkeep_read (session_id, read_to, read_at)"
                " SELECT ?, ?, ? WHERE EXISTS (SELECT 1 FROM sessions WHERE id = ?)"
                " ON CONFLICT (session_id) DO UPDATE SET"
                " read_to = MAX(read_to, excluded.read_to), read_at = excluded.read_at",
                (session_id, message_id, now, session_id),
            )


def glances_read_to(database: sqlite3.Connection) -> int:
    """0 before the upkeep read any Glance."""
    row = database.execute("SELECT read_to FROM memory_upkeep_glances WHERE id = 1").fetchone()
    return 0 if row is None else int(row[0])


def mark_glances_read(database: sqlite3.Connection, read_to: int, now: float) -> None:
    """The mark never moves back."""
    with transaction(database):
        database.execute(
            "INSERT INTO memory_upkeep_glances (id, read_to, read_at) VALUES (1, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET"
            " read_to = MAX(read_to, excluded.read_to), read_at = excluded.read_at",
            (read_to, now),
        )


def forget_all(database: sqlite3.Connection, *, now: float) -> None:
    with transaction(database):
        database.execute("DELETE FROM memory_upkeep_read")
    release(database, now=now)
    now_focus.forget_all()


FORGETTING = (
    Step(
        "memory upkeep",
        Phase.AFTER_EVERY_RUN,
        lambda forgetting: forget_all(forgetting.database, now=forgetting.now),
    ),
)
