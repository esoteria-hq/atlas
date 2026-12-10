"""Tests for compact <agent_skills> prompt and per-turn <relevant_skills> injection."""

from datetime import UTC, datetime
from typing import Any

import numpy as np
import pytest

from atlas import config_embeddings
from atlas.embedding_models import OPENAI_PROVIDER, CloudEmbeddingModel
from atlas.harness import conversation_notes, task_note
from atlas.harness.prompt import build_system_prompt
from atlas.store import db
from atlas.store.run_kind import kind_of
from atlas.store.sessions import Message
from atlas.tools import instruction_parts, skill_retrieval
from atlas.tools.registry import RETRIEVED_PER_TURN, assemble_tools, capability_names


def _test_model() -> CloudEmbeddingModel:
    return CloudEmbeddingModel(
        id="openai:test-3d",
        name="Test 3D",
        provider=OPENAI_PROVIDER,
        model="test-3d",
        dimensions=3,
        floor=0.25,
    )


def test_agent_skills_block_compacts_when_embeddings_active_and_stays_full_when_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tools, catalog_tools = assemble_tools("chat")
    names = capability_names(tools, catalog_tools)

    # Default (no embeddings active): full static skill list, no RETRIEVED_PER_TURN marker
    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: None)
    static_prompt = build_system_prompt(
        kind=kind_of("chat", None),
        trigger="chat",
        model="deepseek-flash",
        started_at=datetime(2026, 12, 9, 15, tzinfo=UTC),
        zone=None,
        tool_names=names,
        connected=("glean",),
    )
    assert RETRIEVED_PER_TURN not in static_prompt
    assert len(static_prompt) > 95_000

    # Active embedding model: compact <agent_skills> with load-first rules + connected guide only
    monkeypatch.setattr(config_embeddings, "active_embedding_model", _test_model)
    compact_prompt = build_system_prompt(
        kind=kind_of("chat", None),
        trigger="chat",
        model="deepseek-flash",
        started_at=datetime(2026, 12, 9, 15, tzinfo=UTC),
        zone=None,
        tool_names=names,
        connected=("glean",),
    )
    assert RETRIEVED_PER_TURN in compact_prompt
    assert "- using-glean:" in compact_prompt
    assert "- unblock-research:" in compact_prompt
    # Far smaller than the static prompt (saves ~60K+ chars)
    assert len(static_prompt) - len(compact_prompt) > 55_000


def test_skill_list_changes_does_not_redump_bundled_skills_for_compact_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tools, catalog_tools = assemble_tools("chat")
    names = capability_names(tools, catalog_tools)
    monkeypatch.setattr(config_embeddings, "active_embedding_model", _test_model)
    compact_prompt = build_system_prompt(
        kind=kind_of("chat", None),
        trigger="chat",
        model="deepseek-flash",
        started_at=datetime(2026, 12, 9, 15, tzinfo=UTC),
        zone=None,
        tool_names=names,
        connected=(),
    )

    live = [
        {
            "id": "bundled:unblock-research",
            "name": "unblock-research",
            "description": "Unblock research description",
            "origin": "bundled",
        },
        {
            "id": "bundled:account-tiering",
            "name": "account-tiering",
            "description": "Scores and tiers accounts",
            "origin": "bundled",
        },
        {
            "id": "personal:my-custom-workflow",
            "name": "my-custom-workflow",
            "description": "Custom personal workflow added later",
            "origin": "personal",
        },
    ]
    added, gone = instruction_parts.skill_list_changes(live, compact_prompt)
    assert not any("account-tiering" in line for line in added)
    assert any("my-custom-workflow" in line for line in added)
    assert "account-tiering" not in gone


@pytest.mark.anyio
async def test_task_note_attaches_relevant_skills_in_trusted_section(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect()
    try:
        monkeypatch.setattr(config_embeddings, "active_embedding_model", _test_model)

        async def fake_embed(
            model: Any, texts: list[str], *, is_query: bool = False
        ) -> np.ndarray[Any, Any]:
            rows = [
                [1.0, 0.0, 0.0]
                if "stakeholder" in t.lower() or "decision" in t.lower()
                else [0.0, 1.0, 0.0]
                for t in texts
            ]
            return np.asarray(rows, dtype=np.float32)

        monkeypatch.setattr(skill_retrieval, "_embed", fake_embed)
        relevant = await skill_retrieval.relevant_skills_for_skills(
            conn,
            "Map the key decision makers at Acme",
            [
                {
                    "name": "stakeholder-map",
                    "description": "Map key decision makers at an account",
                    "origin": "bundled",
                }
            ],
        )
        note = task_note.task_note(
            conn,
            None,
            frozen_prompt=f"<agent_skills>\n{RETRIEVED_PER_TURN}\n</agent_skills>",
            tools=[],
            history=[Message("user", "Map the key decision makers at Acme")],
            skill_note="",
            relevant_skills=relevant,
            closing_request=None,
            reminding=False,
            as_of=datetime(2026, 12, 9, 15, tzinfo=UTC),
        )
        assert "<relevant_skills>" in note.trusted
        assert "- stakeholder-map:" in note.trusted
        assert conversation_notes is not None
    finally:
        conn.close()
