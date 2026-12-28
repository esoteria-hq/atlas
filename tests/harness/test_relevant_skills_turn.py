"""Tests for compact <agent_skills> prompt and per-turn <relevant_skills> injection."""

from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, cast

import numpy as np
import pytest

from atlas import config_embeddings
from atlas.embedding_models import OPENAI_PROVIDER, CloudEmbeddingModel
from atlas.harness import conversation_notes, loop, task_note
from atlas.harness.compression import Compressor
from atlas.harness.control import RunControl
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport, StreamPart
from atlas.harness.prompt import build_system_prompt
from atlas.memory.store import MemoryStore
from atlas.store import db
from atlas.store.run_kind import kind_of
from atlas.store.sessions import DisplayMetadata, Message, add_message, create_session
from atlas.store.usage import Usage
from atlas.tools import instruction_parts, skill_guides, skill_retrieval
from atlas.tools.registry import (
    RETRIEVED_PER_TURN,
    ToolContext,
    assemble_tools,
    capability_names,
)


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

    # Default (no embeddings active): non-template static skill list, no RETRIEVED_PER_TURN marker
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
    assert instruction_parts.UNLISTED_TEMPLATES in static_prompt
    assert "- deal-management:" in static_prompt
    assert "- stage-gate-audit:" not in static_prompt

    # Active embedding model: compact <agent_skills> retains Grok+Atlas+site-* core skills +
    # connected guides while omitting non-core domain playbooks and role templates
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
    assert "- flight-booking:" in compact_prompt
    assert "- site-delta:" in compact_prompt
    assert "- voice:" in compact_prompt
    assert "- deal-management:" not in compact_prompt
    assert "- stage-gate-audit:" not in compact_prompt
    # Still dramatically smaller than static non-template prompt (saves ~25K+ chars)
    assert len(static_prompt) - len(compact_prompt) > 25_000


def test_core_skills_all_exist_on_disk_and_exclude_templates() -> None:
    from atlas.skills import catalog

    bundled = {s.name for s in catalog.catalog()}
    templates = skill_guides.template_skills()
    core = skill_guides.core_skills()

    assert bundled >= skill_guides.GROK_CORE_SKILLS
    assert bundled >= skill_guides.ATLAS_CORE_SKILLS
    assert not (skill_guides.GROK_CORE_SKILLS & templates)
    assert not (skill_guides.ATLAS_CORE_SKILLS & templates)
    assert any(name.startswith("site-") for name in core)


@pytest.mark.anyio
async def test_relevant_skills_excludes_already_listed_core_skills(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect()
    try:
        monkeypatch.setattr(config_embeddings, "active_embedding_model", _test_model)

        async def fake_embed(
            model: Any, texts: list[str], *, is_query: bool = False
        ) -> np.ndarray[Any, Any]:
            return np.asarray([[1.0, 0.0, 0.0] for _ in texts], dtype=np.float32)

        monkeypatch.setattr(skill_retrieval, "_embed", fake_embed)
        relevant = await skill_retrieval.relevant_skills_for_skills(
            conn,
            "Book a flight and audit stage gates",
            [
                {"name": "flight-booking", "description": "Book flights", "origin": "bundled"},
                {
                    "name": "stage-gate-audit",
                    "description": "Audit deal stages",
                    "origin": "bundled",
                },
            ],
            exclude=instruction_parts.CHAT_LOAD_FIRST | skill_guides.core_skills(),
        )
        assert "- stage-gate-audit:" in relevant
        assert "- flight-booking:" not in relevant
    finally:
        conn.close()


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


def test_skill_list_changes_surfaces_newly_connected_bundled_connector_guides_in_semantic_mode(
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
    assert "- using-hubspot:" not in compact_prompt
    assert "- using-google:" not in compact_prompt
    assert "- using-connected-apps:" not in compact_prompt

    live = [
        {
            "id": "bundled:using-hubspot",
            "name": "using-hubspot",
            "description": "Use when working with HubSpot CRM contacts, companies, and deals",
            "origin": "bundled",
        },
        {
            "id": "bundled:using-google",
            "name": "using-google",
            "description": "Use when working with Gmail, Google Calendar, or Drive",
            "origin": "bundled",
        },
        {
            "id": "bundled:using-connected-apps",
            "name": "using-connected-apps",
            "description": "Use when discovering or calling connected apps",
            "origin": "bundled",
        },
        {
            "id": "bundled:notion-find",
            "name": "notion-find",
            "description": "Search Notion pages and databases",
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
    added, _ = instruction_parts.skill_list_changes(live, compact_prompt)

    assert any(line.startswith("- using-hubspot:") for line in added)
    assert any(line.startswith("- using-google:") for line in added)
    assert any(line.startswith("- using-connected-apps:") for line in added)
    assert any(line.startswith("- my-custom-workflow:") for line in added)
    assert not any("notion-find" in line for line in added)
    assert not any("account-tiering" in line for line in added)


class _RecordingTransport:
    model = "test-model"
    reports_events = False

    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    def uses_background_model(self) -> bool:
        return True

    def uses_subagent_model(self) -> bool:
        return False

    def usable_tokens(self, _answer: int, _reasoning: int) -> int:
        return 200_000

    async def stream(
        self, request: ModelRequest, *, heard: Any = None
    ) -> AsyncIterator[StreamPart]:
        self.requests.append(request)
        yield ModelReply(
            text="Done.",
            tool_calls=[],
            usage=Usage(input_tokens=10, output_tokens=5),
            model=self.model,
        )


def _make_run(
    conn: Any,
    session_id: str,
    instructions: str,
    transport: _RecordingTransport,
) -> loop.RunContext:
    tools, catalog_tools = assemble_tools("chat")
    now = datetime(2026, 12, 9, 15, tzinfo=UTC)
    tool_context = ToolContext(session_id, MemoryStore(), conn)
    tool_context = replace(
        tool_context,
        catalog=replace(tool_context.catalog, tool_catalog=catalog_tools),
    )
    compressor = Compressor(
        conn,
        cast(OpenAITransport, transport),
        threshold_tokens=200_000,
        effort="low",
        rebuild_prompt=lambda _sid: instructions,
        clock=lambda: now,
    )
    return loop.RunContext(
        connection=conn,
        transport=cast(OpenAITransport, transport),
        session_id=session_id,
        instructions=instructions,
        tools=tools,
        effort="low",
        clock=lambda: now,
        zone=None,
        tool_context=tool_context,
        control=RunControl(),
        compressor=compressor,
    )


@pytest.mark.anyio
async def test_proactive_from_atlas_turn_attaches_relevant_skills_while_guards_hold(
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
                if "stage-gate" in t.lower() or "stage gate" in t.lower()
                else [0.0, 1.0, 0.0]
                for t in texts
            ]
            return np.asarray(rows, dtype=np.float32)

        monkeypatch.setattr(skill_retrieval, "_embed", fake_embed)
        instructions = f"<agent_skills>\n{RETRIEVED_PER_TURN}\n</agent_skills>"
        now = datetime(2026, 12, 9, 15, tzinfo=UTC).timestamp()

        create_session(conn, "s-proactive", source="job", model="test-model", now=now)
        add_message(
            conn,
            "s-proactive",
            Message(
                "user",
                "Run the weekly stage gate audit for Acme deals",
                display_metadata=DisplayMetadata(from_atlas=True),
            ),
            now=now,
        )
        transport = _RecordingTransport()
        run = _make_run(conn, "s-proactive", instructions, transport)
        _ = [event async for event in loop.run_turns(run)]
        assert len(transport.requests) == 1
        notes = [note.trusted for msg in transport.requests[0].history for note in msg.notes]
        assert any("<relevant_skills>" in text and "- stage-gate-audit:" in text for text in notes)

        for sid, message in (
            (
                "s-hidden",
                Message(
                    "user",
                    "Hidden stage gate instruction",
                    display_metadata=DisplayMetadata(from_atlas=True, hidden=True),
                ),
            ),
            (
                "s-summary",
                Message("user", "Summary of stage gate discussion", summary=True),
            ),
            (
                "s-assistant",
                Message("assistant", "Previous stage gate reply"),
            ),
        ):
            create_session(conn, sid, source="job", model="test-model", now=now)
            add_message(conn, sid, message, now=now)
            guarded_transport = _RecordingTransport()
            guarded_run = _make_run(conn, sid, instructions, guarded_transport)
            _ = [event async for event in loop.run_turns(guarded_run)]
            guarded_notes = [
                note.trusted for msg in guarded_transport.requests[0].history for note in msg.notes
            ]
            assert not any("<relevant_skills>" in text for text in guarded_notes), sid

        create_session(conn, "s-noted", source="job", model="test-model", now=now)
        msg_id = add_message(
            conn,
            "s-noted",
            Message(
                "user",
                "Already noted stage gate audit",
                display_metadata=DisplayMetadata(from_atlas=True),
            ),
            now=now,
        )
        noted_transport = _RecordingTransport()
        noted_run = _make_run(conn, "s-noted", instructions, noted_transport)
        noted_run.noted = True
        noted_run.note_on = msg_id
        _ = [event async for event in loop.run_turns(noted_run)]
        assert noted_run.relevant_skills == ""
    finally:
        conn.close()


def _relevant_block(*skill_lines: str) -> str:
    return "\n".join(
        [
            "<relevant_skills>",
            "Skills retrieved as potentially relevant to this message:",
            *skill_lines,
            "</relevant_skills>",
        ]
    )


def test_task_note_deduplicates_relevant_skills_across_turns_and_refreshes_after_compaction() -> (
    None
):
    from atlas.store.sessions import StoredNote

    conn = db.connect()
    try:
        as_of = datetime(2026, 12, 9, 15, tzinfo=UTC)
        frozen = f"<agent_skills>\n{RETRIEVED_PER_TURN}\n</agent_skills>"
        stakeholder = "- stakeholder-map: Map key decision makers at an account"
        stage_gate = "- stage-gate-audit: Audit deal stage gates"
        deal_mgmt = "- deal-management: Track deal progression and next steps"
        block_ab = _relevant_block(stakeholder, stage_gate)
        block_ac = _relevant_block(stakeholder, deal_mgmt)

        def build(history: list[Message], skills: str) -> str:
            return task_note.task_note(
                conn,
                None,
                frozen_prompt=frozen,
                tools=[],
                history=history,
                skill_note="",
                relevant_skills=skills,
                closing_request=None,
                reminding=False,
                as_of=as_of,
            ).trusted

        trusted1 = build([Message("user", "Turn 1")], block_ab)
        assert "<relevant_skills>" in trusted1
        assert "- stakeholder-map:" in trusted1 and "- stage-gate-audit:" in trusted1

        history2 = [
            Message("user", "Turn 1", notes=(StoredNote(trusted=trusted1),)),
            Message("assistant", "Done."),
            Message("user", "Turn 2"),
        ]
        trusted2_dupes = build(history2, block_ab)
        assert "<relevant_skills>" not in trusted2_dupes
        assert "</relevant_skills>" not in trusted2_dupes

        trusted2_partial = build(history2, block_ac)
        assert "<relevant_skills>" in trusted2_partial
        assert "- deal-management:" in trusted2_partial
        assert "- stakeholder-map:" not in trusted2_partial

        compacted = [Message("user", "Compacted summary", summary=True), Message("user", "Turn 3")]
        trusted3 = build(compacted, block_ab)
        assert "<relevant_skills>" in trusted3
        assert "- stakeholder-map:" in trusted3 and "- stage-gate-audit:" in trusted3
    finally:
        conn.close()
