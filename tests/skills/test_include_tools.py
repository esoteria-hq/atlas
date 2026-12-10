"""Skill `include_tools` frontmatter parsing, catalog metadata, and security-gated resolution."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.memory.store import MemoryStore
from atlas.skills import catalog
from atlas.store import connections as stored_connections
from atlas.store import tasks
from atlas.store.db import connect
from atlas.store.sessions import create_session
from atlas.store.tasks import Task
from atlas.tools import skills as skill_tools
from atlas.tools.discovery import resolve_included_tools
from atlas.tools.registry import (
    CALL_DYNAMIC_TOOL,
    GET_DYNAMIC_TOOLS,
    ToolContext,
    definitions,
    dispatch,
    namespace_of,
)
from atlas.tools.tool_context import CatalogContext, RunContext

pytestmark = pytest.mark.anyio


def _write_skill(home: Path, name: str, frontmatter: str, body: str = "Steps.") -> Path:
    root = home / "skills" / name
    root.mkdir(parents=True, exist_ok=True)
    (root / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: Workflow for {name}\n{frontmatter}---\n{body}\n"
    )
    return root


def _personal(name: str) -> catalog.Skill:
    return next(s for s in catalog.catalog() if s.id == f"personal:{name}")


def _persisted_task(
    db: sqlite3.Connection,
    session_id: str,
    *,
    toolset: str,
    subagent_type: str | None = None,
    readonly: bool = False,
    parent_id: str | None = None,
) -> Task:
    create_session(db, session_id, source="chat", model="gpt-6-luna", now=1.0)
    return tasks.begin(
        db,
        session_id=session_id,
        message_id=1,
        instruction="Test task",
        trigger="chat",
        toolset=toolset,
        owner="owner-1",
        now=1.0,
        parent_id=parent_id,
        subagent_type=subagent_type,
        readonly=readonly,
    )


def test_parse_include_tools_space_separated_and_yaml_list(isolated_home: Path) -> None:
    _write_skill(
        isolated_home,
        "spaced",
        "include_tools: CreateLinearIssue EditLinearIssue CreateLinearIssue\n",
    )
    _write_skill(
        isolated_home,
        "listed",
        "include_tools:\n  - CreateLinearIssue\n  - linear\n  - EditLinearIssue\n",
    )

    spaced = _personal("spaced")
    listed = _personal("listed")

    assert spaced.include_tools == ("CreateLinearIssue", "EditLinearIssue")
    assert listed.include_tools == ("CreateLinearIssue", "linear", "EditLinearIssue")
    assert "include_tools" not in spaced.view()

    meta = {entry["name"]: entry for entry in json.loads(catalog.metadata([spaced, listed]))}
    assert meta["spaced"]["include_tools"] == ["CreateLinearIssue", "EditLinearIssue"]
    assert meta["listed"]["include_tools"] == ["CreateLinearIssue", "linear", "EditLinearIssue"]


def test_parse_include_tools_ignores_malformed_and_unknown_entries(isolated_home: Path) -> None:
    _write_skill(
        isolated_home,
        "messy-list",
        (
            "include_tools:\n"
            "  - ListRolodexHistory\n"
            "  - 123\n"
            "  - null\n"
            "  - ''\n"
            "  - --bad-flag\n"
            "  - UnknownToolName\n"
            "  - true\n"
        ),
    )
    _write_skill(isolated_home, "messy-scalar", "include_tools: 42\n")
    _write_skill(isolated_home, "messy-map", "include_tools:\n  nested: value\n")

    assert _personal("messy-list").include_tools == ("ListRolodexHistory", "UnknownToolName")
    assert _personal("messy-scalar").include_tools == ()
    assert _personal("messy-map").include_tools == ()
    assert _personal("messy-list").problem is None
    assert _personal("messy-scalar").problem is None
    assert _personal("messy-map").problem is None


def test_resolve_included_tools_expands_namespaces_and_respects_connections(
    isolated_home: Path,
) -> None:
    del isolated_home
    chat_catalog = definitions("chat")
    offered = frozenset(tool["name"] for tool in chat_catalog)
    with closing(connect()) as db:
        ctx = ToolContext(
            "s-res",
            MemoryStore(),
            db,
            catalog=CatalogContext(tool_catalog=chat_catalog, offered=offered),
        )
        disconnected = resolve_included_tools(
            ("linear", "CreateLinearIssue", "ListRolodexHistory", "NoSuchTool"),
            ctx,
        )
        assert [t["name"] for t in disconnected] == ["ListRolodexHistory"]

        conn = stored_connections.save_connection(
            db,
            provider="linear",
            address="eng@acme.com",
            name="Acme Linear",
            scopes=("read", "write"),
            now=100.0,
        )
        stored_connections.mark_needs_reconnect(db, conn, "token expired")
        reconnecting = resolve_included_tools(("linear", "CreateLinearIssue"), ctx)
        assert reconnecting == []

        stored_connections.save_connection(
            db,
            provider="linear",
            address="eng@acme.com",
            name="Acme Linear",
            scopes=("read", "write"),
            now=102.0,
        )
        connected = resolve_included_tools(("linear",), ctx)
        expected_linear = sorted(
            tool["name"] for tool in chat_catalog if namespace_of(tool["name"]) == "linear"
        )
        assert expected_linear
        assert [t["name"] for t in connected] == expected_linear


def test_resolve_included_tools_never_discloses_unoffered_or_bridges(isolated_home: Path) -> None:
    del isolated_home
    chat_catalog = definitions("chat")
    with closing(connect()) as db:
        ctx = ToolContext(
            "s-unoffered",
            MemoryStore(),
            db,
            catalog=CatalogContext(
                tool_catalog=chat_catalog,
                offered=frozenset({"Skill", GET_DYNAMIC_TOOLS, CALL_DYNAMIC_TOOL}),
            ),
        )
        resolved = resolve_included_tools(
            ("ListRolodexHistory", GET_DYNAMIC_TOOLS, CALL_DYNAMIC_TOOL, "atlas"),
            ctx,
        )
        assert [t["name"] for t in resolved] == ["Skill"]


def test_resolve_included_tools_blocks_sealed_readonly_and_clone_forbidden_tools(
    isolated_home: Path,
) -> None:
    del isolated_home
    chat_catalog = definitions("chat")
    offered = frozenset(tool["name"] for tool in chat_catalog)
    with closing(connect()) as db:
        parent = _persisted_task(db, "s-parent", toolset="chat")

        sealed_ctx = ToolContext(
            "s-sealed",
            MemoryStore(),
            db,
            run_state=RunContext(task=_persisted_task(db, "s-sealed", toolset="financial")),
            catalog=CatalogContext(tool_catalog=chat_catalog, offered=offered),
        )
        assert (
            resolve_included_tools(("ListRolodexHistory", "WriteCanvas", "EditFile"), sealed_ctx)
            == []
        )

        ro_ctx = ToolContext(
            "s-ro",
            MemoryStore(),
            db,
            run_state=RunContext(
                task=_persisted_task(
                    db,
                    "s-ro",
                    toolset="child",
                    subagent_type="executor",
                    readonly=True,
                    parent_id=parent.id,
                )
            ),
            catalog=CatalogContext(tool_catalog=chat_catalog, offered=offered),
        )
        ro_resolved = resolve_included_tools(
            ("WriteCanvas", "EditFile", "ListRolodexHistory"), ro_ctx
        )
        assert "WriteCanvas" not in [t["name"] for t in ro_resolved]
        assert "EditFile" not in [t["name"] for t in ro_resolved]

        clone_ctx = ToolContext(
            "s-clone",
            MemoryStore(),
            db,
            run_state=RunContext(
                task=_persisted_task(
                    db,
                    "s-clone",
                    toolset="chat",
                    subagent_type="clone",
                    readonly=True,
                    parent_id=parent.id,
                )
            ),
            catalog=CatalogContext(tool_catalog=chat_catalog, offered=offered),
        )
        clone_resolved = resolve_included_tools(
            ("Task", "WriteCanvas", "UpdateMemory", "ListRolodexHistory"),
            clone_ctx,
        )
        names = [t["name"] for t in clone_resolved]
        assert "Task" not in names
        assert "WriteCanvas" not in names
        assert "UpdateMemory" not in names
        assert "ListRolodexHistory" in names


async def test_skill_view_emits_disclosed_tools_only_for_permitted_entries(
    isolated_home: Path,
) -> None:
    _write_skill(
        isolated_home,
        "rolodex-audit",
        "include_tools: ListRolodexHistory CreateLinearIssue NoSuchTool\n",
        body="Use ListRolodexHistory directly.",
    )
    chat_catalog = definitions("chat")
    offered = frozenset(tool["name"] for tool in chat_catalog)
    with closing(connect()) as db:
        ctx = ToolContext(
            "s-skill-view",
            MemoryStore(),
            db,
            catalog=CatalogContext(tool_catalog=chat_catalog, offered=offered),
        )
        result = json.loads(await skill_tools.view({"name": "rolodex-audit"}, ctx))

    assert result["disclosed_tools"] == ["ListRolodexHistory"]
    assert "Use ListRolodexHistory directly." in result["content"]


async def test_clone_and_readonly_subagents_refuse_direct_calls_to_forbidden_tools(
    isolated_home: Path,
) -> None:
    del isolated_home
    chat_catalog = definitions("chat")
    offered = frozenset(tool["name"] for tool in chat_catalog)
    with closing(connect()) as db:
        parent = _persisted_task(db, "s-parent-refuse", toolset="chat")
        clone_ctx = ToolContext(
            "s-clone-refuse",
            MemoryStore(),
            db,
            run_state=RunContext(
                task=_persisted_task(
                    db,
                    "s-clone-refuse",
                    toolset="chat",
                    subagent_type="clone",
                    readonly=True,
                    parent_id=parent.id,
                )
            ),
            catalog=CatalogContext(tool_catalog=chat_catalog, offered=offered),
        )
        clone_out = await dispatch(
            "WriteCanvas", json.dumps({"title": "x"}), clone_ctx, offered=offered
        )
        assert not clone_out.ok
        assert json.loads(clone_out.output)["category"] == "not_permitted"

        ro_ctx = ToolContext(
            "s-ro-refuse",
            MemoryStore(),
            db,
            run_state=RunContext(
                task=_persisted_task(
                    db,
                    "s-ro-refuse",
                    toolset="child",
                    subagent_type="executor",
                    readonly=True,
                    parent_id=parent.id,
                )
            ),
            catalog=CatalogContext(tool_catalog=chat_catalog, offered=offered),
        )
        ro_out = await dispatch("WriteCanvas", json.dumps({"title": "x"}), ro_ctx, offered=offered)
        assert not ro_out.ok
        assert json.loads(ro_out.output)["category"] == "not_permitted"
