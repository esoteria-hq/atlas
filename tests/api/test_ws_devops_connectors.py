"""End-to-end WebSocket & HTTP checks for Wave A1 Dev/Ops & Support connectors."""

import hashlib
import hmac
import json
from typing import Any, cast

import boto3  # pyright: ignore[reportMissingTypeStubs] - boto3 ships no type stubs
import httpx
import pytest
from botocore.stub import (  # pyright: ignore[reportMissingTypeStubs] - botocore ships no type stubs
    Stubber,
)

from atlas import apps
from atlas.api.app import create_app
from atlas.integrations import api_keys, aws_api, pagerduty_webhooks
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.tokens import load_key_secrets
from atlas.store import routines
from atlas.store.db import connect
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI


def _provider(app_id: str, handler: Any) -> Provider:
    app = apps.app_named(app_id)
    assert app is not None
    return Provider(
        app=api_keys.key_app(app),
        http=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


def _stored_settings_json(connection_id: str) -> str:
    db = connect()
    try:
        row = db.execute(
            "SELECT settings FROM connections WHERE id = ?", (connection_id,)
        ).fetchone()
    finally:
        db.close()
    assert row is not None
    return str(row[0])


def test_wave_a1_connectors_are_listed_with_region_and_secret_metadata(
    fake_openai: FakeOpenAI,
) -> None:
    with (
        rep_client(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws") as socket,
    ):
        listed = {c["id"]: c for c in Rpc(socket).call("connector.list")["connectors"]}

    for cid, shelf in (
        ("datadog", "code"),
        ("pagerduty", "code"),
        ("aws", "code"),
        ("intercom", "crm"),
    ):
        entry = listed[cid]
        assert (entry["shelf"], entry["connects_by"], entry["offered"]) == (shelf, "key", True)
        assert entry["key_help"] is not None

    dd_settings = {s["id"]: s for s in listed["datadog"]["settings"]}
    assert dd_settings["application_key"]["secret"] is True
    assert {c["value"] for c in dd_settings["region"]["choices"]} == {
        "us1",
        "us3",
        "us5",
        "eu1",
        "ap1",
    }
    aws_settings = {s["id"]: s for s in listed["aws"]["settings"]}
    assert aws_settings["session_token"]["secret"] is True
    assert aws_settings["access_key_id"]["secret"] is False


def test_datadog_add_key_seals_application_key_and_runs_read_vs_gated_write(
    fake_openai: FakeOpenAI,
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/api/v1/validate":
            return httpx.Response(200, json={"valid": True})
        if request.url.path == "/api/v1/monitor":
            return httpx.Response(200, json=[{"id": 42, "name": "High p99", "overall_state": "OK"}])
        return httpx.Response(404)

    providers = Providers(_provider("datadog", handler))
    with (
        rep_client(create_app(openai=fake_openai.client(), providers=providers)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        added = rpc.call(
            "connection.add_key",
            {
                "connector": "datadog",
                "key": "dd-api-key-123",
                "settings": {"region": "eu1"},
                "secrets": {"application_key": "dd-app-secret-456"},
            },
        )["connection"]
        raw_settings = _stored_settings_json(added["id"])
        assert "dd-app-secret-456" not in raw_settings and "application_key" not in raw_settings
        assert load_key_secrets(added["id"]) == {"application_key": "dd-app-secret-456"}

        seen.clear()
        found, _ = run_tool(
            fake_openai, rpc, "SearchAppActions", {"app": "datadog", "query": "monitor"}
        )
        runs_by_action = {a["action"]: a["runs"] for a in found["actions"]}
        assert runs_by_action["list_monitors"] == "at once"
        assert runs_by_action["mute_monitor"] != "at once"

        read, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": "datadog", "action": "list_monitors", "arguments": {}},
        )
        assert read["response"]["items"][0]["id"] == 42
        assert seen[0].url.host == "api.datadoghq.eu"
        assert seen[0].headers["dd-api-key"] == "dd-api-key-123"
        assert seen[0].headers["dd-application-key"] == "dd-app-secret-456"


def test_pagerduty_key_connect_read_gate_and_webhook_route(
    fake_openai: FakeOpenAI,
) -> None:
    pd_seen: list[httpx.Request] = []

    def pd_handler(request: httpx.Request) -> httpx.Response:
        pd_seen.append(request)
        if request.url.path == "/users/me":
            return httpx.Response(200, json={"user": {"id": "PUSER1", "email": "oncall@acme.com"}})
        if request.url.path == "/incidents":
            return httpx.Response(200, json={"incidents": [{"id": "PINC1", "title": "API 5xx"}]})
        return httpx.Response(404)

    app = create_app(
        openai=fake_openai.client(), providers=Providers(_provider("pagerduty", pd_handler))
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        rpc.call(
            "connection.add_key",
            {"connector": "pagerduty", "key": "pd-token-99", "settings": {"region": "eu"}},
        )
        pd_read, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": "pagerduty", "action": "list_incidents", "arguments": {}},
        )
        assert pd_read["response"]["incidents"][0]["id"] == "PINC1"
        assert pd_seen[-1].url.host == "api.eu.pagerduty.com"
        assert pd_seen[-1].headers["authorization"] == "Token token=pd-token-99"

        pd_found, _ = run_tool(
            fake_openai, rpc, "SearchAppActions", {"app": "pagerduty", "query": "incident"}
        )
        pd_runs = {a["action"]: a["runs"] for a in pd_found["actions"]}
        assert pd_runs["list_incidents"] == "at once" and pd_runs["add_incident_note"] != "at once"

        db = connect()
        routine = routines.save(
            db,
            routine_id=None,
            name="On-call triage",
            instruction="Triage PagerDuty incidents.",
            schedule=None,
            timezone="UTC",
            enabled=True,
            next_at=None,
            now=1_700_000_000.0,
            trigger_json=json.dumps({"kind": "event", "source": "pagerduty.incident"}),
        )
        route_id, secret = "c" * 32, "s" * 32
        pagerduty_webhooks.save(
            route_id, pagerduty_webhooks.Binding(routine.id, generation=1, secrets=(secret,))
        )
        payload = json.dumps(
            {
                "event": {
                    "id": "evt-live-1",
                    "event_type": "incident.triggered",
                    "occurred_at": "2026-12-15T18:00:00Z",
                    "data": {"id": "PINC1", "title": "API 5xx", "urgency": "high"},
                }
            }
        ).encode()
        sig = "v1=" + hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        res = client.post(
            f"/events/pagerduty/{route_id}",
            content=payload,
            headers={"X-PagerDuty-Signature": sig, "Content-Type": "application/json"},
        )
        assert res.status_code == 202 and res.json() == {"accepted": True, "duplicate": False}


def test_intercom_key_connect_read_and_approval_gate(fake_openai: FakeOpenAI) -> None:
    ic_seen: list[httpx.Request] = []

    def ic_handler(request: httpx.Request) -> httpx.Response:
        ic_seen.append(request)
        if request.url.path == "/me":
            return httpx.Response(
                200, json={"id": "adm1", "email": "sup@acme.com", "app": {"id_code": "ws1"}}
            )
        if request.url.path == "/conversations":
            return httpx.Response(200, json={"conversations": [{"id": "conv1", "state": "open"}]})
        return httpx.Response(404)

    app = create_app(
        openai=fake_openai.client(), providers=Providers(_provider("intercom", ic_handler))
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        rpc.call(
            "connection.add_key",
            {"connector": "intercom", "key": "ic-token-88", "settings": {"region": "eu"}},
        )
        ic_read, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": "intercom", "action": "list_conversations", "arguments": {}},
        )
        assert ic_read["response"]["conversations"][0]["id"] == "conv1"
        assert ic_seen[-1].url.host == "api.eu.intercom.io"
        assert ic_seen[-1].headers["intercom-version"] == "2.11"

        ic_found, _ = run_tool(
            fake_openai, rpc, "SearchAppActions", {"app": "intercom", "query": "reply"}
        )
        ic_runs = {a["action"]: a["runs"] for a in ic_found["actions"]}
        assert ic_runs["reply_conversation"] != "at once"


def test_aws_add_key_seals_session_token_and_enforces_readonly_reads(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _client(service: str) -> Any:
        return cast(
            Any,
            boto3.client(  # pyright: ignore[reportUnknownMemberType] - boto3 ships no type stubs
                service,
                region_name="us-west-2",
                aws_access_key_id="ASIAIOSFODNN7EXAMPLE",
                aws_secret_access_key="secret-key-val",
            ),
        )

    sts: Any = _client("sts")
    s3: Any = _client("s3")
    sts_stub: Any = Stubber(sts)
    s3_stub: Any = Stubber(s3)
    sts_stub.add_response(
        "get_caller_identity",
        {"UserId": "AROA1", "Account": "123456789012", "Arn": "arn:aws:sts::123456789012:role/ro"},
        {},
    )
    s3_stub.add_response(
        "list_buckets",
        {"Owner": {"ID": "o1", "DisplayName": "ops"}, "Buckets": [{"Name": "prod-logs"}]},
        {},
    )

    class _FakeSession:
        def client(self, service: str, **_kwargs: Any) -> Any:
            return {"sts": sts, "s3": s3}[service]

    def _fake_factory(**_kw: Any) -> _FakeSession:
        return _FakeSession()

    monkeypatch.setattr(aws_api, "_default_session_factory", _fake_factory)
    with (
        sts_stub,
        s3_stub,
        rep_client(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        added = rpc.call(
            "connection.add_key",
            {
                "connector": "aws",
                "key": "secret-key-val",
                "settings": {"access_key_id": "ASIAIOSFODNN7EXAMPLE", "region": "us-west-2"},
                "secrets": {"session_token": "sts-session-secret-789"},
            },
        )["connection"]
        raw_settings = _stored_settings_json(added["id"])
        assert "sts-session-secret-789" not in raw_settings and "session_token" not in raw_settings
        assert load_key_secrets(added["id"]) == {"session_token": "sts-session-secret-789"}

        buckets, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": "aws", "action": "list_s3_buckets", "arguments": {}},
        )
        assert buckets["response"]["buckets"][0]["name"] == "prod-logs"

        blocked, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": "aws", "action": "terminate_instances", "arguments": {}},
        )
        assert "error" in blocked
