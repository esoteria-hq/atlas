"""The memory upkeep's records: its job (`memory.upkeep`, hourly, which the engine runs), how far it
has read each session the user's own words started, and the messages past that
(.scratch/atlas-memory/spec.md, Memory upkeep), and how far it has read the Glances (its own mark,
a Glance's `seq`, which Forget everything keeps: a `seq` is never reused). Progress only moves
forward, so a pass that dies before recording it is read again by the next, never skipped. While
Forget everything runs no run starts (`store.forget_hold`), and the run going is cut off
(`cut_off`), so it finds it is no longer running (`jobs.still_running`) and keeps nothing of what
was just forgotten."""

import sqlite3
from collections.abc import Collection, Generator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import Literal

from atlas.store import jobs
from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step
from atlas.store.question_steps import SEND_TO_USER

# The upkeep's job: a built-in one, its id its kind.
JOB = "memory.upkeep"
# What a run Forget everything cut off says.
FORGOTTEN_DURING = "Forget everything ran during it"

# Where the user said it: their chat, Compose, or their discussion of one of Atlas's cards.
type Where = Literal["chat", "compose", "card_discussion"]

# A message is read when it is shown in its session: not edited away, compression's summaries
# aside (`sessions.SHOWN`).
_SHOWN = "((m.active = 1 OR m.compacted = 1) AND m.summary = 0)"
# What Atlas said to the user, as the chat list tells it (`chat_list`): its words with no call to
# make, never those a run that talks only through SendToUser kept to itself, or the result of a
# SendToUser call that sent
# (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
_SAID_BY_ATLAS = (
    "((m.role = 'assistant' AND m.tool_calls IS NULL AND m.content <> ''"
    " AND (COALESCE(json_extract(m.chat_display_metadata, '$.private'), 0) = 0"
    "  OR json_extract(m.chat_display_metadata, '$.sent') = 1))"
    f" OR (m.role = 'tool' AND m.tool_name = '{SEND_TO_USER}' AND json_valid(m.content)"
    "  AND json_extract(m.content, '$.sent') = 1))"
)
# The words a SendToUser call sent, read from the call its result `m` answers.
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
    """A message past the upkeep's progress: the user's own words, or the start of Atlas's reply
    beside them (`by` "atlas"), with where and when it was said."""

    id: int
    session_id: str
    by: Literal["user", "atlas"]
    words: str
    at: float
    where: Where


@contextmanager
def cut_off(database: sqlite3.Connection, *, now: float) -> Generator[None]:
    """Forget everything's part for the upkeep: the run going cut off (`jobs.cut_off_run`), which
    then keeps nothing, and the upkeep due again once it ends (`release`)."""
    jobs.cut_off_run(database, JOB, now=now, error=FORGOTTEN_DURING)
    try:
        yield
    finally:
        release(database, now=now)


def release(database: sqlite3.Connection, *, now: float) -> None:
    """The upkeep due again, its progress as it is: Forget everything ended, or stopped short."""
    jobs.set_due_now(database, JOB, now=now)


def checked_at(database: sqlite3.Connection) -> float | None:
    """When the upkeep last looked for something new (its job's last run); None before it ever
    did."""
    return jobs.last_started(database, JOB)


def next_at(database: sqlite3.Connection) -> float:
    """When the upkeep looks next: its job's next run."""
    return jobs.find_job(database, JOB).next_run_at


def new_messages(
    database: sqlite3.Connection, discussions: Collection[str], *, budget: int, reply_chars: int
) -> list[NewMessage]:
    """The messages past each session's progress, oldest first, in every session the user's own
    words started (a root task their chat or Compose began, or their discussion of a card, told by
    its toolset among `discussions`): the user's own words, never Atlas's carried into a chat,
    and what Atlas said to them (`_SAID_BY_ATLAS`), each reply's first `reply_chars` characters.
    Stops once their words pass `budget` characters, after a whole message, so the rest waits for
    the next pass."""
    marks = ",".join("?" * len(discussions))
    # Read a row at a time: a backlog past the budget is never loaded.
    rows = database.execute(
        "WITH own AS ("
        " SELECT s.id, s.source, EXISTS (SELECT 1 FROM tasks t WHERE t.session_id = s.id"
        f"  AND t.parent_id IS NULL AND t.toolset IN ({marks})) AS discussion"
        " FROM sessions s WHERE EXISTS (SELECT 1 FROM tasks t WHERE t.session_id = s.id"
        "  AND t.parent_id IS NULL"
        f"  AND (t.trigger IN ('chat', 'compose') OR t.toolset IN ({marks}))))"
        " SELECT m.id, m.session_id, m.role,"
        f" CASE WHEN m.role = 'tool' THEN {_SENT_WORDS} ELSE m.content END,"
        " m.created_at, own.source, own.discussion"
        " FROM messages m JOIN own ON own.id = m.session_id"
        " LEFT JOIN memory_upkeep_read r ON r.session_id = m.session_id"
        f" WHERE m.id > COALESCE(r.read_to, 0) AND {_SHOWN} AND ("
        "  (m.role = 'user' AND COALESCE(json_extract(m.display_metadata, '$.from_atlas'), 0) = 0)"
        f"  OR {_SAID_BY_ATLAS})"
        " ORDER BY m.id",
        (*discussions, *discussions),
    )
    found: list[NewMessage] = []
    used = 0
    with closing(rows):
        for id_, session_id, role, said, at, source, discussion in rows:
            by: Literal["user", "atlas"] = "user" if role == "user" else "atlas"
            if not isinstance(said, str) or not said:
                continue  # a SendToUser that sent a file or a question alone
            words = said if by == "user" else said[:reply_chars]
            if found and used + len(words) > budget:
                break
            used += len(words)
            where: Where = (
                "card_discussion" if discussion else "compose" if source == "compose" else "chat"
            )
            found.append(NewMessage(int(id_), str(session_id), by, words, float(at), where))
    return found


def exists(database: sqlite3.Connection, message_id: int) -> bool:
    """Whether the message is still kept: a chat the user deleted, or Forget everything, takes
    its messages."""
    row = database.execute("SELECT 1 FROM messages WHERE id = ?", (message_id,)).fetchone()
    return row is not None


def mark_read(database: sqlite3.Connection, read_to: Mapping[str, int], now: float) -> None:
    """Each session read up to its message in `read_to`; progress never moves back. A session
    deleted meanwhile is skipped."""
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
    """The `seq` of the last Glance the upkeep has learned from; 0 before it read any."""
    row = database.execute("SELECT read_to FROM memory_upkeep_glances WHERE id = 1").fetchone()
    return 0 if row is None else int(row[0])


def mark_glances_read(database: sqlite3.Connection, read_to: int, now: float) -> None:
    """Glances read up to `read_to` (a `seq`); the mark never moves back."""
    with transaction(database):
        database.execute(
            "INSERT INTO memory_upkeep_glances (id, read_to, read_at) VALUES (1, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET"
            " read_to = MAX(read_to, excluded.read_to), read_at = excluded.read_at",
            (read_to, now),
        )


def forget_all(database: sqlite3.Connection, *, now: float) -> None:
    """Forget everything: the upkeep's progress goes, and it is due again to read from the
    start."""
    with transaction(database):
        database.execute("DELETE FROM memory_upkeep_read")
    release(database, now=now)


# Its progress last, while Forget everything holds new work (`forget_hold.holding`) and has the
# run going cut off (`cut_off`).
FORGETTING = (
    Step(
        "memory upkeep",
        Phase.AFTER_EVERY_RUN,
        lambda forgetting: forget_all(forgetting.database, now=forgetting.now),
    ),
)
