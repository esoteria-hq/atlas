"""Cloud embedding resolution, calibrated model floor, and sync fallback in Open item search."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import numpy as np
import pytest

from atlas import config_embeddings
from atlas.embedding_models import OPENAI_SMALL
from atlas.integrations import cloud_embeddings
from atlas.store import db, open_item_search, open_items
from atlas.tools import second_items


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(db.connect()) as conn:
        yield conn


def _add_item(database: sqlite3.Connection, text: str, *, now: float) -> open_items.Item:
    slug = "-".join(text.lower().split()[:3])
    return open_items.add(
        database,
        {
            "goal_key": f"goal-{slug}",
            "text": text,
            "done_when": f"Done when {text}",
            "next": f"Follow up on {text}",
            "waiting_on": "user",
            "check_at": now + 86_400.0,
            "check_reason": "follow up",
            "source_refs": [],
        },
        evidence="seeded for cloud embedding test",
        task_id="",
        now=now,
    )


def test_open_item_search_uses_registered_cloud_embedder_without_explicit_injection(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def fake_cloud_sync(model: Any, api_key: str, texts: list[str]) -> np.ndarray[Any, Any]:
        assert model == OPENAI_SMALL
        assert api_key == "test-key"
        calls.append(list(texts))
        rows: list[np.ndarray[Any, Any]] = []
        for text in texts:
            low = text.lower()
            vec = np.zeros(8, dtype=np.float32)
            if any(word in low for word in ("flight", "airport", "itinerary", "departure")):
                vec[0] = 1.0
            else:
                vec[1] = 1.0
            rows.append(vec)
        return np.vstack(rows)

    def fake_key(_name: str) -> str:
        return "test-key"

    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: OPENAI_SMALL)
    monkeypatch.setattr(config_embeddings, "embedding_key_value", fake_key)
    monkeypatch.setattr(cloud_embeddings, "embed_cloud_sync", fake_cloud_sync)
    # Ensure second_items module registration is active.
    assert second_items.active_embedder()[1] == OPENAI_SMALL.id

    travel = _add_item(database, "Confirm Lisbon airport departure", now=10.0)
    _add_item(database, "Review quarterly payroll ledger", now=11.0)

    # sync_embedding + search work directly without passing embedder=...
    assert open_item_search.sync_embedding(database, travel, now=12.0) is True
    hits = open_item_search.search(database, "morning flight itinerary", limit=5, now=13.0)

    assert calls, "expected cloud embedder to be invoked"
    assert [hit.item.id for hit in hits] == [travel.id]
    assert hits[0].matched_by == "semantic"


def test_open_item_search_uses_cloud_model_calibrated_floor_not_custom_floor(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    # OPENAI_SMALL.floor is 0.25 whereas _CUSTOM_FLOOR is 0.30.
    # A cosine similarity of 0.27 must pass for openai:text-embedding-3-small.
    sim_target = 0.27
    orth = float(np.sqrt(1.0 - sim_target * sim_target))

    def fake_cloud_sync(_model: Any, _api_key: str, texts: list[str]) -> np.ndarray[Any, Any]:
        rows: list[np.ndarray[Any, Any]] = []
        for text in texts:
            if "query-token" in text.lower():
                rows.append(np.array([sim_target, orth, 0.0, 0.0], dtype=np.float32))
            else:
                rows.append(np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32))
        return np.vstack(rows)

    def fake_key(_name: str) -> str:
        return "test-key"

    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: OPENAI_SMALL)
    monkeypatch.setattr(config_embeddings, "embedding_key_value", fake_key)
    monkeypatch.setattr(cloud_embeddings, "embed_cloud_sync", fake_cloud_sync)

    item = _add_item(database, "Prepare vendor contract renewal", now=10.0)

    # Both direct cloud resolution and explicit active_embedder() injection honor floor=0.25.
    direct_hits = open_item_search.search(database, "query-token", limit=5, now=11.0)
    assert [hit.item.id for hit in direct_hits] == [item.id]
    assert direct_hits[0].matched_by == "semantic"

    embedder, model_name = second_items.active_embedder()
    injected_hits = open_item_search.search(
        database,
        "query-token",
        limit=5,
        now=12.0,
        embedder=embedder,
        model_name=model_name,
    )
    assert [hit.item.id for hit in injected_hits] == [item.id]
    assert injected_hits[0].matched_by == "semantic"


def test_open_item_search_cloud_model_without_key_falls_back_to_lexical(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing_key(_name: str) -> None:
        return None

    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: OPENAI_SMALL)
    monkeypatch.setattr(config_embeddings, "embedding_key_value", missing_key)

    item = _add_item(database, "Send Northwind renewal quote", now=10.0)

    assert open_item_search.sync_embedding(database, item, now=11.0) is False
    hits = open_item_search.search(database, "Northwind renewal", limit=5, now=12.0)
    assert [hit.item.id for hit in hits] == [item.id]
    assert hits[0].matched_by == "lexical"
