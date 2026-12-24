"""Tests for hybrid BM25F + dense vector RRF skill retrieval and edge-case guards."""

from typing import Any

import numpy as np
import pytest

from atlas import config_embeddings
from atlas.embedding_models import OPENAI_PROVIDER, CloudEmbeddingModel
from atlas.store import db
from atlas.tools import skill_retrieval


def _model(*, floor: float = 0.25) -> CloudEmbeddingModel:
    return CloudEmbeddingModel(
        id="openai:hybrid-test-4d",
        name="Hybrid Test 4D",
        provider=OPENAI_PROVIDER,
        model="hybrid-test-4d",
        dimensions=4,
        floor=floor,
    )


def _returned_names(note: str) -> list[str]:
    return [
        line[2 : line.index(":")].strip()
        for line in note.splitlines()
        if line.startswith("- ") and ":" in line
    ]


@pytest.mark.anyio
async def test_exact_app_name_beats_higher_dense_neighbor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect()
    try:
        monkeypatch.setattr(config_embeddings, "active_embedding_model", _model)
        # Dense vectors deliberately favor merge-duplicate-leads (0.54) over using-airtable (0.42),
        # mirroring the real case where generic lead skills outrank exact connector names.
        vectors = {
            "merge-duplicate-leads": np.array([0.54, 0.84, 0.0, 0.0], dtype=np.float32),
            "using-airtable": np.array([0.42, 0.0, 0.90, 0.0], dtype=np.float32),
            "using-close": np.array([0.52, 0.0, 0.0, 0.85], dtype=np.float32),
            "using-salesforce": np.array([0.50, 0.0, 0.86, 0.0], dtype=np.float32),
        }

        async def fake_embed(
            model: Any, texts: list[str], *, is_query: bool = False
        ) -> np.ndarray[Any, Any]:
            if is_query:
                return np.asarray([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32)
            rows: list[Any] = []
            for text in texts:
                name = text.split(":", 1)[0].strip()
                rows.append(vectors[name])
            return np.asarray(rows, dtype=np.float32)

        monkeypatch.setattr(skill_retrieval, "_embed", fake_embed)
        skills = [
            {
                "name": "merge-duplicate-leads",
                "description": "Find and merge duplicate lead records in CRM",
                "origin": "bundled",
            },
            {
                "name": "using-airtable",
                "description": "Read and update records in Airtable bases",
                "origin": "bundled",
            },
            {
                "name": "using-close",
                "description": "Manage sales opportunities in Close CRM",
                "origin": "bundled",
            },
            {
                "name": "using-salesforce",
                "description": "Query and export Salesforce opportunities and accounts",
                "origin": "bundled",
            },
        ]

        note = await skill_retrieval.relevant_skills_for_skills(
            conn, "Mark stale records in Airtable Leads base", skills
        )
        names = _returned_names(note)
        assert names[0] == "using-airtable"

        note_sf = await skill_retrieval.relevant_skills_for_skills(
            conn, "Export Salesforce opportunities closing this quarter", skills
        )
        assert _returned_names(note_sf)[0] == "using-salesforce"
    finally:
        conn.close()


@pytest.mark.anyio
async def test_lexical_rescue_surfaces_exact_slug_below_dense_floor_but_blocks_orthogonal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect()
    try:
        monkeypatch.setattr(config_embeddings, "active_embedding_model", _model)

        async def fake_embed(
            model: Any, texts: list[str], *, is_query: bool = False
        ) -> np.ndarray[Any, Any]:
            if is_query:
                return np.asarray([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32)
            rows: list[Any] = []
            for text in texts:
                if text.startswith("using-glean:"):
                    # Below dense floor (0.25) but above rescue floor (0.15)
                    rows.append([0.19, 0.98, 0.0, 0.0])
                elif text.startswith("orthogonal-glean:"):
                    # Completely orthogonal (0.0) -> must NOT be rescued
                    rows.append([0.0, 1.0, 0.0, 0.0])
                else:
                    rows.append([0.40, 0.91, 0.0, 0.0])
            return np.asarray(rows, dtype=np.float32)

        monkeypatch.setattr(skill_retrieval, "_embed", fake_embed)
        skills = [
            {
                "name": "open-loop-audit",
                "description": "Audit open items across company projects",
                "origin": "bundled",
            },
            {
                "name": "using-glean",
                "description": "Search internal company docs in Glean",
                "origin": "bundled",
            },
            {
                "name": "orthogonal-glean",
                "description": "Unrelated Glean placeholder",
                "origin": "bundled",
            },
        ]

        note = await skill_retrieval.relevant_skills_for_skills(
            conn, "Search Glean for SOC 2 audit docs", skills
        )
        names = _returned_names(note)
        assert "using-glean" in names
        assert "orthogonal-glean" not in names
    finally:
        conn.close()


@pytest.mark.anyio
async def test_pure_semantic_paraphrase_keeps_rank_one_with_zero_keyword_overlap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect()
    try:
        monkeypatch.setattr(config_embeddings, "active_embedding_model", _model)

        async def fake_embed(
            model: Any, texts: list[str], *, is_query: bool = False
        ) -> np.ndarray[Any, Any]:
            if is_query:
                return np.asarray([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32)
            rows: list[Any] = []
            for text in texts:
                if text.startswith("data-visualization:"):
                    rows.append([0.85, 0.52, 0.0, 0.0])
                else:
                    rows.append([0.30, 0.95, 0.0, 0.0])
            return np.asarray(rows, dtype=np.float32)

        monkeypatch.setattr(skill_retrieval, "_embed", fake_embed)
        skills = [
            {
                "name": "data-visualization",
                "description": "Build interactive charts and visual dashboards",
                "origin": "bundled",
            },
            {
                "name": "monthly-spreadsheet-notes",
                "description": "Keep monthly spreadsheet notes for regions",
                "origin": "bundled",
            },
        ]

        # Zero lexical overlap with data-visualization, heavy overlap with distractor
        note = await skill_retrieval.relevant_skills_for_skills(
            conn, "Plot regional figures from this monthly spreadsheet", skills
        )
        names = _returned_names(note)
        assert names[0] == "data-visualization"
    finally:
        conn.close()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "quiet",
    ["thanks!", "ok", "okay sounds good", "got it, appreciate it", "lol", "hey there", "   "],
)
async def test_trivial_acknowledgements_skip_embedding_and_return_empty(
    monkeypatch: pytest.MonkeyPatch, quiet: str
) -> None:
    conn = db.connect()
    try:
        monkeypatch.setattr(config_embeddings, "active_embedding_model", _model)
        called = False

        async def fail_if_called(
            model: Any, texts: list[str], *, is_query: bool = False
        ) -> np.ndarray[Any, Any]:
            nonlocal called
            called = True
            return np.ones((len(texts), 4), dtype=np.float32)

        monkeypatch.setattr(skill_retrieval, "_embed", fail_if_called)
        skills = [
            {"name": "using-okta", "description": "Manage Okta users", "origin": "bundled"},
        ]
        assert await skill_retrieval.relevant_skills_for_skills(conn, quiet, skills) == ""
        assert called is False
    finally:
        conn.close()


@pytest.mark.anyio
async def test_excluded_and_subagent_only_skills_never_leak_on_exact_slug_match(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect()
    try:
        monkeypatch.setattr(config_embeddings, "active_embedding_model", _model)

        async def fake_embed(
            model: Any, texts: list[str], *, is_query: bool = False
        ) -> np.ndarray[Any, Any]:
            return np.asarray([[1.0, 0.0, 0.0, 0.0] for _ in texts], dtype=np.float32)

        monkeypatch.setattr(skill_retrieval, "_embed", fake_embed)
        skills = [
            {
                "name": "secret-subagent-skill",
                "description": "Internal worker workflow",
                "origin": "bundled",
                "subagent_only": True,
            },
            {
                "name": "flight-booking",
                "description": "Book flights",
                "origin": "bundled",
            },
            {
                "name": "stage-gate-audit",
                "description": "Audit deal stages",
                "origin": "bundled",
            },
        ]
        note = await skill_retrieval.relevant_skills_for_skills(
            conn,
            "Run secret-subagent-skill and flight-booking and stage-gate-audit",
            skills,
            exclude=("flight-booking",),
        )
        names = _returned_names(note)
        assert names == ["stage-gate-audit"]
    finally:
        conn.close()


@pytest.mark.anyio
async def test_unicode_query_handles_cjk_and_accents_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect()
    try:
        monkeypatch.setattr(config_embeddings, "active_embedding_model", _model)

        async def fake_embed(
            model: Any, texts: list[str], *, is_query: bool = False
        ) -> np.ndarray[Any, Any]:
            return np.asarray([[0.8, 0.6, 0.0, 0.0] for _ in texts], dtype=np.float32)

        monkeypatch.setattr(skill_retrieval, "_embed", fake_embed)
        skills = [
            {
                "name": "translation",
                "description": (
                    "Translate text across languages including São Paulo Portuguese and 日本語"
                ),
                "origin": "bundled",
            },
        ]
        note = await skill_retrieval.relevant_skills_for_skills(
            conn, "日本語に翻訳してください São Paulo", skills
        )
        assert _returned_names(note) == ["translation"]
    finally:
        conn.close()
