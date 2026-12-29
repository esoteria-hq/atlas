"""Tests for the read-only `codeExplorer` subagent type, manifest, prompt, and routing."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import SecretStr

from atlas import config
from atlas.harness import code_worktree_delegation
from atlas.harness.delegation import subagent_tools
from atlas.harness.subagent_routing import TurnRouter
from atlas.store import code_sessions, model_keys, tasks
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_system_prompt, frozen_tools
from atlas.store.sessions import Message, add_message, create_session
from atlas.tools.registry import (
    tools_in,
)

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 24, 6, 30, tzinfo=UTC)


@pytest.fixture
def connection(isolated_home: Path) -> Iterator[sqlite3.Connection]:
    del isolated_home
    with closing(connect()) as opened:
        yield opened


async def test_code_explorer_delegation_freezes_readonly_code_tools_and_rejects_worktree(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    create_session(
        connection,
        "parent-code",
        source="chat",
        model="gpt-6-luna",
        now=NOW.timestamp(),
        surface="code",
    )
    code_sessions.upsert(
        connection,
        code_sessions.CodeSession(
            session_id="parent-code",
            workspace_root=str(workspace),
            branch="main",
            approval_mode="auto",
            updated_at=NOW.timestamp(),
        ),
    )
    msg_id = add_message(
        connection, "parent-code", Message("user", "Explore repo"), now=NOW.timestamp()
    )
    parent = tasks.begin(
        connection,
        session_id="parent-code",
        message_id=msg_id,
        instruction="Explore repo",
        trigger="chat",
        toolset="code",
        owner="owner",
        now=NOW.timestamp(),
    )

    offered = frozenset(tools_in("code"))
    permitted = subagent_tools(
        connection, "codeExplorer", readonly=False, parent=parent, offered=offered
    )
    assert permitted == frozenset({"CodeRead", "CodeGrep", "CodeGlob", "CodeSkill", "CodeSymbols"})

    rejected = await code_worktree_delegation.prepare_code_child(
        connection,
        code_worktree_delegation.CodeChildRequest(
            parent=parent,
            child_session_id="child-wt",
            subagent_type="codeExplorer",
            description="Explore auth",
            readonly=False,
            isolated_worktree=True,
            resumed=None,
            permitted=permitted,
            instructions="Map auth flow.",
            now=NOW.timestamp(),
        ),
    )
    assert rejected.error is not None
    assert "isolated_worktree" in rejected.error

    prepared = await code_worktree_delegation.prepare_code_child(
        connection,
        code_worktree_delegation.CodeChildRequest(
            parent=parent,
            child_session_id="child-explore",
            subagent_type="codeExplorer",
            description="Explore auth",
            readonly=False,
            isolated_worktree=False,
            resumed=None,
            permitted=permitted,
            instructions="Map auth flow.",
            now=NOW.timestamp(),
        ),
    )
    assert prepared.error is None
    child_code = code_sessions.get(connection, "child-explore")
    assert child_code is not None
    assert child_code.approval_mode == "plan"
    assert child_code.workspace_root == str(workspace)

    tool_names = {tool["name"] for tool in frozen_tools(connection, "child-explore")}
    assert tool_names == {"CodeRead", "CodeGrep", "CodeGlob", "CodeSkill", "CodeSymbols"}
    frozen = frozen_system_prompt(connection, "child-explore") or ""
    assert "codeExplorer" in frozen
    assert str(workspace) in frozen
    assert "Map auth flow." in frozen


def test_turn_router_uses_low_effort_for_code_explorer_by_default(
    connection: sqlite3.Connection,
) -> None:
    create_session(connection, "parent-s", source="chat", model="gpt-6-luna", now=NOW.timestamp())
    msg_id = add_message(connection, "parent-s", Message("user", "Inspect"), now=NOW.timestamp())
    parent = tasks.begin(
        connection,
        session_id="parent-s",
        message_id=msg_id,
        instruction="Inspect",
        trigger="chat",
        toolset="code",
        owner="owner",
        now=NOW.timestamp(),
    )
    create_session(connection, "child-s", source="job", model="gpt-6-luna", now=NOW.timestamp())
    child_msg = add_message(
        connection, "child-s", Message("user", "Find symbols"), now=NOW.timestamp()
    )
    child = tasks.begin(
        connection,
        session_id="child-s",
        message_id=child_msg,
        instruction="Find symbols",
        trigger="job",
        toolset="child",
        owner="owner",
        now=NOW.timestamp(),
        parent_id=parent.id,
        subagent_type="codeExplorer",
    )

    lm = config.language_model()
    router = TurnRouter(
        None,
        language_model=lm,
        profile="dev",
        database=connection,
        clock=lambda: NOW,
    )
    assert router.effort_for(child, model=lm.model) == "low"

    model_keys.save_subagent_provider(
        connection,
        model_keys.SubagentProviderSpec(
            provider="openai",
            model=lm.model,
            key=SecretStr("sk-test-subagent-key"),
            effort="medium",
        ),
        now=NOW.timestamp(),
    )
    assert router.effort_for(child, model=lm.model) == "medium"
