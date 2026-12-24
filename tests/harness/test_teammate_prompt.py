"""Teammate prompt block and template vocabulary guidance for direct AtlasCode calls."""

from __future__ import annotations

from contextlib import closing

from atlas.harness.teammate_prompt import teammate_block
from atlas.marketplace_templates import ATLAS_TERMS_NOTE
from atlas.store import db, sessions, teammates
from atlas.store.sessions import ChatOptions
from atlas.store.teammates import TeammateCreateOptions


def test_teammate_prompt_and_terms_note_call_atlas_code_directly() -> None:
    with closing(db.connect()) as database:
        member = teammates.create_teammate(
            database,
            TeammateCreateOptions(
                name="Proto Bot",
                label="Prototyper",
                description="Builds prototypes in local repos.",
                template_slug="proto-bot",
            ),
            now=1_797_600_000.0,
        )
        block = teammate_block(database, member.session_id)

        direct_session_id = "direct-no-teammate"
        sessions.create_session(
            database,
            direct_session_id,
            source="chat",
            model="gpt-6-luna",
            chat_options=ChatOptions(chat_mode="direct"),
            now=1_797_600_000.0,
        )
        assert teammate_block(database, direct_session_id) == ""

    assert "Call AtlasCode directly by name" in block
    assert "never Task or CodingAgent for local/device repositories" in block
    assert "create_worktree=true" in block
    assert "auto_create_pr=true" in block
    assert 'toolName="AtlasCode"' not in block
    assert "toolName='AtlasCode'" not in block
    assert "CallDynamicTool" not in block

    assert "call AtlasCode directly by name" in ATLAS_TERMS_NOTE
    assert "never Task or CodingAgent for local/device repositories" in ATLAS_TERMS_NOTE
    assert "CallDynamicTool" not in ATLAS_TERMS_NOTE
