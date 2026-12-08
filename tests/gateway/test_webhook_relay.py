"""Webhook relay server (`atlas.gateway.relay`) tests: token auth, tenant isolation, allowlisted
forwarding, disconnect 503 retry semantics, and end-to-end delivery through the real RelayBroker
into Atlas's FastAPI app."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from atlas.api.app import create_app
from atlas.gateway import relay
from atlas.integrations.relay_broker import RelayBroker, RelayHttpRequest, RelayHttpResponse
from atlas.integrations.route_broker import HeldElsewhere
from atlas.source_event_route import MOST_BYTES


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def _running_relay(cfg: relay.RelayConfig) -> Iterator[tuple[str, str]]:
    """Run the real FastAPI relay server on an ephemeral loopback port."""
    port = _free_port()
    app = relay.create_app(cfg)
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", ws="websockets")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    http_base = f"http://127.0.0.1:{port}"
    ws_url = f"ws://127.0.0.1:{port}/ws/relay"
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        try:
            resp = httpx.get(f"{http_base}/health", timeout=0.5)
            if resp.status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.05)
    else:
        server.should_exit = True
        thread.join(timeout=5)
        raise RuntimeError("Relay server did not become healthy in time")
    try:
        yield http_base, ws_url
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_relay_auth_health_and_tenant_isolation() -> None:
    cfg = relay.RelayConfig(
        public_url="https://hooks.example.com",
        tokens={"tok-alice": "alice", "tok-bob": "bob"},
        gmail_topic="projects/p/topics/gmail",
        gmail_service_account="push@p.iam.gserviceaccount.com",
    )
    app = relay.create_app(cfg)
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body == {"ok": True, "connected_tenants": 0, "routes": 0}
    assert "tok-alice" not in health.text
    assert "alice" not in health.text

    # Unauthenticated and wrong-token WebSocket connections are refused.
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws/relay"):
        pass
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/ws/relay", headers={"Authorization": "Bearer wrong"}),
    ):
        pass

    route = "a" * 32
    with (
        client.websocket_connect("/ws/relay", headers={"Authorization": "Bearer tok-alice"}) as wsa,
        client.websocket_connect("/ws/relay", headers={"Authorization": "Bearer tok-bob"}) as wsb,
    ):
        hello_a = wsa.receive_json()
        hello_b = wsb.receive_json()
        assert hello_a["type"] == "hello"
        assert hello_a["public_url"] == "https://hooks.example.com"
        assert hello_a["gmail_topic"] == "projects/p/topics/gmail"
        assert hello_a["gmail_service_account"] == "push@p.iam.gserviceaccount.com"
        assert hello_b["type"] == "hello"

        # Invalid route format is refused.
        wsa.send_json(
            {
                "type": "rpc",
                "id": "bad-1",
                "op": "register",
                "provider": "linear",
                "route": "not-32-hex",
                "connection_id": "conn-a",
            }
        )
        assert wsa.receive_json()["ok"] is False

        # Alice claims route; Bob is rejected with held_elsewhere=True.
        wsa.send_json(
            {
                "type": "rpc",
                "id": "reg-1",
                "op": "register",
                "provider": "linear",
                "route": route,
                "connection_id": "conn-a",
            }
        )
        res_a = wsa.receive_json()
        assert res_a == {
            "type": "rpc_result",
            "id": "reg-1",
            "ok": True,
            "callback_url": f"https://hooks.example.com/events/linear/{route}",
        }

        wsb.send_json(
            {
                "type": "rpc",
                "id": "reg-2",
                "op": "register",
                "provider": "linear",
                "route": route,
                "connection_id": "conn-b",
            }
        )
        res_b = wsb.receive_json()
        assert res_b["ok"] is False
        assert res_b["held_elsewhere"] is True

        assert client.get("/health").json() == {"ok": True, "connected_tenants": 2, "routes": 1}

        # Alice forgets the connection; Bob can now claim the route.
        wsa.send_json({"type": "rpc", "id": "f-1", "op": "forget", "connection_id": "conn-a"})
        assert wsa.receive_json()["ok"] is True

        wsb.send_json(
            {
                "type": "rpc",
                "id": "reg-3",
                "op": "register",
                "provider": "linear",
                "route": route,
                "connection_id": "conn-b",
            }
        )
        assert wsb.receive_json()["ok"] is True


def test_relay_end_to_end_with_real_relay_broker_and_atlas_app(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    cfg = relay.RelayConfig(
        public_url="https://hooks.example.com",
        tokens={"secret-token-1": "home-mac", "secret-token-2": "other-mac"},
    )
    route = "b" * 32
    seen: list[RelayHttpRequest] = []

    async def scenario(http_base: str, ws_url: str) -> None:
        atlas_app = create_app(observe_sources=False, run_briefs=False)

        async def forward(req: RelayHttpRequest) -> RelayHttpResponse:
            seen.append(req)
            target = f"{req.path}?{req.query}" if req.query else req.path
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=atlas_app), base_url="http://atlas.local"
            ) as local:
                resp = await local.request(
                    req.method, target, headers=list(req.headers), content=req.body
                )
            return RelayHttpResponse(resp.status_code, tuple(resp.headers.items()), resp.content)

        broker = RelayBroker(ws_url, "secret-token-1", forward=forward, reconnect_min=0.05)
        other = RelayBroker(ws_url, "secret-token-2", reconnect_min=0.05)
        runner = asyncio.create_task(broker.run())
        runner2 = asyncio.create_task(other.run())
        try:
            callback = await broker.route("slack", route, "conn-slack-1")
            assert callback == f"https://hooks.example.com/events/slack/{route}"

            # Another tenant's RelayBroker receives HeldElsewhere on the same route.
            with pytest.raises(HeldElsewhere):
                await other.route("slack", route, "conn-slack-2")

            async with httpx.AsyncClient() as http:
                # Unknown route returns 404.
                missing = await http.post(f"{http_base}/events/slack/{'c' * 32}", content=b"{}")
                assert missing.status_code == 404

                # Disallowed path returns 404 and never reaches Atlas.
                disallowed = await http.post(f"{http_base}/api/secret", content=b"{}")
                assert disallowed.status_code == 404

                # Oversized body (> MOST_BYTES) is rejected with 413 before crossing WebSocket.
                oversized = await http.post(
                    f"{http_base}/events/slack/{route}",
                    content=b"x" * (MOST_BYTES + 1),
                )
                assert oversized.status_code == 413
                assert seen == []

                # Valid Slack webhook POST crosses the WebSocket into Atlas's /events/slack route.
                payload = json.dumps({"type": "url_verification", "challenge": "abc"}).encode()
                delivered = await http.post(
                    f"{http_base}/events/slack/{route}?v=1",
                    headers={"Content-Type": "application/json", "X-Slack-Signature": "v0=dead"},
                    content=payload,
                )
                # Atlas's real Slack route runs and responds (401/404 for unknown binding, proving
                # the request reached the engine intact with headers, query, and raw body).
                assert delivered.status_code in {401, 404}
                assert len(seen) == 1
                assert seen[0].path == f"/events/slack/{route}"
                assert seen[0].query == "v=1"
                assert seen[0].body == payload
                hdrs = {k.lower(): v for k, v in seen[0].headers}
                assert hdrs.get("x-slack-signature") == "v0=dead"

                # While disconnected, its claimed route returns 503 so providers retry.
                await broker.close()
                await runner
                offline_resp = await http.post(f"{http_base}/events/slack/{route}", content=payload)
                assert offline_resp.status_code == 503
        finally:
            await broker.close()
            await other.close()
            for task in (runner, runner2):
                if not task.done():
                    task.cancel()
            await asyncio.gather(runner, runner2, return_exceptions=True)

    with _running_relay(cfg) as (http_base, ws_url):
        asyncio.run(scenario(http_base, ws_url))


def test_parse_tokens_supports_single_json_and_pairs() -> None:
    assert relay.parse_tokens(single="secret-1", raw_map=None) == {"secret-1": "default"}
    assert relay.parse_tokens(single=None, raw_map='{"tok-a": "alice", "tok-b": "bob"}') == {
        "tok-a": "alice",
        "tok-b": "bob",
    }
    assert relay.parse_tokens(single=None, raw_map="alice:tok-a,bob:tok-b") == {
        "tok-a": "alice",
        "tok-b": "bob",
    }
    with pytest.raises(ValueError):
        relay.parse_tokens(single=None, raw_map=None)
