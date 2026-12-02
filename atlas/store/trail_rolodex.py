"""The Trail's Rolodex rows: Atlas's readings into the pages (one row per day and outcome, from
`rolodex_readings`) and the pages they updated (from the folder's History: a row per person for a
day's newest few, then one row for the rest of that day). Only Atlas's own changes count; the
user's word is theirs, not something Atlas learned. No network and no model."""

import sqlite3
from datetime import datetime, tzinfo

from atlas.store import rolodex_forgotten, rolodex_history, rolodex_pages
from atlas.store.lifecycles import TASKS
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.trail import PEOPLE_A_DAY, By, Entry, Run

# How far back in the folder's History the Trail looks for pages Atlas updated.
_COMMITS = 2_000
# A page update's origin on the Trail, so What Atlas did sums the day's pages in words.
ROLODEX = "rolodex"


def readings(database: sqlite3.Connection) -> list[Entry]:
    """The Rolodex's readings of the user's sources: one row per the user's day for those that
    went well and one for those that didn't, with how many; a reading still at work isn't one. One
    whose task expired with Atlas's finished work counts as it ended (`ended`)."""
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
            text="Read what's new into your Rolodex"
            if well
            else "Couldn't read what's new into your Rolodex",
            detail=_checks(int(count), bool(well)),
            origin="inbox-sweep",
            by=By("own"),
            run=Run("success" if well else "failed", int(count)),
        )
        for day, well, count, at in rows
    ]


def page_updates(database: sqlite3.Connection, zone: tzinfo) -> list[Entry]:
    """The people's pages Atlas updated, by the user's day in `zone`: "Updated Priya Shah's page"
    for the day's newest few, then one row for the rest, which `covers` each of them. A person is
    named as `shown_name` names them. A page gone since has no row."""
    names = {page.path: shown_name(database, page) for page in rolodex_pages.listed("person")}
    days: dict[str, dict[str, float]] = {}
    for commit in rolodex_history.history(limit=_COMMITS):
        if commit.by != "atlas":
            continue
        at = datetime.fromisoformat(commit.at)
        day = days.setdefault(at.astimezone(zone).date().isoformat(), {})
        for path in commit.paths:
            if path in names:
                day[path] = max(day.get(path, 0.0), at.timestamp())
    entries: list[Entry] = []
    for day, updated in days.items():
        newest = sorted(updated.items(), key=lambda each: -each[1])
        entries += [
            Entry(
                id=f"rolodex:{day}:{path}",
                kind="learned",
                at=at,
                text=f"Updated {names[path]}'s page",
                detail="In your Rolodex",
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
                    detail=", ".join(names[path] for path, _ in rest[:3])
                    + (" and others" if len(rest) > 3 else ""),
                    origin=ROLODEX,
                    covers=len(rest),
                )
            )
    return entries


def shown_name(database: sqlite3.Connection, page: IndexedPage) -> str:
    """A person by their name, never a raw address (issue 76): the page's name; for a page Atlas
    named by an address, the name a message gave that address, else the address's part before
    the @, as a page Atlas makes for an address alone is named (`rolodex_people`). A forgotten
    address is never named by what a message called it."""
    if "@" not in page.name:
        return page.name
    address = page.name.strip().lower()
    if rolodex_forgotten.is_forgotten(database, address):
        return address.split("@")[0]
    row = database.execute(
        "SELECT name FROM rolodex_item_people WHERE address = ? AND name != ''"
        " AND name NOT LIKE '%@%' LIMIT 1",
        (address,),
    ).fetchone()
    return str(row[0]) if row else address.split("@")[0]


def _checks(count: int, well: bool) -> str:
    """How often Atlas read that day, in plain words."""
    tried = "Checked" if well else "Tried"
    return f"{tried} once" if count == 1 else f"{tried} {count} times"
