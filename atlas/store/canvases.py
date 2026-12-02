"""Canvases: the user's reports, memos and dashboards Atlas builds from its kit
(.scratch/files-and-documents/issues/16). A Canvas keeps every version that compiled, the newest
shown; each version is its source, the module the compiler made of it and the published file the
chat's card shows. A write or edit that failed to compile leaves a draft beside them, which the
next edit patches; the last version that compiled keeps showing until one compiles again. A
change names the version it was made from, and is refused if another landed meanwhile."""

import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any

from atlas.store.db import transaction


@dataclass(frozen=True)
class Version:
    canvas_id: str
    version: int
    source: str
    module: str
    file_id: str
    created_at: float


@dataclass(frozen=True)
class Canvas:
    id: str
    title: str
    created_at: float
    updated_at: float
    draft: str | None
    draft_errors: list[dict[str, Any]] | None
    current: Version | None


def new(database: sqlite3.Connection, title: str, now: float) -> str:
    canvas_id = uuid.uuid4().hex
    database.execute(
        "INSERT INTO canvases(id,title,created_at,updated_at) VALUES(?,?,?,?)",
        (canvas_id, title, now, now),
    )
    return canvas_id


def find(database: sqlite3.Connection, canvas_id: str) -> Canvas | None:
    row = database.execute(
        "SELECT id,title,created_at,updated_at,draft,draft_errors FROM canvases WHERE id=?",
        (canvas_id,),
    ).fetchone()
    if row is None:
        return None
    errors = json.loads(row[5]) if row[5] else None
    return Canvas(row[0], row[1], row[2], row[3], row[4], errors, newest(database, canvas_id))


def newest(database: sqlite3.Connection, canvas_id: str) -> Version | None:
    row = database.execute(
        f"{_VERSION} WHERE canvas_id=? ORDER BY version DESC LIMIT 1", (canvas_id,)
    ).fetchone()
    return Version(*row) if row else None


def of_file(database: sqlite3.Connection, file_id: str) -> Version | None:
    """The version a published file shows."""
    row = database.execute(f"{_VERSION} WHERE file_id=?", (file_id,)).fetchone()
    return Version(*row) if row else None


def listed(database: sqlite3.Connection) -> list[Canvas]:
    """Every Canvas with a version that compiled, the most recently changed first."""
    rows = database.execute(
        "SELECT c.id FROM canvases c WHERE EXISTS "
        "(SELECT 1 FROM canvas_versions v WHERE v.canvas_id=c.id) ORDER BY c.updated_at DESC"
    ).fetchall()
    return [found for (canvas_id,) in rows if (found := find(database, canvas_id))]


def moved(database: sqlite3.Connection, canvas_id: str, after: int) -> bool:
    """Whether the newest version is no longer `after` (0 for none yet)."""
    (last,) = database.execute(
        "SELECT COALESCE(MAX(version),0) FROM canvas_versions WHERE canvas_id=?", (canvas_id,)
    ).fetchone()
    return last != after


def add_version(
    database: sqlite3.Connection,
    canvas_id: str,
    *,
    source: str,
    module: str,
    file_id: str,
    title: str,
    now: float,
) -> Version:
    """A version that compiled, newest now; the draft goes."""
    with transaction(database):
        database.execute(
            "INSERT INTO canvas_versions SELECT ?,COALESCE(MAX(version),0)+1,?,?,?,? "
            "FROM canvas_versions WHERE canvas_id=?",
            (canvas_id, source, module, file_id, now, canvas_id),
        )
        database.execute(
            "UPDATE canvases SET title=?,updated_at=?,draft=NULL,draft_errors=NULL WHERE id=?",
            (title, now, canvas_id),
        )
    version = newest(database, canvas_id)
    assert version is not None
    return version


def keep_draft(
    database: sqlite3.Connection,
    canvas_id: str,
    source: str,
    errors: list[dict[str, Any]],
    now: float,
) -> None:
    database.execute(
        "UPDATE canvases SET draft=?,draft_errors=?,updated_at=? WHERE id=?",
        (source, json.dumps(errors), now, canvas_id),
    )


_VERSION = "SELECT canvas_id,version,source,module,file_id,created_at FROM canvas_versions"
