"""Reconnecting the selected account during preflight invalidates its admitted outbound send."""

import asyncio
import json
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, assemble_tools, capability_names, dispatch
from atlas.tools.tool_context import ActionContext, CatalogContext, ServiceContext
from tests.api import test_ws_whatsapp_api as whatsapp_examples
from tests.api.rpc import Rpc
from tests.api.test_ws_whatsapp_api import (
    MetaApi,
    connect_whatsapp,
    template_arguments,
)
from tests.api.test_ws_whatsapp_api import (
    whatsapp_engine as whatsapp_engine,
)
from tests.fakes.clock import MovableClock


class ReconnectingMeta(MetaApi):
    def __init__(self, reconnect: Callable[[], None]) -> None:
        super().__init__()
        self.reconnect = reconnect
        self.changed = False

    def answer(self, request: httpx.Request) -> httpx.Response:
        response = super().answer(request)
        if request.method == "GET" and request.url.path.endswith("/message_templates"):
            self.reconnect()
            self.changed = True
        return response


def test_same_account_reconnect_during_template_preflight_blocks_the_old_send(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rpc, _, _ = whatsapp_engine
    connected = connect_whatsapp(rpc)
    identifier = str(connected["connection"]["id"])
    reconnected: dict[str, Any] = {}

    def reconnect() -> None:
        clock.now += timedelta(seconds=1)
        monkeypatch.setattr(whatsapp_examples, "APP_SECRET", "rotated-example-app-secret")
        reconnected.update(connect_whatsapp(rpc))
        assert reconnected["refused"] is None

    vendor = ReconnectingMeta(reconnect)
    provider = Provider(
        OAuthApp("whatsapp_business", "WhatsApp Business", "", "", "", "", ()),
        httpx.AsyncClient(transport=httpx.MockTransport(vendor.answer)),
    )
    tools, catalogue = assemble_tools("chat")
    offered = capability_names(tools, catalogue)
    with closing(connect()) as database:
        context = ToolContext(
            "whatsapp-reconnected",
            MemoryStore(),
            database,
            clock=clock,
            services=ServiceContext(providers=Providers(provider)),
            catalog=CatalogContext(offered=offered, tool_catalog=catalogue),
            action=ActionContext(
                provider_connection_ids=frozenset({identifier}),
                reviewed_card_id="trusted-reviewed-whatsapp-card",
            ),
        )
        result = asyncio.run(
            dispatch(
                "RunAppAction",
                json.dumps(
                    {
                        "app": "whatsapp_business",
                        "action": "send_template",
                        "arguments": template_arguments(),
                    }
                ),
                context,
                offered=offered,
            )
        )
    assert vendor.changed, result.output
    assert reconnected["connection"]["id"] == identifier
    assert reconnected["connection"]["settings"] == connected["connection"]["settings"]
    assert reconnected["setup"]["callback_url"] != connected["setup"]["callback_url"]
    assert reconnected["setup"]["verification_token"] != connected["setup"]["verification_token"]
    assert not result.ok and "connection changed" in result.output
    assert not [request for request in vendor.requests if request.method == "POST"]
