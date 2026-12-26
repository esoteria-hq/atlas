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
from atlas.skills import catalog, security
from atlas.store import db, skill_embeddings
from atlas.tools import (
    description_cut,
    instruction_parts,
    skill_guides,
    skill_retrieval,
    skills,
    word_ranking,
)


def _write_skill(root: Path, name: str, description: str, body: str = "Procedure.") -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n{body}\n",
        encoding="utf-8",
    )
    return folder


def test_security_admitted_lru_retains_all_bundled_skills_and_evicts_past_cap() -> None:
    security._admitted.clear()  # pyright: ignore[reportPrivateUsage] - verifies LRU capacity invariant
    bundled = [s for s in catalog.catalog() if s.origin == "bundled"]
    assert len(bundled) > 1024

    for skill in bundled:
        security.admit_cached("bundled", skill.version, skill.problem)

    assert len(security._admitted) == len({s.version for s in bundled})  # pyright: ignore[reportPrivateUsage] - verifies no 1024-entry clear thrash
    for i in range(4200):
        security.admit_cached("personal", f"{i:064x}", None)
    assert len(security._admitted) == security._ADMITTED_AT_MOST  # pyright: ignore[reportPrivateUsage] - verifies LRU upper bound


def test_shipped_bundled_catalog_caches_on_disk_and_skips_recheck_tree_walk(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    admissions = isolated_home / ".skill-admissions.json"
    monkeypatch.setattr(paths, "skill_admissions_file", lambda: admissions)
    catalog._built.clear()  # pyright: ignore[reportPrivateUsage] - forces cold bundled load
    security._admitted.clear()  # pyright: ignore[reportPrivateUsage] - forces cold admission cache

    cold = catalog.catalog()
    bundled_cold = [s for s in cold if s.origin == "bundled"]
    assert len(bundled_cold) > 1000
    assert (isolated_home / ".skill-catalog.json").is_file()

    catalog._built.clear()  # pyright: ignore[reportPrivateUsage] - simulates process restart
    security._admitted.clear()  # pyright: ignore[reportPrivateUsage] - verifies disk cache repopulates LRU

    def fail_listed(origin: str, root: Path) -> list[catalog.Skill]:
        if origin == "bundled":
            raise AssertionError("bundled disk cache should have avoided full _listed scan")
        return orig_listed(origin, root)

    orig_listed = catalog._listed  # pyright: ignore[reportPrivateUsage] - checks disk cache hit path
    monkeypatch.setattr(catalog, "_listed", fail_listed)
    restarted = catalog.catalog()
    assert [s for s in restarted if s.origin == "bundled"] == bundled_cold
    assert len(security._admitted) == len({s.version for s in bundled_cold})  # pyright: ignore[reportPrivateUsage] - verifies LRU seeded from disk cache

    tree_roots: list[Path] = []
    orig_tree = catalog._tree  # pyright: ignore[reportPrivateUsage] - checks recheck does not walk shipped bundled root

    def record_tree(root: Path) -> tuple[object, ...] | None:
        tree_roots.append(root)
        return orig_tree(root)

    monkeypatch.setattr(catalog, "_tree", record_tree)
    key = ("bundled", catalog.SHIPPED_BUNDLED_DIR)
    kept = catalog._built[key]  # pyright: ignore[reportPrivateUsage] - ages TTL to trigger recheck
    catalog._built[key] = (kept[0], kept[1] - 60.0, kept[2])  # pyright: ignore[reportPrivateUsage] - simulates >5s TTL expiry
    assert [s for s in catalog.catalog() if s.origin == "bundled"] == bundled_cold
    assert catalog.SHIPPED_BUNDLED_DIR not in tree_roots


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


def test_description_cut_and_skill_list_preserve_output_and_cache_analysis() -> None:
    all_skills = catalog.catalog()
    entries = catalog.metadata_entries(all_skills)
    cut_first_names = skill_guides.cut_first()

    description_cut.cut.cache_clear()
    description_cut._analyze.cache_clear()  # pyright: ignore[reportPrivateUsage] - verifies per-description analysis reuse

    for room in (20_000, 45_000, 90_000):
        lines = instruction_parts.skill_list(entries, room=room, cut_first_names=cut_first_names)
        assert lines[-1] == instruction_parts.SHORTENED
        assert len(lines) == len(entries) + 1
        if room >= 45_000:
            assert sum(len(line) + 1 for line in lines) <= room

    sample = next(e["description"] for e in entries if len(e["description"]) > 180)
    description_cut.cut.cache_clear()
    description_cut._analyze.cache_clear()  # pyright: ignore[reportPrivateUsage] - measures single-analysis reuse across lengths
    for longest in (80, 100, 120, 140, 160):
        result = description_cut.cut(sample, longest)
        assert len(result) <= longest
    assert description_cut._analyze.cache_info().misses == 1  # pyright: ignore[reportPrivateUsage] - confirms description analyzed once
    assert description_cut._analyze.cache_info().hits == 4  # pyright: ignore[reportPrivateUsage] - confirms remaining probes hit cache


def test_word_ranking_matches_and_replaced_by_reuse_caches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    all_skills = catalog.catalog()
    word_ranking._words.cache_clear()  # pyright: ignore[reportPrivateUsage] - measures tokenization cache reuse
    word_ranking._name_words.cache_clear()  # pyright: ignore[reportPrivateUsage] - measures name tokenization cache reuse

    first = skills.matches("hubspot deal pipeline", all_skills)
    misses_after_first = word_ranking._words.cache_info().misses  # pyright: ignore[reportPrivateUsage] - baseline cold misses
    second = skills.matches("slack channel message", all_skills)
    misses_after_second = word_ranking._words.cache_info().misses  # pyright: ignore[reportPrivateUsage] - warm query should only miss on query string

    assert "hubspot" in first.lower()
    assert "slack" in second.lower()
    assert misses_after_second - misses_after_first <= 2

    replaced = skills._replaced_by("copywriting", all_skills)  # pyright: ignore[reportPrivateUsage] - checks cached replacement lookup
    assert replaced is not None
    assert skills._replaced_by("nonexistent-typo", all_skills) is None  # pyright: ignore[reportPrivateUsage] - checks cached miss path

    def fail_read_record(path: Path) -> dict[str, Any] | None:
        raise AssertionError(f"SOURCE.json should stay cached, unexpectedly read {path}")

    monkeypatch.setattr(skill_guides, "_read_source_record", fail_read_record)
    assert skills._replaced_by("copywriting", all_skills) == replaced  # pyright: ignore[reportPrivateUsage] - verifies cached hit avoids disk I/O
    assert skills._replaced_by("nonexistent-typo", all_skills) is None  # pyright: ignore[reportPrivateUsage] - verifies cached miss avoids disk I/O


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
