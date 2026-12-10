"""SQLite cache of skill description embedding vectors, separated by `model_id` and `content_hash`
so switching between local and cloud embedding models never mixes incompatible vector spaces."""

import sqlite3
from collections.abc import Sequence

from atlas.store.db import transaction


def load_vectors(connection: sqlite3.Connection, model_id: str) -> dict[str, tuple[str, bytes]]:
    """Every cached `(content_hash, vector_bytes)` for `model_id`, keyed by skill name."""
    rows = connection.execute(
        "SELECT skill_name, content_hash, vector FROM skill_embeddings WHERE model_id = ?",
        (model_id,),
    ).fetchall()
    return {str(row[0]): (str(row[1]), bytes(row[2])) for row in rows}


def save_vectors(
    connection: sqlite3.Connection,
    model_id: str,
    rows: Sequence[tuple[str, str, bytes]],
) -> None:
    """Upsert `(skill_name, content_hash, vector_bytes)` rows for `model_id`."""
    if not rows:
        return
    with transaction(connection):
        connection.executemany(
            "INSERT INTO skill_embeddings (model_id, skill_name, content_hash, vector) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(model_id, skill_name) DO UPDATE SET "
            "content_hash = excluded.content_hash, vector = excluded.vector",
            [(model_id, name, digest, blob) for name, digest, blob in rows],
        )
