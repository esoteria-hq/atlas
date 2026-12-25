"""The Trail's Rolodex rows: Atlas's readings into the pages and the pages they updated."""

import sqlite3
from datetime import datetime, tzinfo
from pathlib import Path

from atlas import paths
from atlas.store import rolodex_forgotten, rolodex_history, rolodex_pages
from atlas.store.lifecycles import TASKS
from atlas.store.rolodex_history import Commit
from atlas.store.trail import PEOPLE_A_DAY, By, Entry, Run

_HISTORY_LOOK_BACK = 2_000
ROLODEX = "rolodex"


def readings(database: sqlite3.Connection) -> list[Entry]:
    """One row per the user's day for the readings that went well and one for those that didn't;
    a reading still at work isn't one."""
    rows = database.execute(
        "SELECT day, ended = 'completed' AS well, COUNT(*), MAX(ended_at) FROM"
        " (SELECT r.day, coalesce(t.status, r.ended) AS ended,"
        "  coalesce(t.updated_at, r.ended_at) AS ended_at"
        "  FROM rolodex_readings r LEFT JOIN tasks t ON t.id = r.task_id)"
        f" WHERE ended IN {TASKS.sql('finished')} GROUP BY day, well"
    ).fetchall()
    return [
        Entry(
            id=f"inbox:{day}:{'ok' if well else 'failed'}",
            kind="did",
            at=float(at),
            text="Read what's new into People" if well else "Couldn't read what's new into People",
            detail=_checks(int(count), bool(well)),
            origin="inbox-sweep",
            by=By("own"),
            run=Run("success" if well else "failed", int(count)),
        )
        for day, well, count, at in rows
    ]


def page_updates(database: sqlite3.Connection, zone: tzinfo) -> list[Entry]:
    """The people's pages Atlas updated, by the user's day in `zone`: a row each for the day's
    newest few, then one row for the rest. A page gone since has no row."""
    names = rolodex_pages.names("person")
    days: dict[str, dict[str, float]] = {}
    for commit in _newest_changes():
        if commit.by != "atlas":
            continue
        at = datetime.fromisoformat(commit.at)
        day = days.setdefault(at.astimezone(zone).date().isoformat(), {})
        for path in commit.paths:
            if path in names:
                day[path] = max(day.get(path, 0.0), at.timestamp())

    def shown(path: str) -> str:
        return shown_name(database, names[path])

    entries: list[Entry] = []
    for day, updated in days.items():
        newest = sorted(updated.items(), key=lambda each: -each[1])
        entries += [
            Entry(
                id=f"rolodex:{day}:{path}",
                kind="learned",
                at=at,
                text=f"Updated {shown(path)}'s page",
                detail="In People",
                origin=ROLODEX,
            )
            for path, at in newest[:PEOPLE_A_DAY]
        ]
        rest = newest[PEOPLE_A_DAY:]
        if rest:
            entries.append(
                Entry(
                    id=f"rolodex:{day}:more",
                    kind="learned",
                    at=rest[0][1],
                    text=f"Updated {len(rest):,} more {'page' if len(rest) == 1 else 'pages'}",
                    detail=", ".join(shown(path) for path, _ in rest[:3])
                    + (" and others" if len(rest) > 3 else ""),
                    origin=ROLODEX,
                    covers=len(rest),
                )
            )
    return entries


# The folder's newest change and the changes read with it: git walks thousands of pages to list
# them, and they stay as they are until the newest one moves (a forget rewrites it too).
_read_at: tuple[Path, str, list[Commit]] | None = None


def _newest_changes() -> list[Commit]:
    global _read_at
    folder, head = paths.rolodex_dir(), rolodex_pages.head()
    if head is None:
        _read_at = None
        return []
    kept = _read_at
    if kept is not None and kept[:2] == (folder, head):
        return kept[2]
    commits = rolodex_history.history(limit=_HISTORY_LOOK_BACK)
    _read_at = (folder, head, commits)
    return commits


def shown_name(database: sqlite3.Connection, name: str) -> str:
    """The name a page called `name` is shown by, never a raw address."""
    if "@" not in name:
        return name
    address = name.strip().lower()
    if rolodex_forgotten.is_forgotten(database, address):
        return address.split("@")[0]
    row = database.execute(
        "SELECT name FROM rolodex_item_people WHERE address = ? AND name != ''"
        " AND name NOT LIKE '%@%' LIMIT 1",
        (address,),
    ).fetchone()
    return str(row[0]) if row else address.split("@")[0]


def _checks(count: int, well: bool) -> str:
    tried = "Checked" if well else "Tried"
    return f"{tried} once" if count == 1 else f"{tried} {count} times"
