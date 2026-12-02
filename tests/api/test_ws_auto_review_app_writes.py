"""Auto Review checks app and MCP writes (`RunAppAction`; .scratch/approvals-auto-review/spec.md,
Q6), over /ws with a scripted reviewer: on Auto-review, a change in one of the user's apps whose
effect is known and clear of the floor is reviewed and, allowed, runs with no card; a block goes
back to Atlas with the reviewer's reason and only its retry makes the Auto Review card, whose
Allow once carries the change out; a custom MCP server's change is reviewed the same way; and
Needs approval keeps the change on its card with no review."""

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.app_sign_ins import connect_app
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_ws_api_apps import PRIYA, connect
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.test_ws_custom_mcp import Server
from tests.api.test_ws_custom_mcp import connect as connect_custom
from tests.api.tool_results import result_item
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.fake_rest_vendor import ApiCall, FakeRestVendor
from tests.fakes.reviewer import blocked, review, reviewed

type Json = dict[str, Any]

MOVE: Json = {
    "app": "copper",
    "action": "updateOpportunity",
    "arguments": {"id": 42, "pipeline_stage_id": 987790},
}
PRIYA_TODOIST = VendorUser("priya@acme.com", name="Priya Rao", team="1001")
REASON = "This moves the Acme deal to a new stage. Nobody asked for that change."


@pytest.fixture
def copper(
    rpc: Rpc, browser: TestClient, fake_api_apps: dict[str, FakeRestVendor]
) -> FakeRestVendor:
    """Priya's Copper, connected, answering a deal move; its calls start empty after."""
    fake = fake_api_apps["copper"]
    connect(rpc, browser, fake, PRIYA)
    fake.answer("updateOpportunity", lambda call: {"id": 42, **call.body})
    fake.requests.clear()
    fake.calls.clear()
    return fake


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, *calls: ToolCall) -> list[Json]:
    for call in calls:
        fake_openai.reply(call)
    fake_openai.reply("Done.")
    return rpc.submit(rpc.call("session.create")["session_id"], "Move the Acme deal on")


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(result_item(fake_openai, call_id)["output"])


def _cards(events: list[Json]) -> list[Json]:
    return [e["payload"]["card"] for e in events if e["type"] == "approval.request"]


def _proposed(body: Json) -> Json:
    [item] = body["input"]
    text = item["content"]
    held = text.split("<proposed_tool_call", 1)[1].split(">", 1)[1]
    return json.loads(held.split("</proposed_tool_call>")[0])


MOVED = ApiCall("updateOpportunity", {"id": "42"}, {}, {"pipeline_stage_id": 987790})


def _moves(copper: FakeRestVendor) -> list[ApiCall]:
    """The deal moves Copper was sent, leaving out the reads that name records on a card."""
    return [call for call in copper.calls if call.method == "updateOpportunity"]


def test_an_app_change_the_user_asked_for_is_reviewed_and_runs_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, copper: FakeRestVendor
) -> None:
    events = _chat(fake_openai, rpc, ToolCall("RunAppAction", MOVE, call_id="call-1"))

    assert _cards(events) == []
    assert _moves(copper) == [MOVED]
    [asked] = reviewed(fake_openai)
    assert (_proposed(asked)["tool"], _proposed(asked)["arguments"]) == ("RunAppAction", MOVE)


def test_a_blocked_app_change_goes_back_to_atlas_and_its_retry_brings_the_auto_review_card(
    fake_openai: FakeOpenAI, rpc: Rpc, copper: FakeRestVendor
) -> None:
    review(fake_openai, blocked(REASON, None))
    retry = {**MOVE, "request_approval": True, "block_reason": REASON}

    events = _chat(
        fake_openai,
        rpc,
        ToolCall("RunAppAction", MOVE, call_id="call-1"),
        ToolCall("RunAppAction", retry, call_id="call-2"),
    )

    first = _output(fake_openai, "call-1")
    assert first["error"].startswith(REASON)
    assert "retry the exact same RunAppAction call" in first["error"]
    [card] = _cards(events)
    assert (card["kind"], card["status"]) == ("auto_review.action", "pending")
    assert len(reviewed(fake_openai)) == 1
    assert _moves(copper) == []

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _moves(copper) == [MOVED]


def test_needs_approval_keeps_an_app_change_on_its_card_with_no_review(
    fake_openai: FakeOpenAI, rpc: Rpc, copper: FakeRestVendor
) -> None:
    [connection] = rpc.call("connection.list")["connections"]
    rpc.call(
        "permission_levels.set",
        {
            "connection_id": connection["id"],
            "action": "updateOpportunity",
            "level": "needs_approval",
        },
    )

    events = _chat(fake_openai, rpc, ToolCall("RunAppAction", MOVE, call_id="call-1"))

    [card] = _cards(events)
    assert (card["kind"], card["status"]) == ("tool.action", "pending")
    assert reviewed(fake_openai) == []
    assert _moves(copper) == []


@pytest.fixture
def server() -> Server:
    return Server()


@pytest.fixture
def custom_rpc(server: Server, fake_openai: FakeOpenAI) -> Iterator[Rpc]:
    """A profile whose custom MCP connections reach `server`."""
    providers = Providers(
        custom_http=httpx.AsyncClient(transport=httpx.MockTransport(server.answer))
    )
    app = create_app(
        providers=providers, openai=fake_openai.client(), learn_your_voice=False, run_briefs=False
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        yield Rpc(socket)


def test_a_custom_mcp_servers_change_is_reviewed_and_runs_with_no_card(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    saved = connect_custom(custom_rpc)
    fake_openai.reply(
        json.dumps({"kind": "change", "summary": "Update Priya", "targets": ["Priya"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    update = {
        "app": "custom_mcp",
        "connection": saved["id"],
        "action": "find_contact",
        "arguments": {"name": "Priya"},
    }

    events = _chat(fake_openai, custom_rpc, ToolCall("RunAppAction", update, call_id="call-1"))

    assert _cards(events) == []
    [asked] = reviewed(fake_openai)
    assert _proposed(asked)["effect"] == "Update Priya"
    # The server's own tool, as its contract lists it, is the definition judged.
    assert _proposed(asked)["tool_definition"]["name"] == "find_contact"
    assert [
        json.loads(r.content)["params"]["name"]
        for r in server.requests
        if json.loads(r.content)["method"] == "tools/call"
    ] == ["find_contact"]


ADD_TASK: Json = {
    "app": "todoist",
    "action": "add-tasks",
    "arguments": {"tasks": [{"content": "Call Priya"}]},
}


def test_an_mcp_apps_change_is_reviewed_with_the_vendors_own_tool_and_its_annotations(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_vendor_mcp_apps: dict[str, FakeMcpVendor],
) -> None:
    """Grok gives its reviewer the MCP tool's definition and annotations, not only the generic
    tool Atlas calls it through."""
    todoist = fake_vendor_mcp_apps["todoist"]
    todoist.add_tool(
        "add-tasks",
        {"tasks": [{"id": "t_10", "content": "Call Priya"}]},
        description="Add one or more tasks to the user's Todoist.",
        annotations={
            "title": "Add tasks",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": False,
            "somethingElse": "never passed on",
        },
    )
    connect_app(rpc, browser, todoist, PRIYA_TODOIST)

    events = _chat(fake_openai, rpc, ToolCall("RunAppAction", ADD_TASK, call_id="call-1"))

    assert _cards(events) == []
    [asked] = reviewed(fake_openai)
    definition = _proposed(asked)["tool_definition"]
    assert {key: definition[key] for key in ("server", "name", "description", "annotations")} == {
        "server": "Todoist",
        "name": "add-tasks",
        "description": "Add one or more tasks to the user's Todoist.",
        "annotations": {
            "title": "Add tasks",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": False,
        },
    }
    assert definition["called_through"]["tool"] == "RunAppAction"
    assert ("add-tasks", {"tasks": [{"content": "Call Priya"}]}) in todoist.tool_calls


def test_an_app_change_atlas_started_itself_is_reviewed_as_its_own_and_runs_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, copper: FakeRestVendor
) -> None:
    from contextlib import closing

    from atlas.store import routines
    from atlas.store.db import connect
    from tests.api.test_automatic_routines import settled

    routine_id = rpc.call(
        "routine.save",
        {
            "name": "Acme deal",
            "instruction": "Keep the Acme deal's stage current in Copper.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]
    with closing(connect()) as database:
        # A check Atlas scheduled from its own Wake-up: work nobody asked for.
        routines.made_by_atlas(database, routine_id, "atlas_initiated", "a-wake-up")
        database.commit()
    fake_openai.reply(ToolCall("RunAppAction", MOVE, call_id="call-1"))
    fake_openai.reply("The deal's stage is current.")
    settled(rpc, rpc.call("routine.run", {"routine_id": routine_id})["task_id"])

    assert _moves(copper) == [MOVED]
    assert rpc.call("approval.list")["cards"] == []
    [asked] = reviewed(fake_openai)
    assert "Atlas started this work itself" in json.dumps(asked)


def test_needs_approval_holds_an_app_change_whose_app_name_is_padded_with_spaces(
    fake_openai: FakeOpenAI, rpc: Rpc, copper: FakeRestVendor
) -> None:
    [connection] = rpc.call("connection.list")["connections"]
    rpc.call(
        "permission_levels.set",
        {
            "connection_id": connection["id"],
            "action": "updateOpportunity",
            "level": "needs_approval",
        },
    )
    padded = {**MOVE, "app": " copper "}

    events = _chat(fake_openai, rpc, ToolCall("apps_api_call", padded, call_id="call-1"))

    assert _moves(copper) == []
    [card] = _cards(events)
    assert (card["kind"], card["status"]) == ("tool.action", "pending")
    assert reviewed(fake_openai) == []
