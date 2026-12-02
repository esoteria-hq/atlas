"""Canva's terms (Developer Terms §5.1) ask that scheduled or background reads be the rep's choice,
never on by default: beyond work the rep asked for, Atlas reaches Canva only in a routine the rep
saved whose instruction names their Canva, never in one that doesn't or in work Atlas started
itself, and refuses with nothing sent to Canva."""

import json
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.store import routines
from atlas.store.db import connect
from tests.api.app_sign_ins import connect_app
from tests.api.rpc import Rpc
from tests.api.test_automatic_routines import settled
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="1001")
SEARCH = {"app": "canva", "action": "search-designs", "arguments": {"query": "Acme"}}
REFUSED = (
    "Not run: Atlas reaches Canva only when the user asks, or in a routine they set up that"
    " names their Canva. Nothing was sent. Leave it for the user to ask in Atlas's chat."
)


@pytest.fixture
def canva(
    rpc: Rpc, browser: TestClient, fake_vendor_mcp_apps: dict[str, FakeMcpVendor]
) -> FakeMcpVendor:
    """Priya's Canva, connected, answering a search of her designs; its requests start empty."""
    fake = fake_vendor_mcp_apps["canva"]
    fake.add_tool("search-designs", {"items": [{"title": "Acme pitch"}]})
    connect_app(rpc, browser, fake, PRIYA)
    fake.requests.clear()
    return fake


def routine(rpc: Rpc, *, names_canva: bool) -> str:
    """A routine the rep saves that lists their designs every Monday, naming Canva or not."""
    return rpc.call(
        "routine.save",
        {
            "name": "Acme designs",
            "instruction": "Every Monday, list my "
            + ("Canva designs" if names_canva else "designs")
            + " about Acme.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]


def run_searching_canva(rpc: Rpc, fake_openai: FakeOpenAI, routine_id: str) -> dict[str, object]:
    """The routine run once, its model searching Canva: what the search gave back."""
    fake_openai.reply(ToolCall("RunAppAction", SEARCH, call_id="call-1"))
    fake_openai.reply("Done.")
    task = settled(rpc, rpc.call("routine.run", {"routine_id": routine_id})["task_id"])
    assert task["status"] == "completed"
    output = next(
        item
        for request in fake_openai.requests
        for item in conversation(request)
        if item.get("call_id") == "call-1" and item["type"] == "function_call_output"
    )
    return json.loads(output["output"])


def test_a_routine_the_rep_saved_naming_their_canva_searches_it(
    rpc: Rpc, fake_openai: FakeOpenAI, canva: FakeMcpVendor
) -> None:
    result = run_searching_canva(rpc, fake_openai, routine(rpc, names_canva=True))

    assert result["response"] == {"items": [{"title": "Acme pitch"}]}
    assert canva.tool_calls == [("search-designs", {"query": "Acme"})]


def test_a_routine_that_doesnt_name_their_canva_is_refused_with_nothing_sent(
    rpc: Rpc, fake_openai: FakeOpenAI, canva: FakeMcpVendor
) -> None:
    result = run_searching_canva(rpc, fake_openai, routine(rpc, names_canva=False))

    assert result == {"error": REFUSED}
    assert canva.requests == []


def test_atlas_s_own_follow_up_is_refused_though_it_names_their_canva(
    rpc: Rpc, fake_openai: FakeOpenAI, canva: FakeMcpVendor
) -> None:
    routine_id = routine(rpc, names_canva=True)
    with closing(connect()) as database:
        routines.made_by_atlas(database, routine_id, "atlas_initiated", "a-wake-up")
        database.commit()

    result = run_searching_canva(rpc, fake_openai, routine_id)

    assert result == {"error": REFUSED}
    assert canva.requests == []


def test_a_search_in_a_routine_that_doesnt_name_their_canva_offers_none_of_canva(
    rpc: Rpc, fake_openai: FakeOpenAI, canva: FakeMcpVendor
) -> None:
    fake_openai.reply(ToolCall("SearchAppActions", {"query": "designs"}, call_id="call-1"))
    fake_openai.reply(ToolCall("SearchAppActions", {"query": "designs", "app": "canva"}))
    fake_openai.reply("Done.")
    routine_id = routine(rpc, names_canva=False)
    task = settled(rpc, rpc.call("routine.run", {"routine_id": routine_id})["task_id"])

    outputs = [
        json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    ]
    assert task["status"] == "completed"
    assert outputs[0]["actions"] == []
    assert outputs[1] == {"error": REFUSED}
    assert canva.requests == []
