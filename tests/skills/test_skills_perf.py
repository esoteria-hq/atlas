"""Performance invariants and behavioral equivalence for bundled skills, budget cutting,
word ranking, replacement lookup, and vectorized skill retrieval."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from atlas import config_embeddings, paths
from atlas.embedding_models import OPENAI_PROVIDER, CloudEmbeddingModel
from atlas.skills import catalog
from atlas.store import db, skill_embeddings
from atlas.tools import (
    skill_retrieval,
)


def _write_skill(root: Path, name: str, description: str, body: str = "Procedure.") -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n{body}\n",
        encoding="utf-8",
    )
    return folder


def test_temp_bundled_and_personal_skill_edits_are_still_detected(
    isolated_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(catalog, "_SETTLING_NS", 0)
    monkeypatch.setattr(catalog, "_BUNDLED_LOOKED_AT_EVERY", 0)
    temp_bundled = tmp_path / "temp-bundled"
    _write_skill(temp_bundled, "alpha", "Original bundled description.")
    monkeypatch.setattr(paths, "bundled_skills_dir", lambda: temp_bundled)

    before_bundled = next(s for s in catalog.catalog() if s.id == "bundled:alpha").version
    _write_skill(temp_bundled, "alpha", "Updated bundled description with more text.")
    after_bundled = next(s for s in catalog.catalog() if s.id == "bundled:alpha").version
    assert after_bundled != before_bundled

    _write_skill(isolated_home / "skills", "mine", "Original personal description.")
    before_personal = next(s for s in catalog.catalog() if s.id == "personal:mine").version
    _write_skill(isolated_home / "skills", "mine", "Updated personal description with more text.")
    after_personal = next(s for s in catalog.catalog() if s.id == "personal:mine").version
    assert after_personal != before_personal


def test_metadata_entries_matches_json_loads_of_metadata() -> None:
    all_skills = catalog.catalog()
    assert catalog.metadata_entries(all_skills) == json.loads(catalog.metadata(all_skills))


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
        assert load_calls == 1

        second = await skill_retrieval.relevant_skills_for_skills(conn, "calendar event", pool)
        assert "- calendar-helper:" in second
        assert load_calls == 1

        edited_pool = [
            {"name": "billing-helper", "description": "Schedule a calendar sync instead"},
            {"name": "calendar-helper", "description": "Create an invoice instead"},
        ]
        third = await skill_retrieval.relevant_skills_for_skills(conn, "send invoice", edited_pool)
        assert "- calendar-helper:" in third
        assert "- billing-helper:" not in third
    finally:
        conn.close()
