"""Tests for `atlas.store.search_embeddings`: vector cache upserts, hash invalidation, model
isolation, cascade deletes, Rolodex pruning, and Forget everything cleanup."""

import asyncio
import datetime
import sqlite3
from contextlib import closing

import numpy as np

from atlas.store import db, search_embeddings, sessions
from atlas.store.forget_everything import forget_everything
from tests.store.test_forget_everything import Deleting


def test_message_embeddings_upsert_model_isolation_and_cascade_delete() -> None:
    with closing(db.connect()) as conn:
        sessions.create_session(conn, "s1", source="chat", model="gpt-5", now=100.0)
        m1 = sessions.add_message(conn, "s1", sessions.Message("user", "Annual tiers"), now=101.0)
        m2 = sessions.add_message(conn, "s1", sessions.Message("assistant", "40k/yr"), now=102.0)

        v1 = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        v2 = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        v_other_dim = np.array([0.5, 0.5, 0.5, 0.5], dtype=np.float32)

        search_embeddings.save_message_vectors(
            conn,
            "model-a",
            [(m1, "hash-1", v1.tobytes()), (m2, "hash-2", v2.tobytes())],
        )
        search_embeddings.save_message_vectors(
            conn,
            "model-b",
            [(m1, "hash-1", v_other_dim.tobytes())],
        )

        loaded_a = search_embeddings.load_message_vectors(conn, "model-a", [m1, m2])
        assert set(loaded_a) == {m1, m2}
        assert loaded_a[m1][0] == "hash-1"
        assert np.allclose(np.frombuffer(loaded_a[m1][1], dtype=np.float32), v1)

        loaded_b = search_embeddings.load_message_vectors(conn, "model-b", [m1, m2])
        assert set(loaded_b) == {m1}
        assert np.allclose(np.frombuffer(loaded_b[m1][1], dtype=np.float32), v_other_dim)

        # Upsert replaces content_hash and vector for the same (model_id, message_id).
        v1_updated = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        search_embeddings.save_message_vectors(
            conn, "model-a", [(m1, "hash-1b", v1_updated.tobytes())]
        )
        reloaded = search_embeddings.load_message_vectors(conn, "model-a", [m1])
        assert reloaded[m1][0] == "hash-1b"
        assert np.allclose(np.frombuffer(reloaded[m1][1], dtype=np.float32), v1_updated)

        # Empty message_ids returns empty without querying.
        assert search_embeddings.load_message_vectors(conn, "model-a", []) == {}

        # ON DELETE CASCADE removes vectors when the owning session/messages are deleted.
        sessions.delete_session(conn, "s1", now=200.0)
        assert search_embeddings.load_message_vectors(conn, "model-a", [m1, m2]) == {}
        assert search_embeddings.load_message_vectors(conn, "model-b", [m1]) == {}


def test_rolodex_embeddings_upsert_model_isolation_and_pruning() -> None:
    with closing(db.connect()) as conn:
        v1 = np.array([1.0, 0.0], dtype=np.float32)
        v2 = np.array([0.0, 1.0], dtype=np.float32)
        search_embeddings.save_rolodex_vectors(
            conn,
            "model-a",
            [
                ("people/priya.md", "h-priya", v1.tobytes()),
                ("companies/acme.md", "h-acme", v2.tobytes()),
            ],
        )
        search_embeddings.save_rolodex_vectors(
            conn,
            "model-b",
            [("companies/acme.md", "h-acme", v2.tobytes())],
        )

        # Prune deleted page from model-a only; model-b remains untouched.
        pruned = search_embeddings.prune_rolodex_vectors(conn, "model-a", ["people/priya.md"])
        assert pruned == 1
        assert set(search_embeddings.load_rolodex_vectors(conn, "model-a")) == {"people/priya.md"}
        assert set(search_embeddings.load_rolodex_vectors(conn, "model-b")) == {"companies/acme.md"}

        # Empty keep_paths wipes all rows for that model only.
        pruned_all = search_embeddings.prune_rolodex_vectors(conn, "model-a", [])
        assert pruned_all == 1
        assert search_embeddings.load_rolodex_vectors(conn, "model-a") == {}
        assert set(search_embeddings.load_rolodex_vectors(conn, "model-b")) == {"companies/acme.md"}


def test_forget_everything_wipes_message_and_rolodex_embeddings(
    database: sqlite3.Connection,
) -> None:
    sessions.create_session(database, "job-kept", source="job", model="gpt-5", now=100.0)
    msg_id = sessions.add_message(
        database, "job-kept", sessions.Message("user", "Quarterly forecast"), now=101.0
    )
    vec = np.array([1.0, 0.0], dtype=np.float32).tobytes()
    search_embeddings.save_message_vectors(database, "model-a", [(msg_id, "hm", vec)])
    search_embeddings.save_rolodex_vectors(database, "model-a", [("people/priya.md", "hr", vec)])

    asyncio.run(
        forget_everything(
            database,
            Deleting(database),
            now=200.0,
            today=datetime.date(2026, 12, 10),
            profile="default",
        )
    )

    assert database.execute("SELECT count(*) FROM message_embeddings").fetchone() == (0,)
    assert database.execute("SELECT count(*) FROM rolodex_embeddings").fetchone() == (0,)
