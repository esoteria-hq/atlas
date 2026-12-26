"""Skill retrieval while most skills have no vector yet: after an install, an update or a stop."""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from sqlite3 import Connection
from typing import Any

import numpy as np
import pytest

from atlas import config_embeddings, local_embeddings
from atlas.api import embedding_handlers
from atlas.embedding_models import BGE_BASE, OPENAI_SMALL, EmbeddingModel
from atlas.store import db, skill_embeddings
from atlas.tools import skill_retrieval
from tests.waits import HANG_GUARD

FILLER = [{"name": f"filler-{n}", "description": f"Water houseplant number {n}"} for n in range(40)]
INVOICES = {"name": "billing-helper", "description": "Create and send an invoice"}
MEETINGS = {"name": "calendar-helper", "description": "Schedule a calendar meeting"}
POOL = [INVOICES, *FILLER, MEETINGS]


class Embedder:
    """Stands in for the embedding model; `texts` is all it embedded, in batches."""

    def __init__(self) -> None:
        self.queries: list[str] = []
        self.batches: list[list[str]] = []
        self.fails_after: int | None = None
        self.gate: asyncio.Event | None = None

    @property
    def texts(self) -> list[str]:
        return [text for batch in self.batches for text in batch]

    async def __call__(
        self, model: EmbeddingModel, texts: list[str], *, is_query: bool = False
    ) -> np.ndarray[Any, Any]:
        if is_query:
            self.queries += texts
        else:
            if self.gate is not None:
                await self.gate.wait()
            if self.fails_after is not None and len(self.batches) >= self.fails_after:
                raise RuntimeError("network down")
            self.batches.append(list(texts))
        rows = np.zeros((len(texts), model.dimensions), dtype=np.float32)
        for row, text in zip(rows, texts, strict=True):
            lower = text.lower()
            row[0 if "invoice" in lower or "bill" in lower else 1 if "calendar" in lower else 2] = 1
        return rows


@pytest.fixture
def embedder(monkeypatch: pytest.MonkeyPatch) -> Embedder:
    fake = Embedder()
    monkeypatch.setattr(skill_retrieval, "_embed", fake)
    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: BGE_BASE)

    def no_skills() -> list[object]:
        return []

    def pool(_found: object) -> list[dict[str, str]]:
        return POOL

    monkeypatch.setattr(skill_retrieval.skill_catalog, "catalog", no_skills)
    monkeypatch.setattr(skill_retrieval.skill_catalog, "metadata_entries", pool)
    skill_retrieval._left_to_warm.clear()  # pyright: ignore[reportPrivateUsage] - another test's leftovers
    return fake


@pytest.fixture
def connection(isolated_home: Path) -> Iterator[Connection]:
    del isolated_home
    opened = db.connect()
    yield opened
    opened.close()


@pytest.mark.anyio
async def test_a_message_before_any_vector_finds_skills_by_their_words_without_embedding(
    connection: Connection, embedder: Embedder
) -> None:
    note = await skill_retrieval.relevant_skills_for_skills(
        connection, "Send an invoice to Acme", POOL
    )

    assert "- billing-helper:" in note
    assert "- calendar-helper:" not in note
    assert embedder.texts == embedder.queries == []


@pytest.mark.anyio
async def test_messages_during_the_warm_up_answer_at_once_and_embed_no_skill_twice(
    connection: Connection, embedder: Embedder
) -> None:
    embedder.gate = asyncio.Event()
    warming = asyncio.create_task(skill_retrieval.warm_skill_cache(connection))
    await asyncio.sleep(0)

    notes = await asyncio.wait_for(
        asyncio.gather(
            skill_retrieval.relevant_skills_for_skills(connection, "send an invoice", POOL),
            skill_retrieval.relevant_skills_for_skills(connection, "a calendar meeting", POOL),
        ),
        HANG_GUARD,
    )
    assert "- billing-helper:" in notes[0]
    assert "- calendar-helper:" in notes[1]

    embedder.gate.set()
    await warming
    assert len(embedder.texts) == len(set(embedder.texts)) == len(POOL)


@pytest.mark.anyio
async def test_a_warm_up_stopped_part_way_goes_on_from_what_it_saved(
    connection: Connection, embedder: Embedder
) -> None:
    embedder.fails_after = 1
    await skill_retrieval.warm_skill_cache(connection)
    saved = set(skill_embeddings.load_vectors(connection, BGE_BASE.id))
    assert 0 < len(saved) < len(POOL)

    # Part way, a skill with a vector is found by meaning and one without by its words.
    note = await skill_retrieval.relevant_skills_for_skills(
        connection, "bill Acme and plan a calendar meeting", POOL
    )
    assert "billing-helper" in saved
    assert "calendar-helper" not in saved
    assert "- billing-helper:" in note
    assert "- calendar-helper:" in note

    embedder.fails_after = None
    embedder.batches.clear()
    await skill_retrieval.warm_skill_cache(connection)
    assert len(embedder.texts) == len(POOL) - len(saved)
    assert len(skill_embeddings.load_vectors(connection, BGE_BASE.id)) == len(POOL)


@pytest.mark.anyio
async def test_skills_a_message_found_unembedded_are_embedded_at_the_next_look(
    connection: Connection, embedder: Embedder, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloads, warmed = local_embeddings.LocalEmbeddingDownloads(), set[str]()
    await embedding_handlers.keep_ready(connection, downloads, warmed)
    embedder.batches.clear()

    connected_app = [
        {"name": f"app-guide-{n}", "description": f"Work with record type {n}"} for n in range(20)
    ]
    await skill_retrieval.relevant_skills_for_skills(
        connection, "send an invoice", [*POOL, *connected_app]
    )
    assert embedder.texts == []

    await embedding_handlers.keep_ready(connection, downloads, warmed)
    assert len(embedder.texts) == len(connected_app)
    embedder.batches.clear()
    await embedding_handlers.keep_ready(connection, downloads, warmed)
    assert embedder.texts == []


@pytest.mark.anyio
async def test_a_changed_description_is_embedded_by_the_message_that_meets_it(
    connection: Connection, embedder: Embedder
) -> None:
    await skill_retrieval.warm_skill_cache(connection)
    embedder.batches.clear()
    changed = {"name": "calendar-helper", "description": "Raise an invoice for room hire"}
    added = {"name": "my-own-skill", "description": "Settle an invoice the way I like it"}

    note = await skill_retrieval.relevant_skills_for_skills(
        connection, "bill Acme", [*POOL[:-1], changed, added]
    )

    assert "- calendar-helper:" in note
    assert "- my-own-skill:" in note
    assert len(embedder.texts) == 2


@pytest.mark.anyio
async def test_a_cloud_model_that_fails_leaves_messages_answered_by_words_and_is_tried_again(
    connection: Connection, embedder: Embedder, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: OPENAI_SMALL)
    downloads, warmed = local_embeddings.LocalEmbeddingDownloads(), set[str]()
    embedder.fails_after = 0
    await embedding_handlers.keep_ready(connection, downloads, warmed)

    note = await skill_retrieval.relevant_skills_for_skills(connection, "send an invoice", POOL)
    assert "- billing-helper:" in note

    embedder.fails_after = None
    await embedding_handlers.keep_ready(connection, downloads, warmed)
    assert len(embedder.batches) == 1
    assert len(embedder.texts) == len(POOL)
