"""Each person's page's Touches section, kept by code (.scratch/rolodex-every-person/spec.md,
decision 5): every email thread and meeting with them, from the envelopes of the user's mail and
calendar (`rolodex_envelopes`), newest first, a line each; a meeting held under one title more
than once is one line with how many times; a thread or meeting whose line would name anything
the user forgot (a line, a person by full name or handle, a company: `rolodex_forgotten.naming`)
gets none. Code writes it; a page the model writes keeps it
(`rolodex_pages.write`)."""

import logging
import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import cast

from atlas import config
from atlas.store import rolodex_forgotten
from atlas.store import rolodex_pages as pages
from atlas.store import rolodex_touch_section as section
from atlas.store.rolodex_pages import Change, Refused
from atlas.store.rolodex_top_block import normal_handle

logger = logging.getLogger(__name__)
# History's words for the change, the user's own (the section's name is the engine's).
_WHY = "Listed the latest emails and meetings"


def refresh(database: sqlite3.Connection) -> int:
    """Bring every person's page's Touches section up to date, in one change; how many pages it
    changed. A page that changes meanwhile is left to the next refresh."""
    accounts = dict(database.execute("SELECT id, address FROM connections").fetchall())
    forgotten = {str(handle) for (handle,) in database.execute(rolodex_forgotten.FORGOTTEN_HANDLES)}
    people = pages.listed("person")
    named = rolodex_forgotten.naming(database, [indexed.name for indexed in people])
    changes: list[Change] = []
    for indexed in people:
        listed = cast("list[object]", indexed.top.get("handles") or [])
        handles = [h for each in listed if (h := normal_handle(str(each))) not in forgotten]
        lines = [
            line
            for line in _lines(database, [h for h in handles if "@" in h], accounts)
            if not named(line)
        ]
        page = pages.read(indexed.path)
        if page is None:
            continue
        body, kept = section.split(page.text)
        wanted = (
            f"{section.HEADING}\n\n" + "".join(f"- {line}\n" for line in lines) if lines else ""
        )
        if wanted != kept:
            changes.append(Change(indexed.path, section.joined(body, wanted), page.version))
    if not changes:
        return 0
    try:
        pages.write(changes, by="atlas", why=_WHY, touches=True)
        return len(changes)
    except Refused:
        pass
    # One page refused holds up no other: each is written on its own.
    written = 0
    for change in changes:
        try:
            pages.write([change], by="atlas", why=_WHY, touches=True)
            written += 1
        except Refused as refused:
            logger.warning("the Touches of %s weren't written: %s", change.path, refused)
    return written


def _lines(
    database: sqlite3.Connection, handles: Sequence[str], accounts: dict[str, str]
) -> list[str]:
    if not handles:
        return []
    marks = ", ".join("?" for _ in handles)
    on = (
        "FROM rolodex_items i WHERE EXISTS (SELECT 1 FROM rolodex_item_people p WHERE"
        " p.connection_id = i.connection_id AND p.kind = i.kind AND p.item_id = i.item_id"
        f" AND p.address IN ({marks}))"
    )
    dated: list[tuple[float, str]] = []
    for connection_id, _thread, subject, last_at, count, sender, from_user in database.execute(
        "SELECT i.connection_id, i.thread, i.subject, max(i.at), count(*), i.sender, i.from_user"
        f" {on} AND i.kind = 'email' GROUP BY i.connection_id, i.thread",
        tuple(handles),
    ):
        last = "you" if from_user else _name(database, sender)
        messages = "1 message" if count == 1 else f"{count} messages"
        account = accounts.get(connection_id, "")
        dated.append(
            (
                last_at,
                f"{_day(last_at)} · email · “{subject}” · {messages}, last from {last} · {account}",
            )
        )
    by_title: dict[str, list[float]] = defaultdict(list)
    for subject, at in database.execute(
        # One meeting on two of the user's calendars is one meeting.
        f"SELECT DISTINCT i.subject, i.at {on} AND i.kind = 'meeting' ORDER BY i.at DESC",
        tuple(handles),
    ):
        by_title[subject].append(at)
    for title, held in by_title.items():
        if len(held) == 1:
            dated.append((held[0], f"{_day(held[0])} · meeting · “{title}”"))
        else:
            span = f"{_day(held[-1])} → {_day(held[0])}"
            dated.append(
                (held[0], f"{_day(held[0])} · meeting · “{title}” · {len(held)} times, {span}")
            )
    return [line for _, line in sorted(dated, key=lambda pair: -pair[0])]


def _name(database: sqlite3.Connection, address: str) -> str:
    row = database.execute(
        "SELECT name FROM rolodex_item_people WHERE address = ? AND name != '' LIMIT 1",
        (address,),
    ).fetchone()
    return row[0] if row else address


def _day(at: float) -> str:
    """The day `at` falls on, on the user's clock."""
    return datetime.fromtimestamp(at, config.rep_timezone() or UTC).date().isoformat()
