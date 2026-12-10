"""Revoked scope and account generations stop a multi-request connector before its write."""

import asyncio
import json
from collections.abc import Callable
from contextlib import closing

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.authority import AuthorityChanged
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, assemble_tools, capability_names, dispatch
from atlas.tools.tool_context import ActionContext, CatalogContext, DecisionContext, ServiceContext
from tests.api.rpc import Rpc
from tests.api.test_ws_dataverse import (
    RECORD,
    DataverseVendor,
    connect_dataverse,
    dataverse_providers,
)
from tests.api.test_ws_dataverse import (
    dataverse_engine as dataverse_engine,
)
from tests.api.test_ws_whatsapp_api import (
    MetaApi,
    connect_whatsapp,
    template_arguments,
)
from tests.api.test_ws_whatsapp_api import (
    whatsapp_engine as whatsapp_engine,
)


class RevokingDataverse(DataverseVendor):
    def __init__(self) -> None:
        super().__init__()
        self.revoked = False
        self.after_read: Callable[[], object] | None = None

    def answer(self, request: httpx.Request) -> httpx.Response:
        result = super().answer(request)
        if request.url.path.endswith("Microsoft.Dynamics.CRM.StringAttributeMetadata"):
            self.revoked = True
            if self.after_read:
                self.after_read()
        return result

    def check(self) -> None:
        if self.revoked:
            raise AuthorityChanged("The user corrected this request during the metadata read.")


class RevokingMeta(MetaApi):
    def __init__(self) -> None:
        super().__init__()
        self.revoked = False
        self.after_read: Callable[[], object] | None = None

    def answer(self, request: httpx.Request) -> httpx.Response:
        result = super().answer(request)
        if request.url.path.endswith("/message_templates"):
            self.revoked = True
            if self.after_read:
                self.after_read()
        return result

    def check(self) -> None:
        if self.revoked:
            raise AuthorityChanged("The user corrected this send during the template read.")


@pytest.mark.parametrize("action", ["create_record", "update_record"])
def test_dataverse_rechecks_scope_after_metadata_before_creating_or_updating(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor], action: str
) -> None:
    rpc, browser, _ = dataverse_engine
    connected = connect_dataverse(rpc, browser)
    vendor = RevokingDataverse()
    tools, catalogue = assemble_tools("chat")
    offered = capability_names(tools, catalogue)
    arguments = {"table": "lead", "fields": {"subject": "Requested lead"}}
    if action == "update_record":
        arguments.update({"id": RECORD, "etag": 'W/"42"'})
    with closing(connect()) as database:
        context = ToolContext(
            "dataverse-scope",
            MemoryStore(),
            database,
            services=ServiceContext(providers=dataverse_providers(vendor)),
            catalog=CatalogContext(offered=offered, tool_catalog=catalogue),
            decision=DecisionContext(authority_guard=vendor.check),
            action=ActionContext(
                provider_connection_ids=frozenset({str(connected["id"])}),
                reviewed_card_id="trusted-reviewed-dataverse-card",
            ),
        )
        result = asyncio.run(
            dispatch(
                "RunAppAction",
                json.dumps({"app": "dataverse", "action": action, "arguments": arguments}),
                context,
                offered=offered,
            )
        )
    assert vendor.revoked, result.output
    assert not result.ok and "corrected" in result.output
    assert not [request for request in vendor.requests if request.method in {"POST", "PATCH"}]


def test_whatsapp_rechecks_scope_after_reading_the_reviewed_template_before_sending(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
) -> None:
    rpc, _, _ = whatsapp_engine
    connected = connect_whatsapp(rpc)
    vendor = RevokingMeta()
    provider = Provider(
        OAuthApp("whatsapp_business", "WhatsApp Business", "", "", "", "", ()),
        httpx.AsyncClient(transport=httpx.MockTransport(vendor.answer)),
    )
    tools, catalogue = assemble_tools("chat")
    offered = capability_names(tools, catalogue)
    with closing(connect()) as database:
        context = ToolContext(
            "whatsapp-scope",
            MemoryStore(),
            database,
            services=ServiceContext(providers=Providers(provider)),
            catalog=CatalogContext(offered=offered, tool_catalog=catalogue),
            decision=DecisionContext(authority_guard=vendor.check),
            action=ActionContext(
                provider_connection_ids=frozenset({str(connected["connection"]["id"])}),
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
    assert vendor.revoked, result.output
    assert not result.ok and "corrected" in result.output
    assert not [request for request in vendor.requests if request.method == "POST"]


def test_disconnecting_dataverse_during_metadata_preflight_stops_the_captured_token_write(
    dataverse_engine: tuple[Rpc, TestClient, DataverseVendor],
) -> None:
    rpc, browser, _ = dataverse_engine
    connected = connect_dataverse(rpc, browser)
    identifier = str(connected["id"])
    vendor = RevokingDataverse()
    vendor.after_read = lambda: rpc.call("connection.remove", {"connection_id": identifier})
    tools, catalogue = assemble_tools("chat")
    offered = capability_names(tools, catalogue)
    with closing(connect()) as database:
        context = ToolContext(
            "dataverse-account-change",
            MemoryStore(),
            database,
            services=ServiceContext(providers=dataverse_providers(vendor)),
            catalog=CatalogContext(offered=offered, tool_catalog=catalogue),
            action=ActionContext(
                provider_connection_ids=frozenset({identifier}),
                reviewed_card_id="trusted-reviewed-dataverse-card",
            ),
        )
        result = asyncio.run(
            dispatch(
                "RunAppAction",
                json.dumps(
                    {
                        "app": "dataverse",
                        "action": "update_record",
                        "arguments": {
                            "table": "lead",
                            "id": RECORD,
                            "etag": 'W/"42"',
                            "fields": {"subject": "Requested lead"},
                        },
                    }
                ),
                context,
                offered=offered,
            )
        )
    assert vendor.revoked, result.output
    assert rpc.call("connection.list")["connections"] == []
    assert not result.ok, result.output
    assert not [request for request in vendor.requests if request.method in {"POST", "PATCH"}]


def test_disconnecting_whatsapp_after_template_read_stops_the_captured_token_send(
    whatsapp_engine: tuple[Rpc, TestClient, MetaApi],
) -> None:
    rpc, _, _ = whatsapp_engine
    connected = connect_whatsapp(rpc)
    identifier = str(connected["connection"]["id"])
    vendor = RevokingMeta()
    vendor.after_read = lambda: rpc.call("connection.remove", {"connection_id": identifier})
    provider = Provider(
        OAuthApp("whatsapp_business", "WhatsApp Business", "", "", "", "", ()),
        httpx.AsyncClient(transport=httpx.MockTransport(vendor.answer)),
    )
    tools, catalogue = assemble_tools("chat")
    offered = capability_names(tools, catalogue)
    with closing(connect()) as database:
        context = ToolContext(
            "whatsapp-account-change",
            MemoryStore(),
            database,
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
    assert vendor.revoked, result.output
    assert rpc.call("connection.list")["connections"] == []
    assert not result.ok, result.output
    assert not [request for request in vendor.requests if request.method == "POST"]
