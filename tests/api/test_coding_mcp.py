"""Atlas Context MCP bridge (`POST /coding-mcp/<profile>/mcp`): per-job bearer token auth and
read-only JSON-RPC 2.0 tools over memory, Rolodex, documents, skills, and launching chat context."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import coding_mcp_route, config, paths
from atlas.memory.store import MemoryStore
from atlas.store import coding_job_tokens, rolodex_pages, tasks
from atlas.store.db import connect
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.rolodex_pages import Change
from atlas.store.sessions import Message, add_message, create_session
from tests.fakes.clock import MovableClock

NOW = 1_794_000_000.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


@pytest.fixture
def job_task(database: sqlite3.Connection) -> tasks.Task:
    create_session(database, "chat-mcp-1", source="chat", model="gpt-6-luna", now=NOW)
    msg_id = add_message(
        database,
        "chat-mcp-1",
        Message("user", "Help me refactor the billing webhook handler."),
        now=NOW,
    )
    add_message(
        database,
        "chat-mcp-1",
        Message("assistant", "Sure, let's keep Stripe signatures verified."),
        now=NOW + 1,
    )
    add_message(
        database,
        "chat-mcp-1",
        Message(
            "user",
            "Internal wake note.",
            display_metadata=DisplayMetadata(hidden=True),
        ),
        now=NOW + 2,
    )
    add_message(
        database,
        "chat-mcp-1",
        Message(
            "user",
            "Never expose sk-proj-SuperSecretKey1234567890AbCdEf"
            " or Authorization: Bearer tok_9876543210.",
        ),
        now=NOW + 3,
    )
    return tasks.begin(
        database,
        session_id="chat-mcp-1",
        message_id=msg_id,
        instruction="Refactor billing webhook",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=NOW,
    )


def _mcp_post(browser: TestClient, token: str | None, body: Any) -> Any:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return browser.post(
        coding_mcp_route.path(config.profile_name()),
        json=body,
        headers=headers,
    )


def _tool_call(
    browser: TestClient, token: str, name: str, arguments: dict[str, Any] | None = None
) -> dict[str, Any]:
    response = _mcp_post(
        browser,
        token,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_coding_mcp_route_helpers() -> None:
    scope_ok = {"type": "http", "method": "POST", "path": "/coding-mcp/dana/mcp"}
    scope_get = {"type": "http", "method": "GET", "path": "/coding-mcp/dana/mcp"}
    scope_other = {"type": "http", "method": "POST", "path": "/coding-mcp/dana/other"}
    assert coding_mcp_route.profile_of(scope_ok) == "dana"
    assert coding_mcp_route.profile_of(scope_get) is None
    assert coding_mcp_route.profile_of(scope_other) is None
    assert coding_mcp_route.path("dana") == "/coding-mcp/dana/mcp"
    assert (
        coding_mcp_route.address("https://atlas.example.com/", "dana")
        == "https://atlas.example.com/coding-mcp/dana/mcp"
    )


def test_coding_mcp_requires_live_job_token_and_rejects_bad_requests(
    browser: TestClient,
    database: sqlite3.Connection,
    job_task: tasks.Task,
    clock: MovableClock,
) -> None:
    minted = clock.now
    token = coding_job_tokens.mint(
        database, job_id="job-mcp-auth", task_id=job_task.id, now=minted.timestamp()
    )
    init_req: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}

    assert _mcp_post(browser, None, init_req).status_code == 401
    assert _mcp_post(browser, "wrong-token", init_req).status_code == 401
    wrong_profile = browser.post(
        "/coding-mcp/other-profile/mcp",
        json=init_req,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert wrong_profile.status_code == 404

    ok = _mcp_post(browser, token, init_req)
    assert ok.status_code == 200
    assert ok.json()["result"]["serverInfo"]["name"] == "atlas-context"

    notified = _mcp_post(browser, token, {"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert notified.status_code == 202

    bad_json = browser.post(
        coding_mcp_route.path(config.profile_name()),
        content=b"{not-json",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    assert bad_json.status_code == 400
    assert bad_json.json()["error"]["code"] == -32700

    unknown_method = _mcp_post(browser, token, {"jsonrpc": "2.0", "id": 2, "method": "foo/bar"})
    assert unknown_method.status_code == 200
    assert unknown_method.json()["error"]["code"] == -32601

    unknown_tool = _tool_call(browser, token, "atlas_delete_everything")
    assert unknown_tool["error"]["code"] == -32602

    clock.now = minted + timedelta(minutes=16)
    assert _mcp_post(browser, token, init_req).status_code == 401

    coding_job_tokens.renew(database, job_ids=["job-mcp-auth"], now=clock.now.timestamp())
    assert _mcp_post(browser, token, init_req).status_code == 200

    coding_job_tokens.revoke(database, job_id="job-mcp-auth", now=clock.now.timestamp())
    assert _mcp_post(browser, token, init_req).status_code == 401


def test_coding_mcp_tools_list_and_all_five_read_only_tools(
    browser: TestClient,
    database: sqlite3.Connection,
    job_task: tasks.Task,
    clock: MovableClock,
) -> None:
    now = clock.now.timestamp()
    token = coding_job_tokens.mint(database, job_id="job-mcp-tools", task_id=job_task.id, now=now)

    listed = _mcp_post(browser, token, {"jsonrpc": "2.0", "id": 10, "method": "tools/list"})
    assert listed.status_code == 200
    tools = listed.json()["result"]["tools"]
    assert [t["name"] for t in tools] == [
        "atlas_memory_search",
        "atlas_rolodex_find",
        "atlas_documents_list",
        "atlas_skills_read",
        "atlas_chat_context",
    ]
    assert all(t["annotations"]["readOnlyHint"] is True for t in tools)
    assert all(t["annotations"]["destructiveHint"] is False for t in tools)

    memory = MemoryStore()
    assert memory.add("memory", "Always run pytest before pushing billing changes.")["success"]
    assert memory.add("user", "Name: Dana Rivera")["success"]

    mem_res = _tool_call(browser, token, "atlas_memory_search", {"query": "billing pytest"})
    mem_text = mem_res["result"]["content"][0]["text"]
    assert mem_res["result"]["isError"] is False
    assert "pytest" in mem_text and "billing" in mem_text

    rolodex_pages.write(
        [
            Change(
                "companies/acme-corp.md",
                "---\n"
                "kind: company\n"
                "name: Acme Corp\n"
                "domains:\n"
                "  - acme.example\n"
                "updated: 2026-12-01\n"
                "---\n\n"
                "## Facts\n\n"
                "- Primary enterprise billing customer.\n",
            )
        ],
        by="atlas",
        why="Seed company page for MCP search test",
        from_code=True,
    )
    rolodex_res = _tool_call(browser, token, "atlas_rolodex_find", {"query": "Acme"})
    rolodex_data = json.loads(rolodex_res["result"]["content"][0]["text"])
    assert any(hit["name"] == "Acme Corp" for hit in rolodex_data["results"])

    with database:
        database.execute(
            "INSERT INTO briefs(id, kind, occurrence, title, for_date, created_at, task_id,"
            " skill_id, skill_version, body)"
            " VALUES (?, 'morning', 'occ-1', ?, '2026-12-17', ?, ?, 'bundled:morning-brief',"
            " 'v1', ?)",
            (
                "brief-billing-1",
                "Billing Architecture Brief",
                now,
                job_task.id,
                "# Billing Architecture\n\nWebhook retries use exponential backoff.",
            ),
        )
    docs_res = _tool_call(browser, token, "atlas_documents_list", {"query": "billing"})
    docs_data = json.loads(docs_res["result"]["content"][0]["text"])
    assert any(doc["title"] == "Billing Architecture Brief" for doc in docs_data["documents"])

    skill_dir = paths.skills_dir() / "billing-guide"
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: billing-guide\ndescription: Billing conventions and tests.\n---\n\n"
        "# Billing Guide\n\nAlways verify webhook signatures.\n",
        encoding="utf-8",
    )
    skills_list_res = _tool_call(browser, token, "atlas_skills_read", {})
    skills_data = json.loads(skills_list_res["result"]["content"][0]["text"])
    assert any(each["name"] == "billing-guide" for each in skills_data["skills"])

    skill_read_res = _tool_call(browser, token, "atlas_skills_read", {"name": "billing-guide"})
    assert skill_read_res["result"]["isError"] is False
    assert "Always verify webhook signatures." in skill_read_res["result"]["content"][0]["text"]

    missing_skill = _tool_call(browser, token, "atlas_skills_read", {"name": "no-such-skill"})
    assert missing_skill["result"]["isError"] is True

    chat_res = _tool_call(browser, token, "atlas_chat_context", {"limit": 10})
    chat_data = json.loads(chat_res["result"]["content"][0]["text"])
    assert chat_data["session_id"] == "chat-mcp-1"
    texts = [msg["text"] for msg in chat_data["messages"]]
    assert any("refactor the billing webhook" in t for t in texts)
    assert any("Stripe signatures" in t for t in texts)
    assert all("Internal wake note" not in t for t in texts)
    assert all("sk-proj-SuperSecretKey1234567890AbCdEf" not in t for t in texts)
    assert all("tok_9876543210" not in t for t in texts)
