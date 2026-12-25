"""SQLite cache of past-chat message and Rolodex page embedding vectors, separated by `model_id`
and `content_hash` so switching embedding models never mixes incompatible vector spaces."""

import json
import sqlite3
from collections.abc import Collection, Sequence

from atlas.store.db import transaction
from atlas.store.forgetting import Forgetting, Phase, Step


def load_message_vectors(
    connection: sqlite3.Connection,
    model_id: str,
    message_ids: Collection[int],
) -> dict[int, tuple[str, bytes]]:
    """Cached `(content_hash, vector_bytes)` rows for `model_id` among `message_ids`."""
    if not message_ids:
        return {}
    rows = connection.execute(
        "SELECT message_id, content_hash, vector FROM message_embeddings"
        " WHERE model_id = ? AND message_id IN (SELECT value FROM json_each(?))",
        (model_id, json.dumps(list(message_ids))),
    ).fetchall()
    return {int(row[0]): (str(row[1]), bytes(row[2])) for row in rows}


def save_message_vectors(
    connection: sqlite3.Connection,
    model_id: str,
    rows: Sequence[tuple[int, str, bytes]],
) -> None:
    """Upsert `(message_id, content_hash, vector_bytes)` rows for `model_id`."""
    if not rows:
        return
    with transaction(connection):
        connection.executemany(
            "INSERT INTO message_embeddings (model_id, message_id, content_hash, vector) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(model_id, message_id) DO UPDATE SET "
            "content_hash = excluded.content_hash, vector = excluded.vector",
            [(model_id, message_id, digest, blob) for message_id, digest, blob in rows],
        )


def load_rolodex_vectors(
    connection: sqlite3.Connection,
    model_id: str,
) -> dict[str, tuple[str, bytes]]:
    """Every cached `(content_hash, vector_bytes)` for `model_id`, keyed by Rolodex `page_path`."""
    rows = connection.execute(
        "SELECT page_path, content_hash, vector FROM rolodex_embeddings WHERE model_id = ?",
        (model_id,),
    ).fetchall()
    return {str(row[0]): (str(row[1]), bytes(row[2])) for row in rows}


def rolodex_hashes(connection: sqlite3.Connection, model_id: str) -> dict[str, str]:
    """The `content_hash` each cached Rolodex page was embedded at for `model_id`, by its path."""
    rows = connection.execute(
        "SELECT page_path, content_hash FROM rolodex_embeddings WHERE model_id = ?", (model_id,)
    )
    return {str(path): str(digest) for path, digest in rows}


def rolodex_count(connection: sqlite3.Connection, model_id: str) -> int:
    """How many Rolodex pages have a cached vector for `model_id`."""
    row = connection.execute(
        "SELECT count(*) FROM rolodex_embeddings WHERE model_id = ?", (model_id,)
    ).fetchone()
    return int(row[0])


def save_rolodex_vectors(
    connection: sqlite3.Connection,
    model_id: str,
    rows: Sequence[tuple[str, str, bytes]],
) -> None:
    """Upsert `(page_path, content_hash, vector_bytes)` rows for `model_id`."""
    if not rows:
        return
    with transaction(connection):
        connection.executemany(
            "INSERT INTO rolodex_embeddings (model_id, page_path, content_hash, vector) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(model_id, page_path) DO UPDATE SET "
            "content_hash = excluded.content_hash, vector = excluded.vector",
            [(model_id, page_path, digest, blob) for page_path, digest, blob in rows],
        )


def prune_rolodex_vectors(
    connection: sqlite3.Connection,
    model_id: str,
    keep_paths: Collection[str],
) -> int:
    """Delete cached vectors for `model_id` whose `page_path` is no longer in `keep_paths`."""
    with transaction(connection):
        if not keep_paths:
            cursor = connection.execute(
                "DELETE FROM rolodex_embeddings WHERE model_id = ?",
                (model_id,),
            )
            return cursor.rowcount
        cursor = connection.execute(
            "DELETE FROM rolodex_embeddings WHERE model_id = ?"
            " AND page_path NOT IN (SELECT value FROM json_each(?))",
            (model_id, json.dumps(list(keep_paths))),
        )
        return cursor.rowcount


def forget_all(connection: sqlite3.Connection) -> None:
    """Delete every cached past-chat and Rolodex embedding vector across all models."""
    with transaction(connection):
        connection.execute("DELETE FROM message_embeddings")
        connection.execute("DELETE FROM rolodex_embeddings")


def _forget_search_embeddings(forgetting: Forgetting) -> None:
    forget_all(forgetting.database)


FORGETTING = (Step("search embeddings", Phase.AFTER_THE_SESSIONS, _forget_search_embeddings),)
