"""Any Microsoft product: SearchMicrosoftMethods finds the operation in the shipped Graph catalogue,
RunMicrosoftMethod reads at once and proposes any change as a card; some things Atlas never does."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_microsoft
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]

OUTLOOK = "rowan@contoso.com"


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft) -> str:
    return connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)


def run_tool(
    fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: Json
) -> tuple[Json, list[Json]]:
    fake_openai.reply(ToolCall(name, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Do it in Microsoft 365")
    item = result_item(fake_openai, "call-1")
    result = json.loads(item["output"])
    if "approval_id" in result:
        from tests.api.action_decisions import commit
        from tests.api.action_decisions import result as reviewed_result

        result = reviewed_result(commit(fake_openai, rpc, events))
    return result, events


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Teams chat messages", "chats.ListMessages"),
        ("meeting transcripts", "me.onlineMeetings.ListTranscripts"),
        ("To Do tasks", "me.todo.lists.ListTasks"),
        ("add a task", "me.todo.lists.CreateTasks"),
        ("SharePoint sites", "sites.site.ListSite"),
        ("items in a SharePoint list", "sites.lists.ListItems"),
    ],
)
def test_search_finds_the_operation_for_what_the_rep_wants(
    fake_openai: FakeOpenAI, rpc: Rpc, query: str, expected: str
) -> None:
    result, _ = run_tool(fake_openai, rpc, "SearchMicrosoftMethods", {"query": query})

    assert expected in [method["id"] for method in result["methods"]][:3]


def test_deleting_and_mailbox_rules_are_never_offered(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "SearchMicrosoftMethods",
        {"query": "delete message inbox rules mailbox settings calendar permissions"},
    )

    found = [method["id"] for method in result["methods"]]
    assert found
    assert not [m for m in found if "delete" in m.lower() or "messageRules" in m]


def test_sharepoint_is_only_ever_read(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "SearchMicrosoftMethods",
        {"query": "SharePoint site list items pages create update", "limit": 20},
    )

    sites = [method for method in result["methods"] if method["id"].startswith("sites.")]
    assert sites
    assert {method["http_method"] for method in sites} == {"GET"}


def test_a_read_runs_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    lists = {"value": [{"id": "list-1", "displayName": "Tasks"}]}
    fake_microsoft.answer("GET", "/me/todo/lists", lists)

    result, events = run_tool(
        fake_openai,
        rpc,
        "RunMicrosoftMethod",
        {"method": "me.todo.ListLists", "parameters": {"$top": 5}},
    )

    assert result["response"] == lists
    [call] = fake_microsoft.calls("/me/todo/lists")
    assert call.url.params["$top"] == "5"
    assert "approval.request" not in [e["type"] for e in events]


def test_requested_microsoft_change_executes_the_exact_request(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.answer("POST", "/me/todo/lists/list-1/tasks", {"id": "task-1"})
    result, events = run_tool(
        fake_openai,
        rpc,
        "RunMicrosoftMethod",
        {
            "method": "me.todo.lists.CreateTasks",
            "parameters": {"todoTaskList-id": "list-1"},
            "body": {"title": "Call Raj"},
            "summary": "Add a task: Call Raj",
        },
    )
    assert result["message"].startswith("Done:")
    assert any(e["type"] == "approval.request" for e in events)
    [call] = fake_microsoft.calls("/me/todo/lists/list-1/tasks")
    assert (call.method, call.body) == ("POST", {"title": "Call Raj"})


@pytest.mark.parametrize(
    ("method", "said"),
    [
        ("me.DeleteMessages", "Atlas never deletes"),
        ("me.mailFolders.CreateMessageRules", "Atlas never changes"),
    ],
)
def test_what_atlas_never_does_is_refused_by_name(
    fake_openai: FakeOpenAI, rpc: Rpc, method: str, said: str
) -> None:
    result, events = run_tool(
        fake_openai, rpc, "RunMicrosoftMethod", {"method": method, "summary": "Do it"}
    )

    assert result["error"].startswith(said)
    assert "approval.request" not in [e["type"] for e in events]


def test_a_google_account_cant_be_used_for_a_microsoft_call(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunMicrosoftMethod",
        {"method": "me.todo.ListLists", "account": "someone.example@gmail.com"},
    )

    assert "isn't connected" in result["error"]


def test_microsoft_refusing_a_permission_is_named_as_one(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    denied = {"error": {"code": "ErrorAccessDenied", "message": "Access is denied."}}
    fake_microsoft.answer("GET", "/me/todo/lists", denied, status=403)

    result, _ = run_tool(fake_openai, rpc, "RunMicrosoftMethod", {"method": "me.todo.ListLists"})

    assert result == {"error": "The user didn't allow Atlas this in Microsoft."}


def test_marking_mail_read_and_filing_it_runs_at_once_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.answer("PATCH", "/me/messages/m1", {"id": "m1", "isRead": True})

    result, events = run_tool(
        fake_openai,
        rpc,
        "RunMicrosoftMethod",
        {
            "method": "me.UpdateMessages",
            "parameters": {"message-id": "m1"},
            "body": {"isRead": True},
        },
    )

    assert result["response"] == {"id": "m1", "isRead": True}
    assert "approval.request" not in [e["type"] for e in events]
    [call] = fake_microsoft.calls("/me/messages/m1")
    assert (call.method, call.body) == ("PATCH", {"isRead": True})


@pytest.mark.parametrize("destination", ["deleteditems", "AAMk-deleted-items"])
def test_moving_mail_to_deleted_items_is_refused_like_deleting(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft, destination: str
) -> None:
    fake_microsoft.answer("GET", "/me/mailFolders/deleteditems", {"id": "AAMk-deleted-items"})

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunMicrosoftMethod",
        {
            "method": "me.messages.message.move",
            "parameters": {"message-id": "m1"},
            "body": {"destinationId": destination},
        },
    )

    assert result["error"].startswith("Atlas never deletes")
    assert fake_microsoft.calls("/me/messages/m1/move") == []


def test_moving_mail_to_another_folder_runs_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_microsoft: FakeMicrosoft
) -> None:
    fake_microsoft.answer("GET", "/me/mailFolders/deleteditems", {"id": "AAMk-deleted-items"})
    fake_microsoft.answer("POST", "/me/messages/m1/move", {"id": "m1-moved"})

    result, events = run_tool(
        fake_openai,
        rpc,
        "RunMicrosoftMethod",
        {
            "method": "me.messages.message.move",
            "parameters": {"message-id": "m1"},
            "body": {"destinationId": "AAMk-clients"},
        },
    )

    assert result["response"] == {"id": "m1-moved"}
    assert "approval.request" not in [e["type"] for e in events]
