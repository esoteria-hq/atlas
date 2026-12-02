"""What a run's memory saves were learned from (`atlas.memory.daily.Said`): the newest message
the user wrote in the session their own words started, its id, where (chat, Compose, their
discussion of a card) and when on the engine's clock, in the user's time zone.

The code picks the message, never the model: a save is learned from the user's newest message
in the work's root session (a Subagent's is its parent's) at the moment it is saved, Atlas's own
words carried into a chat aside. Work someone else's message started (a Wake-up, a round, a
routine's run, news Atlas carries into a chat) is learned from the message it began with, heard,
not yet kept: where it came from (an email, Slack, another message, else Atlas's own work) and who
wrote it when the change names a sender. Its words are left empty here: that first message is
Atlas's own account of the change, never quoted, and the save itself names the other person's
words, which UpdateMemory checks against what the run read (`atlas.tools.heard_words`;
docs/adr/2026-10-30-who-may-change-memory.md).
"""

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime

from atlas.config import rep_timezone
from atlas.memory.daily import Said, Where
from atlas.store import observations, tasks
from atlas.store.run_kind import DISCUSSIONS, started_by_the_user

type Clock = Callable[[], datetime]

# Where a change's source says someone else's words came from; any other source is Atlas's own
# work.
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


def _heard(database: sqlite3.Connection, root: tasks.Task, clock: Clock) -> Said:
    """The message `root`'s work began with, heard from whoever wrote it; no words yet."""
    source, heard_from = observations.sender_of(database, root.id) or ("", None)
    return Said(
        _HEARD_IN.get(source, "atlas_work"),
        "",
        str(root.message_id),
        root.session_id,
        _now(clock),
        "heard",
        heard_from,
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
    )


def _now(clock: Clock) -> datetime:
    return clock().astimezone(rep_timezone() or UTC)
