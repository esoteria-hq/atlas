"""The session's Notepad: pages of Atlas's own notes, kept as rows in the profile's database and
read or replaced whole, each write moving the page's revision
(docs/adr/2026-10-14-the-notepad-lives-on-the-server.md)."""

import re
import sqlite3
from dataclasses import dataclass

from atlas.source_refs import SourceRef, inherit_sources, read_sources, sources_json
from atlas.store import saved_results
from atlas.store.db import transaction
from atlas.text_security import redact

# The folder the Notepad shows as, and a page's name in it: lowercase letters, digits and dashes,
# as saved results are named.
FOLDER = "notepad/"
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,80}")


class Changed(Exception):
    """The page isn't at the revision the writer last saw: another writer changed or made it."""


class TooLarge(Exception):
    """A write would take the session's Notepad past its limit; the message tells the model."""


@dataclass(frozen=True)
class Page:
    name: str
    text: str
    revision: int
    source_refs: tuple[SourceRef, ...] = ()

    @property
    def lines(self) -> tuple[str, ...]:
        """The page's lines as saved results' are read: a last line break ends the last line, and
        a line longer than `saved_results.LINE_CHARS` is wrapped, so every part can be read."""
        return tuple(saved_results.wrapped(self.text))


def page(database: sqlite3.Connection, session_id: str, name: str) -> Page | None:
    """The session's page called `name`, or None when it has none."""
    row = database.execute(
        "SELECT name,text,revision,source_refs FROM notepad_pages WHERE session_id=? AND name=?",
        (session_id, name),
    ).fetchone()
    if row is None:
        return None
    references = read_sources(row[3])
    inherit_sources(references)
    return Page(row[0], row[1], row[2], references)


def path(name: str) -> str:
    """The path a page shows as: `notepad/<name>.md`."""
    return f"{FOLDER}{name}.md"


def sizes(database: sqlite3.Connection, session_id: str) -> list[dict[str, object]]:
    """Each of the session's pages by the path it shows as, with its size in UTF-8 bytes."""
    rows = database.execute(
        "SELECT name,length(CAST(text AS BLOB)) FROM notepad_pages WHERE session_id=?"
        " ORDER BY name",
        (session_id,),
    ).fetchall()
    return [{"path": path(name), "bytes": size} for name, size in rows]


def last_read(database: sqlite3.Connection, task_id: str, name: str) -> int | None:
    """The revision of the page the task last read whole or wrote, None when it hasn't."""
    row = database.execute(
        "SELECT revision FROM notepad_reads WHERE task_id=? AND name=?", (task_id, name)
    ).fetchone()
    return row[0] if row else None


def record_read(database: sqlite3.Connection, task_id: str, name: str, revision: int) -> None:
    """Record that the task read the page whole, or wrote it, at `revision`."""
    with transaction(database):
        database.execute(
            "INSERT INTO notepad_reads (task_id,name,revision) VALUES (?,?,?)"
            " ON CONFLICT (task_id,name) DO UPDATE SET revision=excluded.revision",
            (task_id, name, revision),
        )


def names(database: sqlite3.Connection, session_id: str) -> list[str]:
    """The session's pages, by name."""
    rows = database.execute(
        "SELECT name FROM notepad_pages WHERE session_id=? ORDER BY name", (session_id,)
    ).fetchall()
    return [row[0] for row in rows]


def write(
    database: sqlite3.Connection,
    session_id: str,
    name: str,
    text: str,
    *,
    now: float,
    most_bytes: int,
    expected: int | None,
    source_refs: tuple[SourceRef, ...] = (),
) -> Page:
    """Make the page or replace it whole, recognizable credentials redacted; its revision moves
    either way. `expected` is the revision the writer last saw, None when it saw no page. Raises
    Changed when the page isn't at `expected`, and TooLarge when the session's pages would then
    hold more than `most_bytes`; either changes nothing."""
    text = redact(text)
    with transaction(database):
        current = page(database, session_id, name)
        if (current.revision if current else None) != expected:
            raise Changed
        held, replaced = database.execute(
            "SELECT coalesce(sum(length(CAST(text AS BLOB))),0),"
            " coalesce(sum(CASE WHEN name=? THEN length(CAST(text AS BLOB)) END),0)"
            " FROM notepad_pages WHERE session_id=?",
            (name, session_id),
        ).fetchone()
        after = held - replaced + len(text.encode())
        if after > most_bytes:
            raise TooLarge(
                f"The Notepad would hold {after:,} bytes, past its {most_bytes:,}-byte limit (it"
                f" holds {held:,} now): shorten pages or merge them with EditFile, then write"
                " again."
            )
        database.execute(
            "INSERT INTO notepad_pages (session_id,name,text,revision,updated_at,source_refs)"
            " VALUES (?,?,?,1,?,?) ON CONFLICT (session_id,name) DO UPDATE SET"
            " text=excluded.text,revision=revision+1,updated_at=excluded.updated_at,"
            " source_refs=excluded.source_refs",
            (session_id, name, text, now, sources_json(source_refs)),
        )
    written = page(database, session_id, name)
    assert written is not None, "the page was just written"
    return written
