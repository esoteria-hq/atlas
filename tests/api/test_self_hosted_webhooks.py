"""Self-hosted P0.2b: DirectBroker, RelayBroker, webhook config selection, and end-to-end
WebSocket relay forwarding into the real FastAPI webhook endpoints."""

from __future__ import annotations

import asyncio
import base64
import json
from contextlib import suppress
from pathlib import Path
from typing import Any

import httpx
import pytest
import websockets
from websockets.asyncio.server import ServerConnection, serve

from atlas.api.app import create_app
from atlas.integrations import (
    direct_broker,
    graph_event_bindings,
    relay_broker,
    route_broker,
)
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_tavily import FakeTavily


@pytest.fixture
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(b"w" * 32).decode())
    for var in (
        "ATLAS_PUBLIC_URL",
        "ATLAS_WEBHOOK_RELAY_URL",
        "ATLAS_WEBHOOK_RELAY_TOKEN",
        "ATLAS_GMAIL_PUBSUB_TOPIC",
        "ATLAS_GMAIL_PUBSUB_SERVICE_ACCOUNT",
        "ATLAS_GMAIL_ROUTE",
        "ATLAS_SLACK_ROUTE",
    ):
        monkeypatch.delenv(var, raising=False)
    return tmp_path


def test_route_broker_from_config_selects_direct_relay_or_inactive(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing_socket = isolated_home / "no-broker.sock"
    inactive = route_broker.route_broker_from_config(socket=missing_socket)
    assert not inactive.present()

    monkeypatch.setenv("ATLAS_PUBLIC_URL", "https://atlas.example.com/")
    direct = route_broker.route_broker_from_config(socket=missing_socket)
    assert isinstance(direct, direct_broker.DirectBroker)
    assert direct.present()

    monkeypatch.delenv("ATLAS_PUBLIC_URL")
    monkeypatch.setenv("ATLAS_WEBHOOK_RELAY_URL", "wss://hooks.example.com/v1/connect")
    monkeypatch.setenv("ATLAS_WEBHOOK_RELAY_TOKEN", "relay-secret-token")
    relayed = route_broker.route_broker_from_config(socket=missing_socket)
    assert isinstance(relayed, relay_broker.RelayBroker)
    assert relayed.present()

    (isolated_home / "config.yaml").write_text("webhooks:\n  mode: off\n")
    disabled = route_broker.route_broker_from_config(socket=missing_socket)
    assert not disabled.present()


def test_direct_broker_routes_all_providers_and_verifies_identities_locally(
    isolated_home: Path,
) -> None:
    def vendor(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://gmail.googleapis.com/gmail/v1/users/me/profile"):
            return httpx.Response(200, json={"emailAddress": "Dana@Acme.com"})
        if url.startswith("https://slack.com/api/auth.test"):
            return httpx.Response(
                200, json={"ok": True, "team_id": "T12345678", "user_id": "U12345678"}
            )
        if url.startswith("https://slack.com/api/conversations.list"):
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "channels": [
                        {"id": "C12345678", "is_member": True},
                        {"id": "C99999999", "is_member": False},
                        {"id": "D12345678", "is_im": True},
                    ],
                    "response_metadata": {"next_cursor": ""},
                },
            )
        if url.startswith("https://api.linear.app/graphql"):
            return httpx.Response(
                200,
                json={
                    "data": {
                        "viewer": {"id": "lin-user-1"},
                        "organization": {"id": "lin-org-1"},
                    }
                },
            )
        if url == "https://api.github.com/user":
            return httpx.Response(200, json={"id": 777})
        if url.startswith("https://api.github.com/user/installations"):
            return httpx.Response(200, json={"installations": [{"id": 101}, {"id": 202}]})
        return httpx.Response(404)

    http = httpx.AsyncClient(transport=httpx.MockTransport(vendor))
    no_pubsub = direct_broker.DirectBroker("https://atlas.example.com", http=http)
    assert no_pubsub.present()

    route_id = "a" * 32
    assert (
        asyncio.run(no_pubsub.route("graph", route_id, "conn-1"))
        == f"https://atlas.example.com/events/graph/{route_id}"
    )
    with pytest.raises(route_broker.NotRouted):
        asyncio.run(no_pubsub.gmail(route_id, "conn-1", "goog-token"))

    with_pubsub = direct_broker.DirectBroker(
        "https://atlas.example.com",
        gmail_topic="projects/p/topics/gmail",
        gmail_service_account="push@p.iam.gserviceaccount.com",
        http=http,
    )
    gmail = asyncio.run(with_pubsub.gmail(route_id, "conn-1", "goog-token"))
    assert gmail.mailbox == "dana@acme.com"
    assert gmail.callback_url == f"https://atlas.example.com/events/google/{route_id}"
    assert gmail.topic == "projects/p/topics/gmail"

    slack_1 = asyncio.run(with_pubsub.slack("conn-slack", "xoxp-tok"))
    slack_2 = asyncio.run(with_pubsub.slack("conn-slack", "xoxp-tok"))
    assert slack_1.route == slack_2.route
    assert len(slack_1.route) == 32
    assert slack_1.workspace_id == "T12345678"
    assert slack_1.user_id == "U12345678"
    assert slack_1.channel_ids == ("C12345678", "D12345678")

    lin = asyncio.run(with_pubsub.linear(route_id, "conn-lin", "lin-tok"))
    assert lin == route_broker.LinearRoute("lin-org-1", "lin-user-1")

    gh = asyncio.run(with_pubsub.github(route_id, "conn-gh", "gh-tok"))
    assert gh == route_broker.GitHubRoute(("101", "202"), "777")

    relay_addr = asyncio.run(with_pubsub.model_relay())
    assert relay_addr.startswith("https://atlas.example.com/model-relay/")
    assert relay_addr.endswith("/v1")


class _FakeRelayServer:
    def __init__(self) -> None:
        self.registrations: list[dict[str, Any]] = []
        self.responses: dict[str, dict[str, Any]] = {}
        self.sockets: list[ServerConnection] = []
        self.hello_ready = asyncio.Event()
        self.registered = asyncio.Event()
        self.responded = asyncio.Event()

    async def wait_response(self, request_id: str) -> dict[str, Any]:
        while request_id not in self.responses:
            self.responded.clear()
            await asyncio.wait_for(self.responded.wait(), timeout=5.0)
        return self.responses[request_id]

    async def handle(self, ws: ServerConnection) -> None:
        assert ws.request is not None
        assert ws.request.headers.get("authorization") == "Bearer relay-secret"
        self.sockets.append(ws)
        await ws.send(json.dumps({"type": "hello", "public_url": "https://hooks.esoteria.example"}))
        self.hello_ready.set()
        try:
            async for raw in ws:
                assert isinstance(raw, str)
                frame = json.loads(raw)
                if frame.get("type") == "http_response":
                    self.responses[str(frame["id"])] = frame
                    self.responded.set()
                    continue
                if frame.get("type") != "rpc":
                    continue
                if frame["op"] == "register":
                    self.registrations.append(frame)
                    url = f"https://hooks.esoteria.example/events/{frame['provider']}/{frame['route']}"
                    await ws.send(
                        json.dumps(
                            {
                                "type": "rpc_result",
                                "id": frame["id"],
                                "ok": True,
                                "callback_url": url,
                            }
                        )
                    )
                    self.registered.set()
                elif frame["op"] == "forget":
                    await ws.send(json.dumps({"type": "rpc_result", "id": frame["id"], "ok": True}))
        except websockets.ConnectionClosed:
            pass


def test_relay_broker_forwards_webhooks_blocks_internal_paths_and_replays_on_reconnect(
    isolated_home: Path,
) -> None:
    async def run_scenario() -> None:
        fake_relay = _FakeRelayServer()
        async with serve(fake_relay.handle, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            relay = relay_broker.RelayBroker(
                f"ws://127.0.0.1:{port}/v1/connect",
                "relay-secret",
                reconnect_min=0.05,
                reconnect_max=0.1,
            )
            app = create_app(
                transport=FakeOpenAI().transport(),
                web_search=FakeTavily(),
                observe_sources=False,
                route_broker=relay,
            )
            relay_task = asyncio.create_task(relay.run())
            try:
                await asyncio.wait_for(fake_relay.hello_ready.wait(), timeout=5.0)
                route_id = "f" * 32
                callback_url = await relay.route("graph", route_id, "conn-ms")
                assert callback_url == f"https://hooks.esoteria.example/events/graph/{route_id}"
                graph_event_bindings.save(
                    route_id,
                    graph_event_bindings.Binding(
                        connection_id="conn-ms",
                        resource="me/events",
                        product="calendar",
                        client_state="s" * 32,
                        subscription_id="sub-1",
                        revision=1,
                        notification_url=callback_url,
                        expires_at=9999999999.0,
                        tenant_id="tenant-1",
                    ),
                )
                ws = fake_relay.sockets[-1]
                await ws.send(
                    json.dumps(
                        {
                            "type": "http_request",
                            "id": "req-handshake",
                            "method": "POST",
                            "path": f"/events/graph/{route_id}",
                            "query": "validationToken=hello-graph",
                            "headers": [["content-type", "text/plain"]],
                            "body_b64": "",
                        }
                    )
                )
                handshake = await fake_relay.wait_response("req-handshake")
                assert handshake["status"] == 200
                assert base64.b64decode(handshake["body_b64"]) == b"hello-graph"

                await ws.send(
                    json.dumps(
                        {
                            "type": "http_request",
                            "id": "req-internal",
                            "method": "GET",
                            "path": "/health",
                            "query": "",
                            "headers": [],
                            "body_b64": "",
                        }
                    )
                )
                blocked = await fake_relay.wait_response("req-internal")
                assert blocked["status"] == 403

                before = len(fake_relay.registrations)
                fake_relay.hello_ready.clear()
                fake_relay.registered.clear()
                await ws.close()
                await asyncio.wait_for(fake_relay.hello_ready.wait(), timeout=5.0)
                await asyncio.wait_for(fake_relay.registered.wait(), timeout=5.0)
                assert len(fake_relay.registrations) > before
                assert fake_relay.registrations[-1]["route"] == route_id
                assert app is not None
            finally:
                await relay.close()
                relay_task.cancel()
                with suppress(asyncio.CancelledError):
                    await relay_task

    asyncio.run(run_scenario())
