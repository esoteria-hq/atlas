"""Tests for SQLite skill embedding cache, cloud embeddings client, and semantic retrieval."""

import json
from typing import Any

import httpx
import numpy as np
import pytest

from atlas import config_embeddings
from atlas.embedding_models import OPENAI_PROVIDER, OPENAI_SMALL, CloudEmbeddingModel
from atlas.integrations import cloud_embeddings
from atlas.store import db, skill_embeddings
from atlas.tools import skill_retrieval


def test_skill_embeddings_store_isolates_models_and_hashes() -> None:
    conn = db.connect()
    try:
        v1 = np.array([1.0, 0.0], dtype=np.float32)
        v2 = np.array([0.0, 1.0], dtype=np.float32)
        skill_embeddings.save_vectors(
            conn,
            "model-a",
            [("alpha", "h1", v1.tobytes()), ("beta", "h2", v2.tobytes())],
        )
        skill_embeddings.save_vectors(conn, "model-b", [("alpha", "h1", v2.tobytes())])

        loaded_a = skill_embeddings.load_vectors(conn, "model-a")
        loaded_b = skill_embeddings.load_vectors(conn, "model-b")
        assert set(loaded_a.keys()) == {"alpha", "beta"}
        assert loaded_a["alpha"][0] == "h1"
        assert np.allclose(np.frombuffer(loaded_a["alpha"][1], dtype=np.float32), v1)
        assert set(loaded_b.keys()) == {"alpha"}
        assert np.allclose(np.frombuffer(loaded_b["alpha"][1], dtype=np.float32), v2)
    finally:
        conn.close()


@pytest.mark.anyio
async def test_cloud_embeddings_embeds_and_checks_key() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer sk-secret-123"
        body = json.loads(request.content.decode())
        inputs: list[str] = body["input"]
        return httpx.Response(
            200,
            json={"data": [{"index": idx, "embedding": [3.0, 4.0]} for idx in range(len(inputs))]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as client:
        vecs = await cloud_embeddings.embed_cloud(
            OPENAI_SMALL, "sk-secret-123", ["hello", "world"], http=client
        )
        assert vecs.shape == (2, 2)
        assert np.allclose(vecs[0], [0.6, 0.8])
        check = await cloud_embeddings.check_key(OPENAI_SMALL, "sk-secret-123", http=client)
        assert check.works is True

    def bad_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "Invalid API key"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(bad_handler)) as client:
        check = await cloud_embeddings.check_key(OPENAI_SMALL, "sk-secret-123", http=client)
        assert check.works is False
        assert "sk-secret-123" not in check.said


@pytest.mark.anyio
async def test_skill_retrieval_caches_vectors_includes_guides_and_applies_floor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect()
    try:
        test_model = CloudEmbeddingModel(
            id="openai:test-3d",
            name="Test 3D",
            provider=OPENAI_PROVIDER,
            model="test-3d",
            dimensions=3,
            floor=0.25,
        )
        monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: test_model)

        embed_calls: list[list[str]] = []

        async def fake_embed(
            model: Any, texts: list[str], *, is_query: bool = False
        ) -> np.ndarray[Any, Any]:
            embed_calls.append(list(texts))
            rows: list[list[float]] = []
            for text in texts:
                lower = text.lower()
                if "glean" in lower or "soc 2" in lower:
                    rows.append([1.0, 0.0, 0.0])
                elif "stakeholder" in lower or "decision" in lower:
                    rows.append([0.0, 1.0, 0.0])
                else:
                    rows.append([0.0, 0.0, 1.0])
            return np.asarray(rows, dtype=np.float32)

        monkeypatch.setattr(skill_retrieval, "_embed", fake_embed)

        skills = [
            {
                "name": "unblock-research",
                "description": "Mandatory load-first skill",
                "origin": "bundled",
            },
            {
                "name": "using-glean",
                "description": "Search internal company docs in Glean",
                "origin": "bundled",
            },
            {
                "name": "stakeholder-map",
                "description": "Map key decision makers at an account",
                "origin": "bundled",
            },
            {
                "name": "unrelated-skill",
                "description": "Water your houseplants",
                "origin": "bundled",
            },
        ]

        # First call embeds the 3 non-load-first skills + 1 query
        note = await skill_retrieval.relevant_skills_for_skills(
            conn, "Search Glean for SOC 2 docs", skills
        )
        assert "<relevant_skills>" in note
        assert "- using-glean:" in note
        assert "- unblock-research:" not in note
        assert "- unrelated-skill:" not in note
        assert len(embed_calls) == 2

        # Second call reuses SQLite cache -> only embeds the query (1 call)
        embed_calls.clear()
        note2 = await skill_retrieval.relevant_skills_for_skills(
            conn, "Who are the decision makers?", skills
        )
        assert "- stakeholder-map:" in note2
        assert "- using-glean:" not in note2
        assert len(embed_calls) == 1

        # Floor filters everything out when orthogonal -> empty string
        async def orthogonal_embed(
            model: Any, texts: list[str], *, is_query: bool = False
        ) -> np.ndarray[Any, Any]:
            return np.zeros((len(texts), 3), dtype=np.float32)

        monkeypatch.setattr(skill_retrieval, "_embed", orthogonal_embed)
        assert await skill_retrieval.relevant_skills_for_skills(conn, "thanks!", skills) == ""

        # Graceful fallback when embedder raises
        async def failing_embed(
            model: Any, texts: list[str], *, is_query: bool = False
        ) -> np.ndarray[Any, Any]:
            raise RuntimeError("network down")

        monkeypatch.setattr(skill_retrieval, "_embed", failing_embed)
        assert await skill_retrieval.relevant_skills_for_skills(conn, "Search Glean", skills) == ""
    finally:
        conn.close()


@pytest.mark.anyio
async def test_skill_retrieval_lexical_fallback_works_without_embeddings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect()
    try:
        monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: None)
        skills = [
            {
                "name": "unblock-research",
                "description": "Mandatory load-first skill",
                "origin": "bundled",
            },
            {
                "name": "using-stripe",
                "description": "Audit Stripe invoices, subscriptions, and duplicate charges",
                "origin": "bundled",
            },
            {
                "name": "using-hubspot",
                "description": "Update HubSpot CRM deals and pipeline stages",
                "origin": "bundled",
            },
            {
                "name": "unrelated-skill",
                "description": "Water your houseplants on Tuesdays",
                "origin": "bundled",
            },
        ]
        note = await skill_retrieval.relevant_skills_for_skills(
            conn, "audit my Stripe invoices for duplicate charges", skills
        )
        assert "<relevant_skills>" in note
        assert "- using-stripe:" in note
        assert "- unblock-research:" not in note
        assert "- unrelated-skill:" not in note

        assert await skill_retrieval.relevant_skills_for_skills(conn, "thanks!", skills) == ""
        assert await skill_retrieval.relevant_skills_for_skills(conn, "hello there", skills) == ""
    finally:
        conn.close()
