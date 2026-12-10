"""Find, look up and execute concrete capabilities by namespace through GetDynamicTools and
CallDynamicTool, in the ordinary chat/tool loop."""

import json
from collections.abc import Generator
from contextlib import closing, contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.store.frozen_prompts import freeze_tools
from atlas.tools.registry import definitions
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.tool_runs import browse, in_computer_use
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent, task_note

# A chat's own run streams no steps (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


def test_browser_recovery_tools_are_usable_without_a_discovery_round(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    name_cloud_computer()
    browse(fake_openai, rpc, "Download the open raw README")

    [chat, *_] = [body for body in fake_openai.requests if not in_computer_use(body)]
    [computer_use, *_] = [body for body in fake_openai.requests if in_computer_use(body)]
    tools = {tool["name"]: tool for tool in computer_use["tools"]}
    recovery = ("FindPageElements", "FetchPageFile", "ListDownloads", "WaitForPage")
    for name in recovery:
        assert name in tools
        assert tools[name]["parameters"]["type"] == "object"
    assert not {tool["name"] for tool in chat["tools"]} & set(recovery)
    assert "ReadPageElements" in {tool["name"] for tool in chat["tools"]}


@contextmanager
def _engine(fake_openai: FakeOpenAI, clock: MovableClock) -> Generator[Rpc]:
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket)


def _outputs(fake_openai: FakeOpenAI) -> list[dict[str, Any]]:
    return [
        json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output"
    ]


def test_discovery_finds_looks_up_and_executes_a_deferred_read_with_stable_definitions(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ToolCall("GetDynamicTools", {"pattern": "RolodexHist"}))
    fake_openai.reply(
        ToolCall("GetDynamicTools", {"namespace": "atlas", "toolName": "ListRolodexHistory"})
    )
    fake_openai.reply(
        ToolCall("CallDynamicTool", {"namespace": "atlas", "toolName": "ListRolodexHistory"})
    )
    fake_openai.reply("No deals yet.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Show my deals")
    requests = fake_openai.requests
    names = {tool["name"] for tool in requests[0]["tools"]}
    assert {"GetDynamicTools", "CallDynamicTool", "UpdateMemory"} <= names
    assert not {"tool_search", "tool_describe", "tool_call", "ListRolodexHistory"} & names
    assert all(request["tools"] == requests[0]["tools"] for request in requests)
    found, looked_up, called = _outputs(fake_openai)
    assert {"namespace": "atlas", "name": "ListRolodexHistory"}.items() <= found["tools"][0].items()
    assert looked_up["name"] == "ListRolodexHistory"
    assert looked_up["namespace"] == "atlas"
    assert looked_up["parameters"]["type"] == "object"
    assert "error" not in called
    assert any(
        event["type"] == "tool.start" and event["payload"]["name"] == "ListRolodexHistory"
        for event in events
    )
    history = rpc.call("session.history", {"session_id": session})
    steps = [
        part
        for message in history["messages"]
        for part in message["parts"]
        if part["kind"] == "tool"
    ]
    assert steps[-1]["name"] == "ListRolodexHistory"
    assert steps[-1]["arguments"] == {}


def test_a_namespace_lists_its_tools_whole_and_the_catalog_lists_them_short(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall("GetDynamicTools", {"namespace": "calendar"}),
        ToolCall("GetDynamicTools", {}),
    )
    fake_openai.reply("Here they are.")
    rpc.submit(rpc.call("session.create")["session_id"], "What can you do with my calendar?")
    namespace, catalog = _outputs(fake_openai)

    by_name = {tool["name"]: tool for tool in namespace["tools"]}
    assert set(by_name) == {"ListCalendarEvents", "FindFreeTime", "EditCalendarEvent"}
    full = by_name["EditCalendarEvent"]
    assert len(full["description"]) > 200
    assert full["parameters"]["type"] == "object"
    listed = {group["namespace"]: group["tools"] for group in catalog["namespaces"]}
    assert {"atlas", "calendar", "email", "research"} <= set(listed)
    [short] = [tool for tool in listed["calendar"] if tool["name"] == "EditCalendarEvent"]
    assert short == {
        "name": "EditCalendarEvent",
        "description": full["description"][:200] + "... [truncated]",
    }
    assert "parameters" not in short


def test_a_pattern_searches_tool_and_namespace_names_across_namespaces(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall("GetDynamicTools", {"pattern": "^(ReadLinearIssue|CreateLinearComment)$"}),
        ToolCall("GetDynamicTools", {"pattern": "^calendar$"}),
        ToolCall("GetDynamicTools", {"namespace": "email", "pattern": "calendar"}),
    )
    fake_openai.reply("Found them.")
    rpc.submit(rpc.call("session.create")["session_id"], "Find the Linear tools")
    by_name, by_namespace, scoped = _outputs(fake_openai)

    assert [(t["namespace"], t["name"]) for t in by_name["tools"]] == [
        ("linear", "CreateLinearComment"),
        ("linear", "ReadLinearIssue"),
    ]
    assert {t["name"] for t in by_namespace["tools"]} == {
        "ListCalendarEvents",
        "FindFreeTime",
        "EditCalendarEvent",
    }
    assert scoped["tools"] == []


def test_the_old_discovery_tools_are_names_for_the_new_ones(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall("tool_search", {"query": "rolodex changes history", "limit": 3}),
        ToolCall("tool_describe", {"name": "ListRolodexHistory"}),
        ToolCall("tool_call", {"name": "ListRolodexHistory", "arguments": {}}),
    )
    fake_openai.reply("No deals yet.")
    events = rpc.submit(rpc.call("session.create")["session_id"], "Show my deals")
    found, described, called = _outputs(fake_openai)

    assert "ListRolodexHistory" in {tool["name"] for tool in found["tools"]}
    assert described["name"] == "ListRolodexHistory"
    assert "error" not in called
    started = [event["payload"]["name"] for event in events if event["type"] == "tool.start"]
    assert started == ["GetDynamicTools", "GetDynamicTools", "ListRolodexHistory"]


def test_a_large_result_can_be_written_to_a_file(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {"namespace": "atlas", "toolName": "ListRolodexHistory", "write_to_file": True},
        )
    )
    fake_openai.reply("Saved.")
    rpc.submit(rpc.call("session.create")["session_id"], "Show my deals")
    [written] = _outputs(fake_openai)

    assert written["path"].startswith("saved/")
    assert written["lines"] >= 1
    assert written["size"] > 0


@pytest.mark.parametrize(
    "name,args,category",
    [
        (
            "CallDynamicTool",
            {"namespace": "email", "toolName": "SendEmail", "arguments": {"to": "not an array"}},
            "invalid_arguments",
        ),
        (
            "CallDynamicTool",
            {"namespace": "atlas", "toolName": "CallDynamicTool", "arguments": {}},
            "invalid_arguments",
        ),
        (
            "CallDynamicTool",
            {"namespace": "atlas", "toolName": "missing_tool", "arguments": {}},
            "not_permitted",
        ),
        (
            "CallDynamicTool",
            {"namespace": "atlas", "toolName": "SendEmail", "arguments": {}},
            "invalid_arguments",
        ),
        (
            "CallDynamicTool",
            {"namespace": "no-such-connector", "toolName": "send", "arguments": {}},
            "not_permitted",
        ),
        ("GetDynamicTools", {"pattern": "("}, "invalid_arguments"),
        ("GetDynamicTools", {"namespace": "no-such-namespace"}, "not_permitted"),
        ("tool_search", {"query": "deals", "limit": True}, "invalid_arguments"),
        ("tool_search", {"query": "unicornzqx", "limit": 1}, "unsupported"),
    ],
)
def test_discovery_errors_do_not_send_anything(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    name: str,
    args: dict[str, object],
    category: str,
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    fake_openai.reply(ToolCall(name, args))
    fake_openai.reply("Could not run that.")
    rpc.submit(rpc.call("session.create")["session_id"], "Find information")
    result = json.loads(conversation(fake_openai.requests[-1])[-1]["output"])
    assert result["category"] == category
    assert fake_google.sent("rowan@example.com") == []


def test_discovered_read_reports_revoked_connection_without_a_computer_effect(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    fake_google.revoke_sign_in("rowan@example.com")
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {
                "namespace": "email",
                "toolName": "SearchEmailThreads",
                "arguments": {"words": "renewal"},
            },
        )
    )
    fake_openai.reply("Reconnect your Google account.")
    rpc.submit(rpc.call("session.create")["session_id"], "Find renewal mail")
    result = json.loads(conversation(fake_openai.requests[-1])[-1]["output"])
    assert result["connection_problems"][0]["category"] == "reconnect_required"
    assert "browser" in result["connection_problems"][0]["next_step"]
    assert rpc.call("connection.list")["connections"][0]["state"] == "needs_reconnect"


@pytest.mark.parametrize("legacy", [False, True])
def test_restart_keeps_pinned_definitions_and_refreshes_memory(
    fake_openai: FakeOpenAI, clock: MovableClock, legacy: bool
) -> None:
    fake_openai.reply("Hello.")
    with _engine(fake_openai, clock) as rpc:
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Hello")
        if legacy:
            with closing(connect()) as db:
                freeze_tools(db, session, definitions("chat"))
                db.execute("UPDATE sessions SET tool_catalog_hash=NULL WHERE id=?", (session,))
                db.commit()
            fake_openai.reply("Using direct tools.")
            rpc.submit(session, "Continue")
    previous = fake_openai.requests[-1]
    MemoryStore().add("user", "Rep prefers lowercase replies.")
    fake_openai.reply(
        ToolCall(
            "ListRolodexHistory" if legacy else "CallDynamicTool",
            {} if legacy else {"namespace": "atlas", "toolName": "ListRolodexHistory"},
        )
    )
    fake_openai.reply("No deals.")
    with _engine(fake_openai, clock) as rpc:
        rpc.call("session.resume", {"session_id": session})
        events = rpc.submit(session, "Show my deals")
    after = fake_openai.requests[-1]
    assert after["tools"] == previous["tools"]
    assert (
        prompt_sent(after).split("\n\n[CURRENT TASK]")[0]
        == (prompt_sent(previous).split("\n\n[CURRENT TASK]")[0])
    )
    assert "Rep prefers lowercase replies." in task_note(after)
    assert events[-1]["payload"]["status"] == "complete"


def test_query_search_marks_truncated_tool_descriptions(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(ToolCall("GetDynamicTools", {"query": "coding job repository"}))
    fake_openai.reply("Found it.")

    rpc.submit(rpc.call("session.create")["session_id"], "Find coding tools")

    [found] = _outputs(fake_openai)
    coding = next(tool for tool in found["tools"] if tool["name"] == "CodingAgent")
    assert coding["about"].endswith("... [truncated]")
