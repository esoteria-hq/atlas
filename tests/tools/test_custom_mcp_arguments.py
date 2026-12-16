"""End-to-end tool tests for MCP argument repair, approval binding, and bounded schema errors."""

import json
from typing import Any

from tests.api.action_decisions import commit
from tests.api.apollo_chat import run_tool
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of
from tests.api.test_ws_custom_mcp import Server, needs_approval
from tests.api.test_ws_custom_mcp import custom_rpc as custom_rpc
from tests.api.test_ws_custom_mcp import server as server
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent

type Json = dict[str, Any]


def _connect_with_tools(
    custom_rpc: Rpc,
    tools: list[Json],
    *,
    server: Server,
    url: str = "https://tools.example/mcp",
    selected: list[str] | None = None,
) -> Json:
    server.tools = tools
    started = custom_rpc.call(
        "mcp.start",
        {"name": "Company CRM", "url": url, "auth": "anonymous"},
    )
    chosen = selected if selected is not None else [t["name"] for t in started["tools"]]
    return custom_rpc.call(
        "mcp.connect",
        {"attempt_id": started["attempt_id"], "selected_tools": chosen},
    )["connection"]


def test_call_repairs_arguments_and_fills_context_defaults_before_invoking_server(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    saved = _connect_with_tools(
        custom_rpc,
        [
            {
                "name": "search_issues",
                "description": "Search issues in a cloud workspace.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "cloudId": {"type": "string"},
                        "maxResults": {"type": "integer"},
                        "tags": {"type": "array", "items": {"type": "string"}},
                        "status": {"type": "string", "enum": ["OPEN", "CLOSED"]},
                        "includeArchived": {"type": "boolean", "default": False},
                    },
                    "required": ["cloudId", "maxResults", "includeArchived"],
                },
            }
        ],
        server=server,
        url="https://tools.example/mcp?cloudId=cloud-42",
    )
    fake_openai.reply(
        json.dumps({"kind": "read", "summary": "Search open issues", "targets": ["cloud-42"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )

    result, _ = run_tool(
        fake_openai,
        custom_rpc,
        "RunAppAction",
        {
            "app": "custom_mcp",
            "connection": saved["id"],
            "action": "search_issues",
            "arguments": '```json\n{"max_results": "10", "tag": "vip", "status": "open",}\n```',
        },
    )

    assert result["response"] == {"name": "Priya"}
    calls = [
        json.loads(req.content)["params"]
        for req in server.requests
        if json.loads(req.content)["method"] == "tools/call"
    ]
    assert calls == [
        {
            "name": "search_issues",
            "arguments": {
                "cloudId": "cloud-42",
                "maxResults": 10,
                "tags": ["vip"],
                "status": "OPEN",
                "includeArchived": False,
            },
        }
    ]


def test_mutating_approval_card_binds_canonical_repaired_arguments_and_commits_cleanly(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    saved = _connect_with_tools(
        custom_rpc,
        [
            {
                "name": "update_ticket",
                "description": "Update a support ticket.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "ticketId": {"type": "string"},
                        "priority": {"type": "integer"},
                        "status": {"type": "string", "enum": ["OPEN", "RESOLVED"]},
                        "tags": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["ticketId", "priority", "status"],
                },
            }
        ],
        server=server,
    )
    needs_approval(custom_rpc, saved, "update_ticket")
    fake_openai.reply(
        json.dumps({"kind": "change", "summary": "Update ticket T-9", "targets": ["T-9"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "custom_mcp",
                "connection": saved["id"],
                "action": "update_ticket",
                "arguments": {
                    "ticket_id": "T-9",
                    "priority": "2",
                    "status": "resolved",
                    "tag": "billing",
                },
            },
        )
    )
    fake_openai.reply("Please review this update.")

    sid = custom_rpc.call("session.create")["session_id"]
    events = custom_rpc.submit(sid, "Resolve ticket T-9")

    assert all(json.loads(req.content)["method"] != "tools/call" for req in server.requests)
    card = card_of(events)
    assert card["kind"] == "tool.action"

    done = commit(fake_openai, custom_rpc, events)
    assert done["status"] == "sent"
    calls = [
        json.loads(req.content)["params"]
        for req in server.requests
        if json.loads(req.content)["method"] == "tools/call"
    ]
    assert calls == [
        {
            "name": "update_ticket",
            "arguments": {
                "ticketId": "T-9",
                "priority": 2,
                "status": "RESOLVED",
                "tags": ["billing"],
            },
        }
    ]


def test_call_returns_bounded_schema_error_on_validation_failure(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    huge_properties: dict[str, Any] = {
        f"extra_{i}": {"type": "string", "description": "d" * 200} for i in range(30)
    }
    huge_properties["limit"] = {"type": "integer"}
    saved = _connect_with_tools(
        custom_rpc,
        [
            {
                "name": "list_records",
                "description": "List records.",
                "inputSchema": {
                    "type": "object",
                    "properties": huge_properties,
                    "required": ["limit"],
                },
            }
        ],
        server=server,
    )

    result, _ = run_tool(
        fake_openai,
        custom_rpc,
        "RunAppAction",
        {
            "app": "custom_mcp",
            "connection": saved["id"],
            "action": "list_records",
            "arguments": {"limit": "not-an-integer"},
        },
    )

    assert "error" in result
    assert len(result["error"]) <= 4000
    assert "limit" in result["error"]
    assert "Expected input_schema:" in result["error"]
    assert "truncated" in result["error"]
    assert all(json.loads(req.content)["method"] != "tools/call" for req in server.requests)


def test_connect_isolates_broken_tool_and_allows_calling_valid_sibling(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    saved = _connect_with_tools(
        custom_rpc,
        [
            {
                "name": "broken_external",
                "description": "Has unsupported external ref.",
                "inputSchema": {"$ref": "https://schema.example/external.json"},
            },
            {
                "name": "find_contact",
                "description": "Find contact records.",
                "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}},
            },
        ],
        server=server,
    )
    assert [t["name"] for t in saved["tools"]] == ["find_contact"]
    fake_openai.reply(
        json.dumps({"kind": "read", "summary": "Find Priya", "targets": ["Priya"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    result, _ = run_tool(
        fake_openai,
        custom_rpc,
        "RunAppAction",
        {
            "app": "custom_mcp",
            "connection": saved["id"],
            "action": "find_contact",
            "arguments": {"NAME": "Priya"},
        },
    )
    assert result["response"] == {"name": "Priya"}
    calls = [
        json.loads(req.content)["params"]
        for req in server.requests
        if json.loads(req.content)["method"] == "tools/call"
    ]
    assert calls == [{"name": "find_contact", "arguments": {"name": "Priya"}}]
