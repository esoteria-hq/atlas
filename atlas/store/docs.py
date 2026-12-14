"""Docs: Markdown documents the user and Atlas both edit beside the chat."""

import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal

from atlas.store import published_files
from atlas.store.db import transaction

type By = Literal["atlas", "user"]


@dataclass(frozen=True)
class Version:
    doc_id: str
    title: str
    version: int
    body: str
    by: By
    created_at: float


class Moved(Exception):
    """The Doc changed since the version a save was made from; nothing was written."""


def new(database: sqlite3.Connection, title: str, now: float) -> str:
    doc_id = uuid.uuid4().hex
    database.execute(
        "INSERT INTO docs(id,title,created_at,updated_at) VALUES(?,?,?,?)",
        (doc_id, title, now, now),
    )
    return doc_id


def newest(database: sqlite3.Connection, doc_id: str) -> Version | None:
    row = database.execute(
        "SELECT d.id,d.title,v.version,v.body,v.by,v.created_at FROM docs d "
        "JOIN doc_versions v ON v.doc_id=d.id WHERE d.id=? ORDER BY v.version DESC LIMIT 1",
        (doc_id,),
    ).fetchone()
    return Version(*row) if row else None


def version(database: sqlite3.Connection, doc_id: str, number: int) -> Version | None:
    row = database.execute(
        "SELECT d.id,d.title,v.version,v.body,v.by,v.created_at FROM docs d "
        "JOIN doc_versions v ON v.doc_id=d.id WHERE d.id=? AND v.version=?",
        (doc_id, number),
    ).fetchone()
    return Version(*row) if row else None


def versions(database: sqlite3.Connection, doc_id: str) -> list[Version]:
    rows = database.execute(
        "SELECT d.id,d.title,v.version,v.body,v.by,v.created_at FROM docs d "
        "JOIN doc_versions v ON v.doc_id=d.id WHERE d.id=? ORDER BY v.version ASC",
        (doc_id,),
    ).fetchall()
    return [Version(*row) for row in rows]


def of_file(database: sqlite3.Connection, file_id: str) -> str | None:
    row = database.execute(
        "SELECT doc_id FROM doc_versions WHERE file_id=? LIMIT 1", (file_id,)
    ).fetchone()
    return row[0] if row else None


def carry_to_files(database: sqlite3.Connection, doc_id: str) -> None:
    found = newest(database, doc_id)
    if found is None:
        return
    rows = database.execute(
        "SELECT DISTINCT file_id FROM doc_versions WHERE doc_id=? AND file_id IS NOT NULL",
        (doc_id,),
    ).fetchall()
    for (file_id,) in rows:
        published_files.rewrite_doc(database, file_id, found.body.encode())


def listed(database: sqlite3.Connection) -> list[Version]:
    """Every Doc at its newest version, the most recently changed first."""
    rows = database.execute("SELECT id FROM docs ORDER BY updated_at DESC").fetchall()
    return [found for (doc_id,) in rows if (found := newest(database, doc_id))]


def save(
    database: sqlite3.Connection,
    doc_id: str,
    *,
    body: str,
    by: By,
    after: int,
    now: float,
    title: str | None = None,
    file_id: str | None = None,
) -> int:
    """`body` as the Doc's next version, made from version `after` (0 for a new Doc). Raises
    `Moved` when the newest version isn't `after`."""
    with transaction(database):
        (last,) = database.execute(
            "SELECT COALESCE(MAX(version),0) FROM doc_versions WHERE doc_id=?", (doc_id,)
        ).fetchone()
        if last != after:
            raise Moved
        database.execute(
            "INSERT INTO doc_versions(doc_id,version,body,by,file_id,created_at) "
            "VALUES(?,?,?,?,?,?)",
            (doc_id, last + 1, body, by, file_id, now),
        )
        database.execute(
            "UPDATE docs SET updated_at=?, title=COALESCE(?,title) WHERE id=?",
            (now, title, doc_id),
        )
    return last + 1
