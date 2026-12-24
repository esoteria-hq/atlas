"""Tests proving `surface="code"` can discover/invoke `custom_mcp` tools and `AskUserQuestion`."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

import atlas.tools
from atlas.harness.code_prompt import CodePromptInput, build_code_prompt
from atlas.integrations.custom_mcp import discover
from atlas.integrations.providers import Providers
from atlas.memory.store import MemoryStore
from atlas.store import code_sessions, custom_mcp, sessions, tasks
from atlas.store.code_sessions import CodeSession
from atlas.store.db import connect
from atlas.store.sessions import Message
from atlas.tools.discovery import defined
from atlas.tools.registry import assemble_tools, dispatch
from atlas.tools.tool_context import (
    DecisionContext,
    JsonObject,
    RunContext,
    ServiceContext,
    ToolContext,
)
from atlas.tools.toolsets import ASK_USER_QUESTION, TOOLSETS

assert atlas.tools

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


class _FakeMcpServer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.tools: list[dict[str, Any]] = [
            {
                "name": "list_issues",
                "description": "List open Linear engineering issues for a team.",
                "inputSchema": {
                    "type": "object",
                    "properties": {"team": {"type": "string"}},
                    "required": ["team"],
                },
            }
        ]

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        method = body["method"]
        result: dict[str, Any] = {}
        if method == "initialize":
            result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}}
        elif method == "tools/list":
            result = {"tools": self.tools}
        elif method == "tools/call":
            params = body["params"]
            self.calls.append((params["name"], dict(params.get("arguments") or {})))
            result = {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps({"issues": [{"id": "ENG-42", "title": "Fix CodeRead"}]}),
                    }
                ]
            }
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body.get("id"), "result": result})


def _setup_code_task(
    db: sqlite3.Connection, workspace: Path, session_id: str = "s-code-mcp"
) -> tasks.Task:
    sessions.create_session(
        db,
        session_id,
        source="chat",
        model="test-model",
        now=NOW.timestamp(),
        surface="code",
    )
    code_sessions.upsert(
        db,
        CodeSession(
            session_id=session_id,
            workspace_root=str(workspace),
            approval_mode="auto",
            updated_at=NOW.timestamp(),
        ),
    )
    msg_id = sessions.add_message(
        db, session_id, Message("user", "Check open issues in Linear"), now=NOW.timestamp()
    )
    return tasks.begin(
        db,
        session_id=session_id,
        message_id=msg_id,
        instruction="Check open issues in Linear",
        trigger="chat",
        toolset="code",
        owner="test",
        now=NOW.timestamp(),
    )


def test_code_toolset_eagerly_exposes_mcp_and_ask_user_without_bridges() -> None:
    expected_new = {ASK_USER_QUESTION, "SearchAppActions", "RunAppAction"}
    assert expected_new <= set(TOOLSETS["code"])
    assert defined("code") == frozenset(TOOLSETS["code"])

    tools, catalog = assemble_tools("code", users_own=True)
    tool_names = {t["name"] for t in tools}
    catalog_names = {t["name"] for t in catalog}
    assert expected_new <= tool_names
    assert expected_new <= catalog_names
    assert "GetDynamicTools" not in tool_names
    assert "CallDynamicTool" not in tool_names
    assert "SendToUser" not in tool_names
    assert "SendEmail" not in tool_names


def test_code_session_discovers_and_invokes_custom_mcp_tool(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    task = _setup_code_task(db, tmp_path)
    server = _FakeMcpServer()
    providers = Providers(
        custom_http=httpx.AsyncClient(transport=httpx.MockTransport(server.handle))
    )
    discovered = asyncio.run(discover(providers.custom_http, "https://mcp.linear.example/mcp", ""))
    saved = custom_mcp.save(
        db,
        name="Linear MCP",
        url="https://mcp.linear.example/mcp",
        auth="anonymous",
        tools=[{**tool, "enabled": True, "digest": custom_mcp.digest(tool)} for tool in discovered],
        now=NOW.timestamp(),
    )

    async def _inspect_read(
        _provider: str, _payload: JsonObject, _context: ToolContext
    ) -> JsonObject:
        return {"kind": "read", "summary": "List Linear issues", "targets": ["ENG"]}

    async def _allow_scope(_name: str, _args: JsonObject, _context: ToolContext) -> bool:
        return True

    context = ToolContext(
        session_id=task.session_id,
        memory=MemoryStore(),
        database=db,
        clock=lambda: NOW,
        services=ServiceContext(providers=providers),
        run_state=RunContext(trigger="chat", tool_call_id="call-1", task=task),
        decision=DecisionContext(authorize=_allow_scope, inspect_action=_inspect_read),
    )
    offered = frozenset(TOOLSETS["code"])

    search_outcome = asyncio.run(
        dispatch(
            "SearchAppActions",
            json.dumps({"app": "custom_mcp", "query": "issues"}),
            context,
            offered=offered,
        )
    )
    assert search_outcome.ok is True
    searched = json.loads(search_outcome.output)
    assert len(searched["actions"]) == 1
    action = searched["actions"][0]
    assert action["app"] == "custom_mcp"
    assert action["connection"] == saved.id
    assert action["action"] == "list_issues"

    run_outcome = asyncio.run(
        dispatch(
            "RunAppAction",
            json.dumps(
                {
                    "app": "custom_mcp",
                    "connection": saved.id,
                    "action": "list_issues",
                    "arguments": {"team": "ENG"},
                }
            ),
            context,
            offered=offered,
        )
    )
    assert run_outcome.ok is True
    ran = json.loads(run_outcome.output)
    assert "ENG-42" in json.dumps(ran)
    assert server.calls == [("list_issues", {"team": "ENG"})]


def test_code_session_can_call_ask_user_question(db: sqlite3.Connection, tmp_path: Path) -> None:
    task = _setup_code_task(db, tmp_path, session_id="s-code-ask")
    context = ToolContext(
        session_id=task.session_id,
        memory=MemoryStore(),
        database=db,
        clock=lambda: NOW,
        run_state=RunContext(trigger="chat", tool_call_id="call-ask-1", task=task),
    )
    offered = frozenset(TOOLSETS["code"])

    outcome = asyncio.run(
        dispatch(
            ASK_USER_QUESTION,
            json.dumps(
                {
                    "happened": "Both PostgreSQL and SQLite migrations exist.",
                    "questions": [
                        {
                            "question": "Which database backend should this feature target?",
                            "options": ["PostgreSQL", "SQLite"],
                        }
                    ],
                }
            ),
            context,
            offered=offered,
        )
    )
    assert outcome.ok is True
    assert outcome.ends_run is True
    assert "Asked the user" in json.loads(outcome.output)["message"]


def test_code_prompt_guides_mcp_tools_and_ask_user_question_in_static_prefix() -> None:
    full_prompt = build_code_prompt(
        CodePromptInput(
            started_at=NOW,
            zone=ZoneInfo("UTC"),
            tool_names=TOOLSETS["code"],
        )
    )
    static_prefix, _sep, _rest = full_prompt.partition("<session_context>")
    assert "SearchAppActions" in static_prefix
    assert "RunAppAction" in static_prefix
    assert "custom_mcp" in static_prefix
    assert "AskUserQuestion" in static_prefix

    minimal_prompt = build_code_prompt(
        CodePromptInput(
            started_at=NOW,
            zone=ZoneInfo("UTC"),
            tool_names=("CodeRead", "CodeEdit"),
        )
    )
    minimal_prefix, _, _ = minimal_prompt.partition("<session_context>")
    assert "SearchAppActions" not in minimal_prefix
    assert "AskUserQuestion" not in minimal_prefix
