"""Durable messaging evidence is read through selected-account public tools only."""

import asyncio
import json
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from typing import Any
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from atlas import apps, paths
from atlas.api.app import create_app
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, assemble_tools, capability_names, dispatch
from atlas.tools.tool_context import ActionContext, CatalogContext, RunContext, ServiceContext
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_twilio_callbacks import inbound, setup, signed
from tests.api.test_ws_twilio_messaging import (
    ACCOUNT,
    MESSAGE,
    NUMBER,
    TwilioApi,
    connect_twilio,
    twilio_providers,
)
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]


@pytest.fixture
def messaging_engine(fake_openai: FakeOpenAI) -> Iterator[tuple[Rpc, TestClient, TwilioApi]]:
    paths.config_file().write_text("messaging:\n  public_url: https://atlas.acme.test\n")
    vendor = TwilioApi()
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(), providers=twilio_providers(vendor), run_briefs=False
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket), browser, vendor


def test_messaging_history_discovery_requires_a_connected_messaging_account(
    messaging_engine: tuple[Rpc, TestClient, TwilioApi],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, _, vendor = messaging_engine
    missing, _ = run_tool(
        fake_openai,
        rpc,
        "GetDynamicTools",
        {"namespace": "apps", "toolName": "ListMessagingEvents"},
    )
    assert missing["availability"]["category"] == "not_connected"
    connect_twilio(rpc)
    before = len(vendor.requests)
    available, _ = run_tool(
        fake_openai,
        rpc,
        "GetDynamicTools",
        {"namespace": "apps", "toolName": "ListMessagingEvents"},
    )
    assert len(available["availability"]["connections"]) == 1
    assert available["availability"]["connections"][0]["state"] == "connected"
    assert len(vendor.requests) == before


def test_messaging_events_reads_only_the_selected_connected_account_without_vendor_calls(
    messaging_engine: tuple[Rpc, TestClient, TwilioApi],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, _, vendor = messaging_engine
    connection = connect_twilio(rpc)
    before = len(vendor.requests)
    result, _ = run_tool(
        fake_openai,
        rpc,
        "ListMessagingEvents",
        {"provider": "twilio", "connection": connection["id"]},
    )
    assert result["events"] == []
    assert result["connection"] == connection["id"]
    assert len(vendor.requests) == before


def test_verified_history_filters_messages_directions_reception_time_and_page_size(
    messaging_engine: tuple[Rpc, TestClient, TwilioApi], fake_openai: FakeOpenAI
) -> None:
    rpc, browser, _ = messaging_engine
    connection, callback = setup(rpc)
    other = "SM44444444444444444444444444444444"
    status = urlencode(
        {
            "AccountSid": ACCOUNT,
            "MessageSid": MESSAGE,
            "MessageStatus": "delivered",
            "From": NUMBER,
            "To": "+14155550123",
        }
    ).encode()
    for raw in (inbound(), inbound(MessageSid=other, Body="Second message"), status):
        assert browser.post(callback, content=raw, headers=signed(callback, raw)).status_code == 200
    base = {"provider": "twilio", "connection": connection}

    def history(**filters: object) -> Json:
        result, _ = run_tool(fake_openai, rpc, "ListMessagingEvents", {**base, **filters})
        return result

    matching = history(message_id=MESSAGE)
    assert {event["direction"] for event in matching["events"]} == {"inbound", "status"}
    assert matching["delivery_status"] == "delivered"
    incoming = history(direction="inbound")
    assert {event["message_id"] for event in incoming["events"]} == {MESSAGE, other}
    assert all(event["direction"] == "inbound" for event in incoming["events"])
    recent = history(limit=1)
    assert len(recent["events"]) == 1 and recent["events"][0]["direction"] == "status"
    assert len(history(limit=1.0)["events"]) == 1
    assert history(since=recent["events"][0]["received_at"] + 1)["events"] == []


@pytest.mark.parametrize("toolset", ["chat", "child", "compose", "routine"])
def test_messaging_history_obeys_selected_accounts_across_general_surfaces(
    messaging_engine: tuple[Rpc, TestClient, TwilioApi], toolset: str
) -> None:
    rpc, _, vendor = messaging_engine
    connection = connect_twilio(rpc)
    tools, catalogue = assemble_tools(toolset)
    offered = capability_names(tools, catalogue)
    with closing(connect()) as database:
        for selected in (frozenset({str(connection["id"])}), frozenset[str]()):
            context = ToolContext(
                "messaging-surfaces",
                MemoryStore(),
                database,
                services=ServiceContext(providers=twilio_providers(vendor)),
                run_state=RunContext(trigger="compose" if toolset == "compose" else "chat"),
                catalog=CatalogContext(offered=offered, tool_catalog=catalogue),
                action=ActionContext(provider_connection_ids=selected),
            )
            before = len(vendor.requests)
            result = asyncio.run(
                dispatch(
                    "ListMessagingEvents",
                    json.dumps({"provider": "twilio", "connection": connection["id"]}),
                    context,
                    offered=offered,
                )
            )
            assert result.ok == bool(selected)
            if selected:
                assert json.loads(result.output)["connection"] == connection["id"]
            else:
                assert "No Twilio connection" in result.output
            assert len(vendor.requests) == before


def test_loading_the_twilio_guide_cannot_enable_disabled_messaging_history(
    messaging_engine: tuple[Rpc, TestClient, TwilioApi],
) -> None:
    rpc, _, vendor = messaging_engine
    connection = connect_twilio(rpc)
    tools, catalogue = assemble_tools("child", {"Skill"})
    offered = capability_names(tools, catalogue)
    with closing(connect()) as database:
        context = ToolContext(
            "disabled-messaging",
            MemoryStore(),
            database,
            catalog=CatalogContext(offered=offered, tool_catalog=catalogue),
        )
        guide = asyncio.run(dispatch("Skill", '{"name":"using-twilio"}', context, offered=offered))
        assert guide.ok
        before = len(vendor.requests)
        result = asyncio.run(
            dispatch(
                "ListMessagingEvents",
                json.dumps({"provider": "twilio", "connection": connection["id"]}),
                context,
                offered=offered,
            )
        )
        assert not result.ok
        assert len(vendor.requests) == before


def test_disabling_the_provider_blocks_history_of_an_existing_connection(
    messaging_engine: tuple[Rpc, TestClient, TwilioApi],
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rpc, _, vendor = messaging_engine
    connection = connect_twilio(rpc)
    monkeypatch.setattr(
        apps,
        "APPS",
        tuple(
            replace(app, switched_off="Deployment disabled") if app.id == "twilio" else app
            for app in apps.APPS
        ),
    )
    before = len(vendor.requests)
    result, _ = run_tool(
        fake_openai,
        rpc,
        "ListMessagingEvents",
        {"provider": "twilio", "connection": connection["id"]},
    )
    assert "No Twilio connection" in result["error"]
    assert "events" not in result
    assert len(vendor.requests) == before


@pytest.mark.parametrize(
    "arguments",
    [
        {"provider": "twilio", "connection": "another-connection"},
        {"provider": "whatsapp_business"},
        {"provider": "twilio", "limit": 51},
        {"provider": "twilio", "since": -1},
        {"provider": "twilio", "direction": "received"},
    ],
)
def test_messaging_history_rejects_wrong_accounts_or_invalid_filters(
    messaging_engine: tuple[Rpc, TestClient, TwilioApi],
    fake_openai: FakeOpenAI,
    arguments: Json,
) -> None:
    rpc, _, vendor = messaging_engine
    connect_twilio(rpc)
    before = len(vendor.requests)
    result, _ = run_tool(fake_openai, rpc, "ListMessagingEvents", arguments)
    assert result["error"]
    assert "events" not in result
    assert len(vendor.requests) == before
