"""What a run's memory saves were learned from (`atlas.memory.daily.Said`)
(docs/adr/2026-10-30-who-may-change-memory.md)."""

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime

from atlas.config import rep_timezone
from atlas.memory.daily import Said, Where
from atlas.memory.evidence import TeammateAuthor
from atlas.store import observations, tasks, teammates
from atlas.store.run_kind import DISCUSSIONS, started_by_the_user

type Clock = Callable[[], datetime]

_HEARD_IN: dict[str, Where] = {
    "mail.changed": "email",
    "graph.mail": "email",
    "slack.thread": "slack",
    "graph.teams": "message",
    "google.chat": "message",
    "device.imessage": "message",
    "custom.webhook": "message",
}


def said_in_task(
    database: sqlite3.Connection, task: tasks.Task, clock: Clock
) -> Callable[[], Said | None]:
    """What a save `task`'s run makes is learned from, asked at each save."""

    def said() -> Said | None:
        root = tasks.root(database, task)
        if not started_by_the_user(database, task):
            return _heard(database, root, clock)
        where: Where = "chat"
        if root.toolset in DISCUSSIONS:
            where = "card_discussion"
        elif root.trigger == "compose":
            where = "compose"
        return _newest_words(database, root.session_id, where, clock)

    return said


def _author(database: sqlite3.Connection, session_id: str) -> TeammateAuthor:
    tm = teammates.find_by_session(database, session_id)
    return TeammateAuthor(tm.id, tm.name) if tm is not None else TeammateAuthor()


def _heard(database: sqlite3.Connection, root: tasks.Task, clock: Clock) -> Said:
    source, heard_from = observations.sender_of(database, root.id) or ("", None)
    return Said(
        _HEARD_IN.get(source, "atlas_work"),
        "",
        str(root.message_id),
        root.session_id,
        _now(clock),
        "heard",
        heard_from,
        author=_author(database, root.session_id),
    )


def _newest_words(
    database: sqlite3.Connection, session_id: str, where: Where, clock: Clock
) -> Said | None:
    row = database.execute(
        "SELECT id,content,created_at FROM messages WHERE session_id=?"
        " AND role='user' AND summary=0"
        " AND COALESCE(json_extract(display_metadata,'$.from_atlas'),0)=0"
        " ORDER BY id DESC LIMIT 1",
        (session_id,),
    ).fetchone()
    if row is None:
        return None
    return Said(
        where,
        str(row[1]),
        str(row[0]),
        session_id,
        datetime.fromtimestamp(float(row[2]), rep_timezone() or UTC),
        author=_author(database, session_id),
    )


def _now(clock: Clock) -> datetime:
    return clock().astimezone(rep_timezone() or UTC)
