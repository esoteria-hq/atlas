"""Each task's folder in the cloud computer's home folder, named once and kept for good
(docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md).

A chat's is `chats/<name>`, from its title the first time it uses the cloud computer, or the
first words of its first message while it has no title yet (a chat waits for the model's name); a
routine's `routines/<name>`, shared by every run; a job's or an event's the top of the home
folder (`~`). A Subagent works in its task family root's folder."""

import hashlib
import re
import sqlite3
import unicodedata
from datetime import datetime
from typing import Literal

from atlas.home_paths import CHATS, ROUTINES, TOP
from atlas.store.db import transaction
from atlas.store.sessions import LISTED_SOURCES, find_session, first_message

# The longest name a task folder is given, in characters, before any suffix.
NAME_CHARS = 60
# How much of a chat's first message names its folder while the chat has no title.
MESSAGE_CHARS = 48
# Kept in a name: letters, digits and a little punctuation; anything else becomes a space.
_UNSAFE = re.compile(r"[^\w .,()&'+-]")


def folder_of(database: sqlite3.Connection, session_id: str, *, now: datetime) -> str:
    """The session's task folder relative to the home folder, a chat's named now if it has
    none yet. A Subagent's session gets its task family root's folder."""
    session_id = _family_root(database, session_id)
    session = find_session(database, session_id)
    if session is None or session.source not in LISTED_SOURCES:
        routine = _routine_of(database, session_id)
        return TOP if routine is None else of_routine(database, *routine, now=now.timestamp())
    with transaction(database):
        named = _chat_folder(database, session_id)
        if named is not None:
            return named
        name = chat_name(database, session_id, session.title) or (
            f"chat-{now.date().isoformat()}-{hashlib.sha256(session_id.encode()).hexdigest()[:6]}"
        )
        return _claim(
            database, "task_folders", "session_id", session_id, CHATS, name, now.timestamp()
        )


def folder_if_named(database: sqlite3.Connection, session_id: str, *, now: datetime) -> str | None:
    """The session's task folder as `folder_of` gives it, except that a chat's is never named
    here: None while the chat has not used the cloud computer yet."""
    root = _family_root(database, session_id)
    session = find_session(database, root)
    if session is not None and session.source in LISTED_SOURCES:
        return _chat_folder(database, root)
    return folder_of(database, session_id, now=now)


def of_routine(database: sqlite3.Connection, routine_id: str, name: str, *, now: float) -> str:
    """The routine's task folder relative to the home folder, named from `name` now if it has
    none yet (`routine-<short id>` when nothing of `name` is safe)."""
    with transaction(database):
        row = database.execute(
            "SELECT folder FROM routine_folders WHERE routine_id = ?", (routine_id,)
        ).fetchone()
        if row is not None:
            return row[0]
        safe = safe_name(name) or f"routine-{hashlib.sha256(routine_id.encode()).hexdigest()[:6]}"
        return _claim(database, "routine_folders", "routine_id", routine_id, ROUTINES, safe, now)


def chat_name(database: sqlite3.Connection, session_id: str, title: str | None) -> str:
    """A chat's folder name: its title, or while it has none (a chat waits for the model's name)
    the first words of its first message; "" when neither leaves anything safe."""
    return safe_name(title or first_words(first_message(database, session_id)))


def first_words(text: str) -> str:
    """The first line of `text` cut at a word within `MESSAGE_CHARS`: the folder name a chat
    gets from its first message, the same as its folder had when that was its title."""
    line = " ".join(next((line for line in text.splitlines() if line.strip()), "").split())
    if len(line) <= MESSAGE_CHARS:
        return line
    cut = line[:MESSAGE_CHARS]
    space = cut.rfind(" ")
    return (cut[:space] if space > MESSAGE_CHARS // 2 else cut).rstrip(" ,.;:—-")


def safe_name(title: str) -> str:
    """`title` as a folder's name: one line of letters, digits and plain punctuation, no `..`
    and no leading dot, within `NAME_CHARS`; "" when nothing is left."""
    kept = _UNSAFE.sub(" ", unicodedata.normalize("NFC", title).replace("…", " "))
    return " ".join(kept.split())[:NAME_CHARS].strip(" .-")


def take_over(database: sqlite3.Connection, routine_id: str, folder: str, *, now: float) -> None:
    """The routine's task folder is now `folder`: an old Project's folder its one Project moved
    to, which it works in from now on."""
    with transaction(database):
        database.execute(
            "INSERT INTO routine_folders (folder, routine_id, named_at) VALUES (?, ?, ?)"
            " ON CONFLICT (routine_id) DO UPDATE SET folder = excluded.folder",
            (folder, routine_id, now),
        )


def _chat_folder(database: sqlite3.Connection, session_id: str) -> str | None:
    """The chat's task folder if it has been named; None otherwise."""
    row = database.execute(
        "SELECT folder FROM task_folders WHERE session_id = ?", (session_id,)
    ).fetchone()
    return row[0] if row else None


def _claim(
    database: sqlite3.Connection,
    table: Literal["task_folders", "routine_folders"],
    owner: Literal["session_id", "routine_id"],
    owner_id: str,
    parent: str,
    name: str,
    now: float,
) -> str:
    """In the caller's transaction: `parent/name`, or the first `parent/name (N)` not taken,
    kept for `owner_id` in `table`."""
    for number in range(10_000):
        folder = f"{parent}/{numbered(name, number)}"
        claimed = database.execute(
            f"INSERT OR IGNORE INTO {table} (folder, {owner}, named_at) VALUES (?, ?, ?)",
            (folder, owner_id, now),
        )
        if claimed.rowcount:
            return folder
    raise RuntimeError(f"No free task folder is left for {name!r}.")


def numbered(name: str, number: int) -> str:
    """`name` as the `number`th taken one is renamed: `name (N)`, `name` itself for 0. Every
    clash in the home folder is numbered this way."""
    return name if number == 0 else f"{name} ({number})"


def _family_root(database: sqlite3.Connection, session_id: str) -> str:
    """The session of the root task of the family a Subagent's session belongs to, found up its
    tasks' parents; `session_id` itself for a session whose tasks have no parent."""
    row = database.execute(
        "WITH RECURSIVE up(parent_id, session_id) AS ("
        " SELECT parent_id, session_id FROM tasks WHERE session_id = ? AND parent_id IS NOT NULL"
        " UNION SELECT t.parent_id, t.session_id FROM tasks t JOIN up ON t.id = up.parent_id)"
        " SELECT session_id FROM up WHERE parent_id IS NULL LIMIT 1",
        (session_id,),
    ).fetchone()
    return row[0] if row else session_id


def _routine_of(database: sqlite3.Connection, session_id: str) -> tuple[str, str] | None:
    """The id and name of the routine whose run the session is; None for any other session."""
    row = database.execute(
        "SELECT r.id, r.name FROM tasks t JOIN routine_runs rr ON rr.task_id = t.id"
        " JOIN routines r ON r.id = rr.routine_id WHERE t.session_id = ? LIMIT 1",
        (session_id,),
    ).fetchone()
    return (row[0], row[1]) if row else None
