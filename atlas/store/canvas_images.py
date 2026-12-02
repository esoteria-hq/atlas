"""The pictures a Canvas holds in its own store (.scratch/live-pages/issues/03), by name, so a
Canvas shows them as `asset:<name>` without reaching anything outside its page."""

import hashlib
import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Listed:
    name: str
    media_type: str
    digest: str
    size: int


def listed(database: sqlite3.Connection, canvas_id: str) -> list[Listed]:
    rows = database.execute(
        "SELECT name,media_type,digest,length(content) FROM canvas_images WHERE canvas_id=? "
        "ORDER BY created_at, name",
        (canvas_id,),
    ).fetchall()
    return [Listed(*row) for row in rows]


def content(database: sqlite3.Connection, canvas_id: str, name: str) -> tuple[str, bytes] | None:
    """The picture's media type and bytes; None when the Canvas holds none of that name."""
    row = database.execute(
        "SELECT media_type,content FROM canvas_images WHERE canvas_id=? AND name=?",
        (canvas_id, name),
    ).fetchone()
    return (row[0], bytes(row[1])) if row else None


def put(
    database: sqlite3.Connection,
    canvas_id: str,
    name: str,
    media_type: str,
    picture: bytes,
    now: float,
) -> None:
    """Keep `picture` as `name`, replacing one of that name."""
    database.execute(
        "INSERT INTO canvas_images(canvas_id,name,media_type,content,digest,created_at) "
        "VALUES(?,?,?,?,?,?) ON CONFLICT(canvas_id,name) DO UPDATE SET "
        "media_type=excluded.media_type,content=excluded.content,digest=excluded.digest",
        (canvas_id, name, media_type, picture, hashlib.sha256(picture).hexdigest(), now),
    )
