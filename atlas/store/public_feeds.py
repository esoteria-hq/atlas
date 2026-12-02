"""Profile-local feed identities and last successful conditional evidence."""

import sqlite3
import uuid
from dataclasses import dataclass

from atlas.store import tasks
from atlas.store.db import transaction


@dataclass(frozen=True)
class Feed:
    id: str
    url: str
    name: str
    observed_at: str | None
    etag: str | None
    last_modified: str | None
    snapshot: str | None


def list_feeds(database: sqlite3.Connection) -> list[Feed]:
    return [
        Feed(*row)
        for row in database.execute(
            "SELECT id,url,name,observed_at,etag,last_modified,snapshot FROM "
            "public_feeds ORDER BY rowid"
        )
    ]


def find(database: sqlite3.Connection, identity: str) -> Feed:
    rows = [feed for feed in list_feeds(database) if feed.id == identity]
    if not rows:
        raise ValueError("This public feed was removed or belongs to another Profile.")
    return rows[0]


def add(database: sqlite3.Connection, url: str, name: str) -> Feed:
    with transaction(database):
        database.execute(
            "INSERT INTO public_feeds(id,url,name) VALUES(?,?,?) "
            "ON CONFLICT(url) DO UPDATE SET name=excluded.name",
            (uuid.uuid4().hex, url, name),
        )
    return next(feed for feed in list_feeds(database) if feed.url == url)


def remove(database: sqlite3.Connection, identity: str) -> None:
    with transaction(database):
        database.execute("DELETE FROM public_feeds WHERE id=?", (identity,))


def observed(
    database: sqlite3.Connection,
    feed: Feed,
    task: tasks.Task,
    now: float,
    at: str,
    etag: str | None,
    modified: str | None,
    snapshot: str,
) -> None:
    with transaction(database):
        if not tasks.owned(database, task, now=now):
            raise ValueError("Feed observation lost its execution ownership.")
        if find(database, feed.id).url != feed.url:
            raise ValueError("The feed identity changed during this observation.")
        database.execute(
            "UPDATE public_feeds SET observed_at=?,etag=?,last_modified=?,snapshot=? WHERE id=?",
            (at, etag, modified, snapshot, feed.id),
        )
