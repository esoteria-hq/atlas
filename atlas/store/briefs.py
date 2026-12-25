"""Retained brief editions, occurrence deduplication, document read stamps, and a write-up's
rewrites set aside when they fail."""

import json
import re
import sqlite3
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal, cast

from atlas.store import meetings, notifications, rolodex_pages, waits, watched_stuck_cards
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS
from atlas.store.rolodex_top_block import PAGE_LINK

_NAMES = {"morning": "morning brief", "pre": "brief", "post": "write-up"}


def occurrence(database: sqlite3.Connection, kind: str, key: str) -> dict[str, Any] | None:
    row = database.execute(
        "SELECT id,task_id FROM briefs WHERE kind=? AND occurrence=?", (kind, key)
    ).fetchone()
    return {"id": row[0], "task_id": row[1]} if row else None


def get(database: sqlite3.Connection, identity: str) -> dict[str, Any] | None:
    cursor = database.execute(
        (
            "SELECT "
            "id,kind,title,for_date,created_at,meeting_id,starts_at,task_id,"
            "skill_id,skill_version,body,read_at"
            " FROM briefs WHERE id=? AND stale=0"
        ),
        (identity,),
    )
    row = cursor.fetchone()
    return dict(zip((c[0] for c in cursor.description), row, strict=True)) if row else None


def kind_of_run(database: sqlite3.Connection, task_id: str) -> str | None:
    """None for a run that writes no brief."""
    row = database.execute(
        "SELECT kind FROM briefs WHERE task_id=? AND stale=0", (task_id,)
    ).fetchone()
    return str(row[0]) if row else None


def meeting_titles(database: sqlite3.Connection, identities: Sequence[str]) -> dict[str, str]:
    """The name of the meeting each brief is about, as its title gives it, by brief id; none for a
    morning brief and one written without a meeting."""
    marks = ",".join("?" * len(identities))
    rows = database.execute(
        f"SELECT id, meeting_title FROM briefs WHERE id IN ({marks}) AND meeting_title IS NOT NULL",
        tuple(identities),
    )
    return {str(identity): str(title) for identity, title in rows}


def title_by_headline(database: sqlite3.Connection, task_id: str, headline: str) -> None:
    """A meeting's brief keeps its meeting's name."""
    with transaction(database):
        database.execute(
            "UPDATE briefs SET title=? WHERE task_id=? AND kind='morning' AND stale=0",
            (headline, task_id),
        )


def documents(database: sqlite3.Connection, meeting_id: str | None = None) -> list[dict[str, Any]]:
    rows = database.execute(
        "SELECT id FROM briefs WHERE stale=0 AND body!='' AND NOT (kind='pre' AND id IN"
        " (SELECT replaces FROM briefs WHERE replaces IS NOT NULL AND stale=0 AND body!='')) "
        + ("AND meeting_id=? " if meeting_id else "")
        + "ORDER BY created_at DESC,rowid DESC LIMIT 200",
        (meeting_id,) if meeting_id else (),
    )
    return [doc for row in rows if (doc := get(database, row[0]))]


WRITE_UP_STAYS = 86400.0
_STILL_ON_HOME = 4 * 86400.0


def off_home(database: sqlite3.Connection, now: float) -> set[str]:
    """A pre-meeting brief leaves once a newer one is written or its meeting changed or ended; a
    write-up a day after it was made."""
    rows = database.execute(
        "SELECT b.task_id,b.kind,b.created_at,b.stale,m.snapshot,b.id IN (SELECT replaces FROM "
        "briefs WHERE replaces IS NOT NULL AND stale=0 AND body!='') FROM briefs b LEFT JOIN "
        "meetings m ON m.id=b.meeting_id WHERE b.kind IN ('pre','post') AND b.created_at>=?",
        (now - _STILL_ON_HOME,),
    ).fetchall()
    gone: set[str] = set()
    for task_id, kind, created_at, stale, snapshot, replaced in rows:
        if kind == "post":
            if now - created_at >= WRITE_UP_STAYS:
                gone.add(task_id)
        elif stale or replaced or _ended(snapshot, now):
            gone.add(task_id)
    return gone


def prepared(database: sqlite3.Connection, connection_id: str, event_id: str) -> bool:
    """Found by the connection its meeting is read through now, one that reconnected included."""
    return (
        database.execute(
            "SELECT 1 FROM briefs b JOIN meetings m ON m.id=b.meeting_id WHERE b.kind='pre' "
            f"AND b.stale=0 AND m.event_id=? AND {meetings.READ_THROUGH}=? LIMIT 1",
            (event_id, connection_id),
        ).fetchone()
        is not None
    )


def _ended(snapshot: str | None, now: float) -> bool:
    end = json.loads(snapshot).get("end") if snapshot else None
    return isinstance(end, str) and datetime.fromisoformat(end).timestamp() <= now


_LEADING_MARK = re.compile(r"^(?:[-*+>]\s+|\d+[.)]\s+)+")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_EMPHASIS = re.compile(r"(\*\*|__|\*|`)")


type BriefState = Literal["ready", "drafting", "failed", "absent"]


def on_its_way(body: str, status: str, wait: str | None) -> bool:
    """A brief stuck, paused or waiting on the user isn't, so asking for it again writes a fresh
    one."""
    resumes = wait in waits.ENDS_BY_ITSELF
    return not body and (status in TASKS.group("going") or status == "waiting" and resumes)


def state(body: str, status: str, wait: str | None) -> BriefState:
    if body:
        return "ready"
    if on_its_way(body, status, wait) or (
        status == "waiting" and waits.need(wait) in {"approval", "question"}
    ):
        return "drafting"
    return "failed" if status in TASKS.group("failed_or_waiting") else "absent"


def newest_pre(database: sqlite3.Connection, meeting_id: str) -> tuple[str, bool] | None:
    """None when it has none."""
    row = database.execute(
        "SELECT b.id, b.body, t.status, t.wait_reason FROM briefs b"
        " JOIN tasks t ON t.id = b.task_id WHERE b.meeting_id = ? AND b.kind = 'pre'"
        " AND b.stale = 0 AND b.refused = 0 ORDER BY b.created_at DESC, b.rowid DESC LIMIT 1",
        (meeting_id,),
    ).fetchone()
    return (row[0], on_its_way(row[1], row[2], row[3])) if row else None


def last_given(database: sqlite3.Connection, meeting: dict[str, Any]) -> dict[str, Any] | None:
    """Never one the Coordinator dropped; None for a meeting that hasn't met before."""
    people = _people(meeting)
    start = datetime.fromisoformat(str(meeting["start"]))
    rows = database.execute(
        "SELECT b.id, b.starts_at, m.snapshot FROM briefs b JOIN meetings m ON m.id = b.meeting_id"
        " WHERE b.kind = 'pre' AND b.stale = 0 AND b.refused = 0 AND b.body != ''"
        " AND b.meeting_id != ? AND b.starts_at IS NOT NULL AND b.task_id NOT IN"
        " (SELECT task_id FROM coordinator_reports WHERE decision = 'drop')"
        " ORDER BY b.created_at DESC, b.rowid DESC LIMIT 200",
        (meeting["id"],),
    ).fetchall()
    for identity, starts_at, snapshot in rows:
        earlier = json.loads(snapshot)
        if (
            earlier.get("title") == meeting.get("title")
            and _people(earlier) == people
            and datetime.fromisoformat(starts_at) < start
        ):
            return get(database, identity)
    return None


def set_against_last_time(database: sqlite3.Connection, task_id: str) -> bool:
    row = database.execute(
        "SELECT m.snapshot FROM briefs b JOIN meetings m ON m.id = b.meeting_id"
        " WHERE b.task_id = ? AND b.kind = 'pre' AND b.stale = 0",
        (task_id,),
    ).fetchone()
    return row is not None and last_given(database, json.loads(row[0])) is not None


def _people(meeting: dict[str, Any]) -> list[str]:
    attendees = cast(list[object], meeting.get("attendees") or [])
    return sorted(str(each).lower() for each in attendees)


def plain(line: str) -> str:
    return _EMPHASIS.sub("", _LINK.sub(r"\1", _LEADING_MARK.sub("", line.strip()))).strip()


def summary(doc: dict[str, Any]) -> dict[str, Any]:
    preview = next(
        (
            words
            for line in doc["body"].splitlines()
            if line.strip() and not line.startswith("#") and (words := plain(line))
        ),
        "",
    )
    return {**{k: v for k, v in doc.items() if k != "body"}, "preview": preview}


_PAGE = PAGE_LINK
_NOTE = r"raw/[0-9]{4}/[0-9]{2}/[a-z0-9][a-z0-9._-]*\.md"
_WIKI_LINK = re.compile(r"\[\[(" + _PAGE + r")(?:\|([^\]\n]*))?\]\]")
_PAGE_LINK = re.compile(r"\[([^\[\]\n]+)\]\((?:" + _PAGE + r"\.md|" + _NOTE + r")\)")
_CITED = re.compile(
    r"[ \t]*[\[(][^\[\]()\n]*\b(?:" + _PAGE + r"\.md|" + _NOTE + r")[^\[\]()\n]*[\])]"
)
_BARE_PAGE = re.compile(r"\b(" + _PAGE + r")\.md\b")
_BARE_NOTE = re.compile(r"[ \t]*\b" + _NOTE)


def _without_rolodex_paths(body: str) -> str:
    body = _WIKI_LINK.sub(lambda m: m.group(2) or _page_name(m.group(1)), body)
    body = _CITED.sub("", _PAGE_LINK.sub(lambda m: m.group(1), body))
    return _BARE_NOTE.sub("", _BARE_PAGE.sub(lambda m: _page_name(m.group(1)), body))


def _page_name(path: str) -> str:
    page = rolodex_pages.indexed(f"{path}.md")
    return page.name if page else path.split("/", 1)[1].replace("-", " ").title()


_WRITTEN = "(t.status='completed' OR (t.status='waiting' AND t.wait_reason='approval'))"


def publish(database: sqlite3.Connection) -> None:
    """Recoverable after a crash without a second model run; a brief whose draft still waits on
    its card is published too (docs/adr/2026-11-04-built-in-briefs-get-a-routines-tools.md)."""
    failed = database.execute(
        "SELECT b.id FROM briefs b CROSS JOIN tasks t ON t.id=b.task_id "
        "WHERE b.replaces IS NOT NULL AND b.body='' AND b.stale=0 "
        f"AND (t.status IN {TASKS.sql('not_done')}"
        " OR (t.status='completed' AND t.result=''))"
    ).fetchall()
    if failed:
        with transaction(database):
            database.executemany("UPDATE briefs SET stale=1 WHERE id=?", failed)
    if not database.execute(
        "SELECT 1 FROM briefs b CROSS JOIN tasks t ON t.id=b.task_id WHERE "
        f"b.body='' AND b.stale=0 AND {_WRITTEN} AND t.result!=''"
        " LIMIT 1"
    ).fetchone():
        return
    with transaction(database):
        finished = database.execute(
            "SELECT b.id,t.result FROM briefs b CROSS JOIN tasks t ON t.id=b.task_id WHERE "
            f"b.body='' AND b.stale=0 AND {_WRITTEN} AND t.result!=''"
        ).fetchall()
        database.executemany(
            "UPDATE briefs SET body=? WHERE id=?",
            [(_without_rolodex_paths(result), identity) for identity, result in finished],
        )


def read(database: sqlite3.Connection, identity: str, now: float) -> float:
    doc = get(database, identity)
    if not doc or not doc["body"]:
        raise ValueError("That document is unavailable.")
    with transaction(database):
        database.execute(
            "UPDATE briefs SET read_at=COALESCE(read_at,?) WHERE id=?", (now, identity)
        )
    doc = get(database, identity)
    assert doc is not None
    return float(doc["read_at"])


def transcript(
    database: sqlite3.Connection, task_id: str, offset: int, length: int
) -> dict[str, Any]:
    row = database.execute(
        "SELECT transcript_json FROM briefs WHERE task_id=? AND stale=0", (task_id,)
    ).fetchone()
    if row is None or row[0] is None:
        raise ValueError("This task has no retained transcript.")
    content = str(row[0])
    if offset < 0 or not 1 <= length <= 20000 or offset > len(content):
        raise ValueError("Choose a valid transcript offset and a length of 1 to 20000 characters.")
    next_offset = min(offset + length, len(content))
    return {
        "content": content[offset:next_offset],
        "next_offset": next_offset if next_offset < len(content) else None,
        "total_characters": len(content),
    }


def expired(database: sqlite3.Connection, task_id: str, now: float) -> bool:
    row = database.execute(
        "SELECT kind,starts_at,stale FROM briefs WHERE task_id=?", (task_id,)
    ).fetchone()
    return bool(
        row
        and (
            row[2]
            or (row[0] == "pre" and row[1] and datetime.fromisoformat(row[1]).timestamp() <= now)
        )
    )


def refuse(database: sqlite3.Connection, identity: str) -> None:
    database.execute("UPDATE briefs SET refused=1 WHERE id=?", (identity,))


def stick_failed(database: sqlite3.Connection, now: float) -> None:
    """A stuck pre-meeting brief whose meeting has begun stops instead."""
    failed = database.execute(
        "SELECT b.task_id,b.kind,t.result FROM briefs b JOIN tasks t ON t.id=b.task_id "
        "WHERE b.stale=0 AND b.body='' AND b.refused=0 AND t.status='failed'"
    ).fetchall()
    for task_id, kind, result in failed:
        said = f": {result}" if result else "."
        watched_stuck_cards.stick(
            database,
            task_id,
            watched_stuck_cards.TRY_AGAIN,
            f"Atlas couldn't finish writing this {_NAMES[kind]}{said} Try again writes it now.",
            now,
        )
    begun = [
        task_id
        for task_id, starts_at in database.execute(
            "SELECT b.task_id,b.starts_at FROM briefs b JOIN tasks t ON t.id=b.task_id "
            "WHERE b.kind='pre' AND t.status='waiting' AND t.wait_reason=?",
            (watched_stuck_cards.TRY_AGAIN,),
        )
        if starts_at and datetime.fromisoformat(starts_at).timestamp() <= now
    ]
    if begun:
        from atlas.store import stuck_cards, tasks

        with transaction(database):
            for task_id in begun:
                tasks.stop(database, task_id, now=now)
                stuck_cards.clear(database, [task_id])
                notifications.settle(database, [task_id])


def stuck_edition(
    database: sqlite3.Connection, kind: str, meeting_id: str
) -> dict[str, Any] | None:
    row = database.execute(
        "SELECT b.id,b.task_id FROM briefs b JOIN tasks t ON t.id=b.task_id WHERE b.id=("
        "SELECT id FROM briefs WHERE meeting_id=? AND kind=? AND stale=0 "
        "ORDER BY created_at DESC,rowid DESC LIMIT 1) AND t.status='waiting' AND t.wait_reason=?",
        (meeting_id, kind, watched_stuck_cards.TRY_AGAIN),
    ).fetchone()
    return {"id": row[0], "task_id": row[1]} if row else None


def await_slot(database: sqlite3.Connection, occurrence: str, slot: str) -> None:
    """Only the newest slot is kept."""
    with transaction(database):
        database.execute("DELETE FROM brief_slots WHERE occurrence<>?", (occurrence,))
        database.execute(
            "INSERT OR REPLACE INTO brief_slots(occurrence,slot) VALUES(?,?)", (occurrence, slot)
        )


def missed(database: sqlite3.Connection, occurrence: str, slot: str) -> bool:
    return bool(
        database.execute(
            "SELECT 1 FROM brief_slots s WHERE s.occurrence=? AND s.slot=? AND NOT EXISTS("
            "SELECT 1 FROM briefs b WHERE b.kind='morning' AND b.occurrence=s.occurrence)",
            (occurrence, slot),
        ).fetchone()
    )
