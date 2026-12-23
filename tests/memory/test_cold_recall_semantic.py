"""Hybrid semantic + lexical Archived memory recall and `RecallMemory` search."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from atlas import config_embeddings
from atlas.embedding_models import OPENAI_PROVIDER, CloudEmbeddingModel
from atlas.harness.task_note import task_note
from atlas.integrations import cloud_embeddings
from atlas.memory import archive, daily, learnings
from atlas.memory.context import RECALLED_MEMORY
from atlas.memory.layout import Line
from atlas.memory.store import MemoryStore
from atlas.source_evidence import context_of
from atlas.store import db, sessions
from atlas.tools import memory as memory_tools
from atlas.tools import memory_recall_semantic

_TEST_MODEL = CloudEmbeddingModel(
    id="openai:test-memory",
    name="Test Memory",
    provider=OPENAI_PROVIDER,
    model="test-memory",
    dimensions=4,
    floor=0.5,
)


@pytest.fixture
def isolated_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Path]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    memory_recall_semantic.clear_cache()
    with closing(db.connect()):
        pass
    yield tmp_path
    memory_recall_semantic.clear_cache()


def _concept_embed(texts: list[str]) -> np.ndarray[Any, Any]:
    rows: list[np.ndarray[Any, Any]] = []
    for text in texts:
        low = text.lower()
        vec = np.zeros(4, dtype=np.float32)
        if any(w in low for w in ("morning", "flight", "flights", "early", "airline", "departure")):
            vec[0] = 1.0
        elif any(w in low for w in ("vegetarian", "plant-based", "dinner", "restaurant", "meal")):
            vec[1] = 1.0
        elif any(w in low for w in ("invoice", "billing", "wire", "accounting")):
            vec[2] = 1.0
        else:
            vec[3] = 1.0
        rows.append(vec)
    return np.vstack(rows)


def _patch_memory_embedder(
    monkeypatch: pytest.MonkeyPatch, seen_texts: list[str] | None = None
) -> None:
    def fake_cloud_sync(_model: Any, _api_key: str, texts: list[str]) -> np.ndarray[Any, Any]:
        if seen_texts is not None:
            seen_texts.extend(texts)
        return _concept_embed(texts)

    def fake_key(_name: str) -> str:
        return "test-key"

    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: _TEST_MODEL)
    monkeypatch.setattr(config_embeddings, "embedding_key_value", fake_key)
    monkeypatch.setattr(cloud_embeddings, "embed_cloud_sync", fake_cloud_sync)
    # Touch memory_tools to ensure its registration hook is active.
    assert memory_tools.RECALL_LIMIT > 0
    memory_recall_semantic.register()


def test_cold_recall_matches_paraphrase_with_zero_keyword_overlap_and_protects_forgotten_facts(
    isolated_profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen_texts: list[str] = []
    _patch_memory_embedder(monkeypatch, seen_texts=seen_texts)
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)

    archive.keep(
        [
            archive.Archived(
                Line("preferences", "Prefers morning flights whenever traveling for work."),
                at=0,
                moved_at=now.timestamp(),
            ),
            archive.Archived(
                Line("preferences", "Secret forgotten airline loyalty number 998877."),
                at=1,
                moved_at=now.timestamp(),
            ),
            archive.Archived(
                Line("facts", "Vendor wire billing closes on the 25th."),
                at=2,
                moved_at=now.timestamp(),
            ),
        ]
    )

    # Query shares ZERO keywords with "Prefers morning flights whenever traveling for work."
    hits = learnings.cold_recall(
        "book me something early in the day",
        forgotten=lambda text: "998877" in text,
    )

    assert [item["fact"] for item in hits] == [
        "Prefers morning flights whenever traveling for work."
    ]
    # Forgotten fact must NEVER be sent to the embedding model.
    assert not any("998877" in text for text in seen_texts)


def test_task_note_attaches_semantically_recalled_cold_memory_on_paraphrased_user_turn(
    isolated_profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_memory_embedder(monkeypatch)
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)

    archive.keep(
        [
            archive.Archived(
                Line("preferences", "Strictly vegetarian for team dinners."),
                at=0,
                moved_at=now.timestamp(),
            )
        ]
    )

    with closing(db.connect()) as database:
        note = task_note(
            database,
            None,
            frozen_prompt="<memory_context></memory_context>",
            tools=(),
            history=[
                sessions.Message(
                    role="user", content="Pick a plant-based restaurant for tonight's meal"
                )
            ],
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=now,
        )

    ref = context_of(note.evidence_text())
    assert RECALLED_MEMORY in ref
    assert "Strictly vegetarian for team dinners." in ref


def test_learnings_search_fuses_semantic_and_lexical_results_and_fails_open_on_error(
    isolated_profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_memory_embedder(monkeypatch)
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    said = daily.Said("chat", "travel pref", "1", "s-1", now)
    store = MemoryStore(said=lambda: said, clock=lambda: now)
    assert store.add("user", "Prefers morning flights on client trips.", "Notes")["success"]
    assert store.add("memory", "Quarterly accounting closes every Friday.", "Facts")["success"]

    semantic_hits = learnings.search("early departure airline", 5, forgotten=lambda _: False)
    assert [item["fact"] for item in semantic_hits] == ["Prefers morning flights on client trips."]

    # When the ranker fails, lexical search still succeeds cleanly.
    def broken_ranker(_query: str, _texts: Any) -> list[tuple[int, float]]:
        raise RuntimeError("embedder timeout")

    learnings.register_semantic_ranker(broken_ranker)
    try:
        fallback_hits = learnings.search("accounting", 5, forgotten=lambda _: False)
    finally:
        memory_recall_semantic.register()
    assert [item["fact"] for item in fallback_hits] == ["Quarterly accounting closes every Friday."]
