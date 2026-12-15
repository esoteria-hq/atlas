"""A held action through a custom connection the user named ("Company CRM") is held by that
connection."""

import json
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import httpx
import pytest

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store import approvals, connections, db
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_approvals import card_of, decide
from tests.api.test_ws_custom_mcp import Server, connect, prepare_change
from tests.api.test_ws_custom_mcp_review import reconnect
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import quiet_for, until

type Json = dict[str, Any]


@pytest.fixture
def server() -> Server:
    return Server()


@pytest.fixture
def rpc(server: Server, fake_openai: FakeOpenAI) -> Iterator[Rpc]:
    app = create_app(
        providers=Providers(
            custom_http=httpx.AsyncClient(transport=httpx.MockTransport(server.answer))
        ),
        openai=fake_openai.client(),
        learn_your_voice=False,
        run_briefs=False,
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        yield Rpc(socket)


def calls(server: Server) -> int:
    return len([r for r in server.requests if json.loads(r.content)["method"] == "tools/call"])


def listed(rpc: Rpc, card_id: str) -> Json:
    cards = rpc.call("approval.list", {"include_recent": True})["cards"]
    return next(card for card in cards if card["id"] == card_id)


def ended(rpc: Rpc, card: Json) -> Json:
    return until(lambda: (now := listed(rpc, card["id"]))["status"] != "sending" and now)


def test_a_held_change_keeps_the_custom_connection_it_goes_through(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    saved = connect(rpc)

    card = card_of(prepare_change(rpc, fake_openai, saved))

    with closing(db.connect()) as database:
        kept = approvals.find_card(database, card["id"])
    assert kept is not None
    assert kept.connection_id == saved["id"]


def test_a_yes_while_its_custom_connection_is_lost_is_refused_by_its_name(
    rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    saved = connect(rpc)
    card = card_of(prepare_change(rpc, fake_openai, saved))
    with closing(db.connect()) as database:
        lost = connections.find_connection(database, saved["id"])
        assert lost is not None
        connections.mark_needs_reconnect(database, lost, "The server refused this credential.")

    with pytest.raises(RpcError) as refused:
        decide(rpc, card, "approve")

    assert refused.value.message == "Reconnect Company CRM first."
    assert listed(rpc, card["id"])["status"] == "pending"
    assert calls(server) == 0


def test_a_yes_on_an_action_switched_off_on_its_custom_connection_is_refused(
    rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    saved = connect(rpc)
    card = card_of(prepare_change(rpc, fake_openai, saved))
    rpc.call(
        "mcp.update",
        {
            "connection_id": saved["id"],
            "selected_tools": [],
            "expected_revision": saved["revision"],
        },
    )

    with pytest.raises(RpcError, match="switched this action off for Company CRM"):
        decide(rpc, card, "approve")

    assert calls(server) == 0


def test_always_allow_on_a_held_change_sets_its_custom_connection_s_action_to_always_allow(
    rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    saved = connect(rpc)
    card = card_of(prepare_change(rpc, fake_openai, saved))

    decide(rpc, card, "always_allow")

    assert ended(rpc, card)["status"] == "sent"
    assert calls(server) == 1
    [action] = rpc.call("permission_levels.read", {"connection_id": saved["id"]})["actions"]
    assert action["level"] == "always_allow"


def test_a_change_its_server_signs_atlas_out_of_asks_to_reconnect_it_and_settles_on_its_own(
    rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    saved = connect(rpc)
    events = prepare_change(rpc, fake_openai, saved)
    card = card_of(events)
    server.business_status = 401

    decide(rpc, card, "approve")
    back = ended(rpc, card)

    assert back["status"] == "pending"
    assert back["lifecycle"]["failed_before"]["connection_id"] == saved["id"]
    assert calls(server) == 1
    [asked] = rpc.call("connect_card.list", {"session_id": card["session_id"]})["cards"]
    assert (asked["connector"], asked["name"], asked["state"]) == (
        "custom_mcp",
        "Company CRM",
        "waiting",
    )
    assert asked["connection_id"] == saved["id"]

    server.business_status = 200

    def settled() -> bool:
        [now] = rpc.call("connect_card.list", {"session_id": card["session_id"]})["cards"]
        return now["state"] == "connected"

    started = rpc.call("mcp.start", {"name": "Sales CRM", "url": saved["url"], "auth": "anonymous"})
    sales = rpc.call(
        "mcp.connect", {"attempt_id": started["attempt_id"], "selected_tools": ["find_contact"]}
    )["connection"]
    reconnect(rpc, sales)
    assert quiet_for(2, settled)

    reconnect(rpc, saved)
    until(settled)


def signed_out_and_back(rpc: Rpc, server: Server, fake_openai: FakeOpenAI) -> Json:
    saved = connect(rpc)
    card = card_of(prepare_change(rpc, fake_openai, saved))
    server.business_status = 401
    decide(rpc, card, "approve")
    assert ended(rpc, card)["status"] == "pending"
    server.business_status = 200
    return card


def test_allow_once_after_its_own_reconnect_carries_on_with_the_held_change(
    rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    card = signed_out_and_back(rpc, server, fake_openai)
    reconnect(rpc, rpc.call("mcp.list")["connections"][0])

    decide(rpc, card, "approve")

    assert ended(rpc, card)["status"] == "sent"
    assert calls(server) == 2


def test_allow_once_after_a_reconnect_that_changed_the_tool_is_refused_in_words(
    rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    card = signed_out_and_back(rpc, server, fake_openai)
    server.tools[0]["inputSchema"] = {
        "type": "object",
        "properties": {"name": {"type": "string"}, "delete": {"type": "boolean"}},
    }
    reconnect(rpc, rpc.call("mcp.list")["connections"][0])

    decide(rpc, card, "approve")

    done = ended(rpc, card)
    assert (done["status"], done["lifecycle"]["problem"]) == (
        "failed",
        "This action changed in Company CRM after its card was made, so it didn't run. "
        "Ask Atlas for it again to see a new card.",
    )
    assert calls(server) == 1


def test_chat_run_app_action_401_raises_reconnect_card_and_mcp_connect_resumes(
    monkeypatch: pytest.MonkeyPatch,
    rpc: Rpc,
    server: Server,
    fake_openai: FakeOpenAI,
) -> None:
    from atlas.api import engine_work
    from tests.fakes.fake_openai import ToolCall, prompt_sent

    saved = connect(rpc, auth="bearer", token="secret-1")
    fake_openai.reply(
        json.dumps({"kind": "read", "summary": "Find Priya", "targets": ["Priya"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "custom_mcp",
                "connection": saved["id"],
                "action": "find_contact",
                "arguments": {},
            },
            call_id="mcp-call-1",
        )
    )
    fake_openai.reply("Please sign in again to Company CRM.")
    server.business_status = 401

    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Look up Priya in Company CRM")

    [card] = [e["payload"]["card"] for e in events if e["type"] == "connect.card"]
    assert (
        card["connector"],
        card["name"],
        card["server_url"],
        card["connection_id"],
        card["reconnect"],
        card["state"],
    ) == ("custom_mcp", "Company CRM", saved["url"], saved["id"], True, "waiting")
    [waiting] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "answer")

    server.business_status = 200
    fake_openai.reply("Found Priya in Company CRM.")
    monkeypatch.setattr(engine_work, "PASS_EVERY", 60.0)
    started = rpc.call(
        "mcp.start",
        {
            "name": saved["name"],
            "url": saved["url"],
            "auth": "bearer",
            "token": "secret-2",
            "connection_id": saved["id"],
        },
    )
    rpc.call(
        "mcp.connect",
        {"attempt_id": started["attempt_id"], "selected_tools": ["find_contact"]},
    )

    [settled] = rpc.call("connect_card.list", {"session_id": session})["cards"]
    assert settled["state"] == "connected"
    rpc.events_until_complete(session_id=session)
    [resumed] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (resumed["id"], resumed["status"]) == (waiting["id"], "completed")
