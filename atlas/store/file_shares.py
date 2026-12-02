"""Shares of the user's files and Canvases (.scratch/files-and-documents/issues/20 and 21): a file
or Canvas is private until the user shares it, with named people or as a link that ends. A share
opens while it is neither revoked nor past its end; revoking one stops it at once. Its link's last
part is `<profile>.<random>`, as an admin link's is (`atlas.sign_in_return`)."""

import json
import secrets
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal

from atlas.store import canvases

type ShareKind = Literal["people", "link"]
type Sharing = Literal["private", "named people", "a link"]

DAY = 86_400.0
# The longest a link may stay open; a link that never ends is never made. The wire's
# `ShareCreateParams` holds the same bound.
MOST_DAYS = 90


class Refused(ValueError):
    """A share that isn't made, with the words why."""


@dataclass(frozen=True)
class Target:
    """What a share is of: a file, or a Canvas (which opens at its newest version)."""

    file_id: str | None
    canvas_id: str | None


def target_of(database: sqlite3.Connection, file_id: str) -> Target:
    """What sharing the published file `file_id` shares: the Canvas when it is one of a Canvas's
    versions, so the share follows its newer versions; else the file."""
    version = canvases.of_file(database, file_id)
    return Target(None, version.canvas_id) if version else Target(file_id, None)


@dataclass(frozen=True)
class Share:
    id: str
    file_id: str | None
    canvas_id: str | None
    kind: ShareKind
    people: list[str]
    token: str
    created_at: float
    expires_at: float | None
    revoked_at: float | None

    def opens_at(self, now: float) -> bool:
        return self.revoked_at is None and (self.expires_at is None or now < self.expires_at)

    def lets_in(self, viewer: str | None, now: float) -> bool:
        """Whether `viewer` (the email the website's sign-in proved, None when nobody signed in)
        may open it now: anyone with a link, only its people otherwise."""
        if not self.opens_at(now):
            return False
        if self.kind == "link":
            return True
        return viewer is not None and viewer.casefold() in {p.casefold() for p in self.people}


def make(
    database: sqlite3.Connection,
    profile: str,
    target: Target,
    *,
    people: list[str],
    expires_in_days: int | None,
    now: float,
) -> Share:
    """A new share of the file or Canvas: with `people` when given, else a link that ends in
    `expires_in_days`. Raises `Refused` for a link that never ends or a person who isn't an email.
    """
    people = [person.strip() for person in people]
    for person in people:
        if "@" not in person or len(person) > 254:
            raise Refused(f"{person!r} isn't an email.")
    if expires_in_days is not None and not 1 <= expires_in_days <= MOST_DAYS:
        raise Refused(f"A link ends within 1 to {MOST_DAYS} days.")
    if not people and expires_in_days is None:
        raise Refused("A link needs expires_in_days: a link that never ends isn't made.")
    share_id = uuid.uuid4().hex
    kind: ShareKind = "people" if people else "link"
    database.execute(
        "INSERT INTO file_shares(id,file_id,canvas_id,kind,people,token,created_at,expires_at) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (
            share_id,
            target.file_id,
            target.canvas_id,
            kind,
            json.dumps(people),
            f"{profile}.{secrets.token_hex(32)}",
            now,
            now + expires_in_days * DAY if expires_in_days else None,
        ),
    )
    found = find(database, share_id)
    assert found is not None
    return found


def find(database: sqlite3.Connection, share_id: str) -> Share | None:
    row = database.execute(f"{_SELECT} WHERE id=?", (share_id,)).fetchone()
    return _share(row) if row else None


def by_token(database: sqlite3.Connection, token: str) -> Share | None:
    row = database.execute(f"{_SELECT} WHERE token=?", (token,)).fetchone()
    return _share(row) if row else None


def of(database: sqlite3.Connection, target: Target) -> list[Share]:
    """Every share of the file or Canvas, revoked and ended ones too, the newest first."""
    rows = database.execute(
        f"{_SELECT} WHERE file_id IS ? AND canvas_id IS ? ORDER BY created_at DESC, rowid DESC",
        (target.file_id, target.canvas_id),
    ).fetchall()
    return [_share(row) for row in rows]


def sharing_of(database: sqlite3.Connection, target: Target, now: float) -> Sharing:
    """Who can open it now, besides the user: nobody, the people named, or anyone with a link."""
    open_now = [share for share in of(database, target) if share.opens_at(now)]
    if any(share.kind == "link" for share in open_now):
        return "a link"
    return "named people" if open_now else "private"


def revoke(database: sqlite3.Connection, share_id: str, now: float) -> bool:
    """Stops the share at once; False when there is none, or it was revoked already."""
    changed = database.execute(
        "UPDATE file_shares SET revoked_at=? WHERE id=? AND revoked_at IS NULL", (now, share_id)
    ).rowcount
    return changed > 0


_SELECT = (
    "SELECT id,file_id,canvas_id,kind,people,token,created_at,expires_at,revoked_at "
    "FROM file_shares"
)


def _share(row: tuple[object, ...]) -> Share:
    share_id, file_id, canvas_id, kind, people, token, created, expires, revoked = row
    assert kind in ("people", "link")
    return Share(
        str(share_id),
        str(file_id) if file_id is not None else None,
        str(canvas_id) if canvas_id is not None else None,
        kind,
        [str(p) for p in json.loads(str(people))],
        str(token),
        float(str(created)),
        float(str(expires)) if expires is not None else None,
        float(str(revoked)) if revoked is not None else None,
    )
