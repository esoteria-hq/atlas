"""One-time codes let a self-hosted phone sign in with its own revocable key."""

import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from atlas import config_profile
from atlas.api import auth
from atlas.api.app import create_app
from atlas.cli import main
from atlas.credential_shapes import CREDENTIAL_PATTERN
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

SERVER = "https://atlas.example.com"
OWNER = {"Authorization": "Bearer owner-key"}


def _ticket(code: str) -> str:
    assert code.startswith("atlas_pair1_")
    assert CREDENTIAL_PATTERN.fullmatch(code)
    fields = json.loads(base64.urlsafe_b64decode(code.removeprefix("atlas_pair1_") + "=="))
    assert fields == {"server_url": SERVER, "ticket": fields["ticket"]}
    assert "owner-key" not in fields["ticket"]
    return fields["ticket"]


def _issue(client: TestClient) -> str:
    response = client.post("/pairing/tickets", headers=OWNER, json={"server_url": SERVER})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["expires_in"] == 300
    return _ticket(response.json()["code"])


def test_one_ticket_issues_one_distinct_device_credential(isolated_home: Path) -> None:
    auth.save_token("owner-key")
    client = TestClient(create_app())
    ticket = _issue(client)
    assert not auth.is_profile_token(ticket)
    assert all(
        ticket.encode() not in p.read_bytes() for p in isolated_home.rglob("*") if p.is_file()
    )
    request = {"ticket": ticket, "name": "My iPhone"}
    response = client.post("/pairing/exchange", json=request)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    token = response.json()["token"]
    assert token not in {ticket, "owner-key"}
    assert client.get("/health", headers={"Authorization": f"Bearer {token}"}).is_success
    assert client.post("/pairing/exchange", json=request).status_code == 401
    assert [t.id for t in auth.list_device_tokens()] == [response.json()["device_id"]]
    assert all(
        token.encode() not in p.read_bytes() for p in isolated_home.rglob("*") if p.is_file()
    )


def test_expiry_rotation_and_new_code_invalidate_the_old_ticket() -> None:
    auth.save_token("owner-key")
    clock = MovableClock(datetime(2026, 12, 12, tzinfo=UTC))
    client = TestClient(create_app(clock=clock))

    def refused(ticket: str) -> None:
        reply = client.post("/pairing/exchange", json={"ticket": ticket, "name": "Phone"})
        assert reply.status_code == 401
        assert ticket not in reply.text

    first = _issue(client)
    second = _issue(client)
    refused(first)
    clock.now += timedelta(minutes=5)
    refused(second)
    third = _issue(client)
    auth.save_token("replacement")
    refused(third)
    assert not auth.list_device_tokens()


def test_only_the_self_hosted_primary_bearer_can_issue(monkeypatch: pytest.MonkeyPatch) -> None:
    auth.save_token("owner-key")
    _, token = auth.create_device_token("Phone")
    client = TestClient(create_app())
    endpoint = "/pairing/tickets"
    params = {"server_url": SERVER}
    assert client.post(endpoint, json=params).status_code == 401
    other = {"Authorization": f"Bearer {token}"}
    assert client.post(endpoint, headers=other, json=params).status_code == 403
    client.cookies.set("atlas_token", "owner-key")
    browser = {"Origin": "http://testserver"}
    assert client.post(endpoint, headers=browser, json=params).status_code == 403
    for url in ["http://untrusted.test", "https://user:pw@example.com", SERVER + "?key=secret"]:
        assert client.post(endpoint, headers=OWNER, json={"server_url": url}).status_code == 400
    ticket = _issue(client)
    monkeypatch.setattr(config_profile, "_served_as", "hosted")
    assert client.post(endpoint, headers=OWNER, json=params).status_code == 404
    body = {"ticket": ticket, "name": "Phone"}
    assert client.post("/pairing/exchange", json=body).status_code == 404
    assert len(auth.list_device_tokens()) == 1


def test_invalid_exchange_never_echoes_the_code_or_consumes_it() -> None:
    auth.save_token("owner-key")
    client = TestClient(create_app())
    ticket = _issue(client)
    endpoint = "/pairing/exchange"
    for name in ["", "Phone\nFake Device", "x" * 81]:
        reply = client.post(endpoint, json={"ticket": ticket, "name": name})
        assert reply.status_code == 400
        assert ticket not in reply.text
    assert client.post(endpoint, json={"ticket": "a" * 43, "name": "X"}).status_code == 401
    assert client.post(endpoint, json={"ticket": ticket, "name": "Phone"}).status_code == 200


def test_primary_lists_and_revokes_a_phone_without_disconnecting_another_device() -> None:
    auth.save_token("owner-key")
    laptop, laptop_token = auth.create_device_token("Work laptop")
    with TestClient(create_app()) as client:
        body = {"ticket": _issue(client), "name": "My Phone"}
        result = client.post("/pairing/exchange", json=body).json()
        phone = {"Authorization": f"Bearer {result['token']}"}
        url = "/pairing/devices"
        response = client.get(url, headers=phone)
        assert response.status_code == 200
        assert response.json()["can_manage"] is False
        assert [r["id"] for r in response.json()["devices"] if r["current"]] == [
            result["device_id"]
        ]
        assert client.delete(f"{url}/{laptop.id}", headers=phone).status_code == 403
        listing = client.get(url, headers=OWNER)
        assert listing.json()["can_manage"] is True
        assert {d["name"] for d in listing.json()["devices"]} == {"Work laptop", "My Phone"}
        assert laptop.sha256 not in listing.text
        assert result["token"] not in listing.text
        with (
            client.websocket_connect("/ws", headers=phone) as phone_ws,
            client.websocket_connect(
                "/ws", headers={"Authorization": f"Bearer {laptop_token}"}
            ) as laptop_ws,
        ):
            assert Rpc(phone_ws).call("ping") == {}
            revoke = f"{url}/{result['device_id']}"
            assert client.delete(revoke, headers=OWNER).status_code == 204
            with pytest.raises(WebSocketDisconnect) as closed:
                phone_ws.receive_json()
            assert closed.value.code == auth.TOKEN_ENDED
            assert Rpc(laptop_ws).call("ping") == {}
            assert client.get("/health", headers=phone).status_code == 401
            assert client.delete(revoke, headers=OWNER).status_code == 404
        assert [d["id"] for d in client.get(url, headers=OWNER).json()["devices"]] == [laptop.id]


def test_revoking_from_command_line_refuses_further_socket_calls() -> None:
    auth.save_token("owner-key")
    phone, phone_token = auth.create_device_token("My phone")
    with (
        TestClient(create_app()) as client,
        client.websocket_connect(
            "/ws", headers={"Authorization": f"Bearer {phone_token}"}
        ) as socket,
    ):
        assert Rpc(socket).call("ping") == {}
        main(["token", "revoke", phone.id])
        with pytest.raises(WebSocketDisconnect) as closed:
            Rpc(socket).call("ping")
        assert closed.value.code == auth.TOKEN_ENDED
