"""Explicit selected repositories and retained private-work receipts, never provider tokens."""

import json
import sqlite3

from atlas.store.db import transaction


def selected(database: sqlite3.Connection, connection_id: str) -> list[int]:
    return [
        r[0]
        for r in database.execute(
            (
                "SELECT repository_id FROM github_repositories WHERE connection_i"
                "d=? ORDER BY repository_id"
            ),
            (connection_id,),
        )
    ]


def select(database: sqlite3.Connection, connection_id: str, repository_ids: list[int]) -> None:
    with transaction(database):
        database.execute("DELETE FROM github_repositories WHERE connection_id=?", (connection_id,))
        database.executemany(
            "INSERT INTO github_repositories VALUES (?,?)",
            [(connection_id, r) for r in set(repository_ids)],
        )


def receipt(database: sqlite3.Connection, checkout_id: str) -> dict[str, object] | None:
    row = database.execute("SELECT body FROM github_work WHERE id=?", (checkout_id,)).fetchone()
    return json.loads(row[0]) if row else None


def save(database: sqlite3.Connection, checkout_id: str, body: dict[str, object]) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO github_work VALUES (?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
            (checkout_id, json.dumps(body)),
        )
