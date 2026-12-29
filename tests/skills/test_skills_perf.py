"""Performance invariants and behavioral equivalence for bundled skills, budget cutting,
word ranking, replacement lookup, and vectorized skill retrieval."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from atlas import config_embeddings
from atlas.embedding_models import OPENAI_PROVIDER, CloudEmbeddingModel
from atlas.store import db, skill_embeddings
from atlas.tools import (
    skill_retrieval,
)


@pytest.mark.anyio
async def test_skill_retrieval_reuses_matrix_cache_and_invalidates_on_edit(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    del isolated_home
    skill_retrieval._db_vectors.clear()  # pyright: ignore[reportPrivateUsage] - isolates matrix cache test
    skill_retrieval._matrix_cache.clear()  # pyright: ignore[reportPrivateUsage] - isolates matrix cache test
    conn = db.connect()
    try:
        test_model = CloudEmbeddingModel(
            id="openai:test-perf-3d",
            name="Test Perf 3D",
            provider=OPENAI_PROVIDER,
            model="test-perf-3d",
            dimensions=3,
            floor=0.25,
        )
        monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: test_model)

        async def fake_embed(
            model: Any, texts: list[str], *, is_query: bool = False
        ) -> np.ndarray[Any, Any]:
            del model, is_query
            rows: list[list[float]] = []
            for text in texts:
                lower = text.lower()
                if "invoice" in lower:
                    rows.append([1.0, 0.0, 0.0])
                elif "calendar" in lower:
                    rows.append([0.0, 1.0, 0.0])
                else:
                    rows.append([0.0, 0.0, 1.0])
            return np.asarray(rows, dtype=np.float32)

        monkeypatch.setattr(skill_retrieval, "_embed", fake_embed)

        load_calls = 0
        orig_load = skill_embeddings.load_vectors

        def counted_load(c: Any, model_id: str) -> dict[str, tuple[str, bytes]]:
            nonlocal load_calls
            load_calls += 1
            return orig_load(c, model_id)

        monkeypatch.setattr(skill_embeddings, "load_vectors", counted_load)

        pool = [
            {"name": "billing-helper", "description": "Create and send an invoice"},
            {"name": "calendar-helper", "description": "Schedule a calendar meeting"},
        ]

        first = await skill_retrieval.relevant_skills_for_skills(conn, "send invoice", pool)
        assert "- billing-helper:" in first
        loads_to_embed = load_calls

        second = await skill_retrieval.relevant_skills_for_skills(conn, "calendar event", pool)
        assert "- calendar-helper:" in second
        assert load_calls == loads_to_embed

        edited_pool = [
            {"name": "billing-helper", "description": "Schedule a calendar sync instead"},
            {"name": "calendar-helper", "description": "Create an invoice instead"},
        ]
        third = await skill_retrieval.relevant_skills_for_skills(conn, "send invoice", edited_pool)
        assert "- calendar-helper:" in third
        assert "- billing-helper:" not in third
    finally:
        conn.close()
