"""Connector, catalogue, region routing, key check, and webhook binding tests for PagerDuty."""

import hashlib
import hmac
import json
from typing import Any

import httpx
import pytest

from atlas import paths
from atlas.apps_entry import ApiRoute
from atlas.integrations import api_apps, api_keys, pagerduty_webhooks
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyRefused
from atlas.integrations.pagerduty_api import PAGERDUTY_APP
from atlas.tools.app_rules import how_it_runs

type Json = dict[str, Any]

EXPECTED_READS = (
    "get_current_user",
    "list_incidents",
    "get_incident",
    "list_incident_notes",
    "list_oncalls",
    "list_services",
    "list_escalation_policies",
    "list_schedules",
    "list_log_entries",
)
EXPECTED_WRITES = (
    "update_incident",
    "add_incident_note",
    "create_incident",
    "snooze_incident",
)
ROUTE = "a" * 32
SECRET_ONE = "s" * 32
SECRET_TWO = "t" * 32


def _sign(secret: str, raw: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return f"v1={digest}"


def test_pagerduty_app_metadata_catalogue_and_approval_gates() -> None:
    assert PAGERDUTY_APP.id == "pagerduty"
    assert PAGERDUTY_APP.name == "PagerDuty"
    assert PAGERDUTY_APP.shelf == "code"
    assert PAGERDUTY_APP.connects_by == "key"
    assert PAGERDUTY_APP.only_listed is True
    assert PAGERDUTY_APP.seen_by_others == ("add_incident_note", "create_incident")

    assert isinstance(PAGERDUTY_APP.route, ApiRoute)
    assert PAGERDUTY_APP.route.base == "https://api.pagerduty.com"
    assert PAGERDUTY_APP.route.hosts == ("api.pagerduty.com", "api.eu.pagerduty.com")
    assert PAGERDUTY_APP.route.region_bases == {
        "us": "https://api.pagerduty.com",
        "eu": "https://api.eu.pagerduty.com",
    }
    assert PAGERDUTY_APP.route.auth == "pagerduty"
    assert PAGERDUTY_APP.route.headers["Accept"] == "application/vnd.pagerduty+json;version=2"
    assert PAGERDUTY_APP.route.response_bytes == 2 * 1024 * 1024
    assert PAGERDUTY_APP.route.withheld == ("api_key", "token")

    assert len(PAGERDUTY_APP.settings) == 1
    region_setting = PAGERDUTY_APP.settings[0]
    assert region_setting.id == "region"
    assert region_setting.kind == "choice"
    assert region_setting.asked == "with_key"
    assert region_setting.default == "us"
    assert region_setting.identity is True
    assert [choice[0] for choice in region_setting.choices] == ["us", "eu"]

    assert PAGERDUTY_APP.key_help is not None
    assert PAGERDUTY_APP.key_check is not None
    assert PAGERDUTY_APP.key_check.action == "get_current_user"
    assert PAGERDUTY_APP.key_check.account == ("user.id",)

    methods = api_apps.methods(PAGERDUTY_APP, {"region": "us"})
    assert len(methods) == 13
    assert set(methods) == set(EXPECTED_READS) | set(EXPECTED_WRITES)

    for action in EXPECTED_READS:
        assert methods[action].reads is True
        assert how_it_runs(PAGERDUTY_APP, action) == "reads"
        assert api_apps.has_input_schema(PAGERDUTY_APP, action)
        schema = methods[action].input_schema
        assert schema is not None and schema.get("additionalProperties") is False

    for action in EXPECTED_WRITES:
        assert methods[action].reads is False
        assert how_it_runs(PAGERDUTY_APP, action) == "changes"
        assert api_apps.has_input_schema(PAGERDUTY_APP, action)
        schema = methods[action].input_schema
        assert schema is not None and schema.get("additionalProperties") is False

    assert how_it_runs(PAGERDUTY_APP, "unlisted_action") == "never"
    assert {(c.action, c.argument, c.at_most) for c in PAGERDUTY_APP.caps} == {
        ("list_incidents", "limit", 100),
        ("list_services", "limit", 100),
        ("list_oncalls", "limit", 100),
    }


@pytest.mark.anyio
async def test_pagerduty_token_header_region_routing_and_withholding() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/incidents" and request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "incidents": [{"id": "P123", "title": "API latency", "token": "leaked-val"}],
                    "api_key": "should-be-withheld",
                },
            )
        if request.url.path == "/incidents/P123/notes" and request.method == "POST":
            return httpx.Response(201, json={"note": {"id": "N1", "content": "Investigating"}})
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        us_result = await api_apps.run(
            PAGERDUTY_APP,
            http,
            "pd-secret-token",
            "list_incidents",
            {"statuses[]": ["triggered", "acknowledged"], "limit": 25},
            settings={"region": "us"},
        )
        eu_result = await api_apps.run(
            PAGERDUTY_APP,
            http,
            "pd-eu-token",
            "add_incident_note",
            {"id": "P123", "note": {"content": "Investigating"}},
            settings={"region": "eu"},
        )
        with pytest.raises(ProviderError) as bad_region:
            await api_apps.run(
                PAGERDUTY_APP,
                http,
                "pd-secret-token",
                "list_incidents",
                {},
                settings={"region": "ap"},
            )
        assert bad_region.value.kind == "needs_reconnect"

        with pytest.raises(ProviderError) as extra_arg:
            await api_apps.run(
                PAGERDUTY_APP,
                http,
                "pd-secret-token",
                "get_incident",
                {"id": "P123", "unexpected": True},
                settings={"region": "us"},
            )
        assert extra_arg.value.kind == "failed"

    assert len(seen) == 2
    assert seen[0].url.host == "api.pagerduty.com"
    assert seen[0].headers["authorization"] == "Token token=pd-secret-token"
    assert seen[0].headers["accept"] == "application/vnd.pagerduty+json;version=2"
    assert seen[0].url.params.get_list("statuses[]") == ["triggered", "acknowledged"]
    assert "api_key" not in us_result
    assert "token" not in us_result["incidents"][0]

    assert seen[1].url == httpx.URL("https://api.eu.pagerduty.com/incidents/P123/notes")
    assert seen[1].headers["authorization"] == "Token token=pd-eu-token"
    assert json.loads(seen[1].content) == {"note": {"content": "Investigating"}}
    assert eu_result["note"]["id"] == "N1"


@pytest.mark.anyio
async def test_pagerduty_write_operations_send_valid_bodies() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/incidents/P123" and request.method == "PUT":
            return httpx.Response(200, json={"incident": {"id": "P123", "status": "acknowledged"}})
        if request.url.path == "/incidents" and request.method == "POST":
            return httpx.Response(201, json={"incident": {"id": "P999", "status": "triggered"}})
        if request.url.path == "/incidents/P123/snooze" and request.method == "POST":
            return httpx.Response(200, json={"incident": {"id": "P123", "status": "acknowledged"}})
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        updated = await api_apps.run(
            PAGERDUTY_APP,
            http,
            "pd-secret-token",
            "update_incident",
            {"id": "P123", "incident": {"type": "incident_reference", "status": "acknowledged"}},
            settings={"region": "us"},
        )
        created = await api_apps.run(
            PAGERDUTY_APP,
            http,
            "pd-secret-token",
            "create_incident",
            {
                "incident": {
                    "type": "incident",
                    "title": "Checkout outage",
                    "service": {"id": "PSVC1", "type": "service_reference"},
                    "urgency": "high",
                }
            },
            settings={"region": "us"},
        )
        snoozed = await api_apps.run(
            PAGERDUTY_APP,
            http,
            "pd-secret-token",
            "snooze_incident",
            {"id": "P123", "duration": 3600},
            settings={"region": "us"},
        )

    assert len(seen) == 3
    assert seen[0].method == "PUT" and seen[0].url.path == "/incidents/P123"
    assert updated["incident"]["status"] == "acknowledged"
    assert seen[1].method == "POST" and seen[1].url.path == "/incidents"
    assert created["incident"]["id"] == "P999"
    assert seen[2].method == "POST" and seen[2].url.path == "/incidents/P123/snooze"
    assert json.loads(seen[2].content) == {"duration": 3600}
    assert snoozed["incident"]["id"] == "P123"


@pytest.mark.anyio
async def test_pagerduty_key_check_resolves_account_and_refuses_bad_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("authorization") != "Token token=good-pd-key":
            return httpx.Response(401, json={"error": {"message": "Unauthorized"}})
        if request.url.path == "/users/me":
            return httpx.Response(
                200,
                json={"user": {"id": "PUSER42", "name": "On Call", "email": "oncall@acme.com"}},
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        account_us = await api_keys.check_key(PAGERDUTY_APP, http, "good-pd-key", {"region": "us"})
        account_eu = await api_keys.check_key(PAGERDUTY_APP, http, "good-pd-key", {"region": "eu"})
        with pytest.raises(KeyRefused):
            await api_keys.check_key(PAGERDUTY_APP, http, "bad-pd-key", {"region": "us"})

    assert account_us.key == "us:PUSER42"
    assert account_eu.key == "eu:PUSER42"
    assert account_us.name == "PUSER42"


def test_pagerduty_webhook_binding_storage_rotation_and_arming() -> None:
    binding = pagerduty_webhooks.Binding(
        routine_id="routine-pd-1",
        generation=1,
        secrets=(SECRET_ONE, SECRET_TWO),
    )
    pagerduty_webhooks.save(ROUTE, binding)

    stored_path = paths.credentials_dir() / f"pagerduty-event-{ROUTE}.json"
    assert stored_path.exists()
    assert (stored_path.stat().st_mode & 0o777) == 0o600
    assert pagerduty_webhooks.load(ROUTE) == binding
    assert pagerduty_webhooks.for_routine("routine-pd-1") == [(ROUTE, binding)]

    pagerduty_webhooks.arm("routine-pd-1")
    armed = pagerduty_webhooks.load(ROUTE)
    assert armed is not None and armed.armed == 1

    pagerduty_webhooks.remove_routine("routine-pd-1")
    assert pagerduty_webhooks.load(ROUTE) is None
    assert not stored_path.exists()

    with pytest.raises(ValueError):
        pagerduty_webhooks.save("not-a-hex-route", binding)
    with pytest.raises(ValueError):
        pagerduty_webhooks.save(ROUTE, pagerduty_webhooks.Binding("r1", 1, ("short",)))
    with pytest.raises(ValueError):
        pagerduty_webhooks.save(
            ROUTE,
            pagerduty_webhooks.Binding(
                "r1", 1, (SECRET_ONE, SECRET_TWO, "u" * 32, "v" * 32, "w" * 32)
            ),
        )


def test_pagerduty_v3_signature_verification_supports_multi_signature_rotation() -> None:
    body = b'{"event":{"id":"E1","event_type":"incident.triggered"}}'
    sig_one = _sign(SECRET_ONE, body)
    sig_two = _sign(SECRET_TWO, body)
    bad_sig = "v1=" + ("0" * 64)

    assert pagerduty_webhooks.verify_signature((SECRET_ONE,), sig_one, body) is True
    assert pagerduty_webhooks.verify_signature((SECRET_ONE,), sig_one.upper(), body) is True
    assert (
        pagerduty_webhooks.verify_signature((SECRET_ONE, SECRET_TWO), f"{bad_sig},{sig_two}", body)
        is True
    )
    assert (
        pagerduty_webhooks.verify_signature(
            (SECRET_ONE, SECRET_TWO), f"v2=ignored, {sig_one}", body
        )
        is True
    )
    assert pagerduty_webhooks.verify_signature((SECRET_ONE,), sig_two, body) is False
    assert pagerduty_webhooks.verify_signature((SECRET_ONE,), "", body) is False
    assert pagerduty_webhooks.verify_signature((SECRET_ONE,), "v1=not-hex", body) is False
    assert pagerduty_webhooks.verify_signature((), sig_one, body) is False


def test_pagerduty_parse_event_extracts_bounded_fields_and_filters_unsupported() -> None:
    payload = {
        "event": {
            "id": "01BWC8TEST",
            "event_type": "incident.triggered",
            "occurred_at": "2026-12-15T17:00:00.000Z",
            "data": {
                "id": "PINC99",
                "number": 42,
                "title": "X" * 700,
                "status": "triggered",
                "urgency": "high",
                "service": {"id": "PSVC1", "summary": "Checkout API"},
                "html_url": "https://acme.pagerduty.com/incidents/PINC99",
            },
        }
    }
    parsed = pagerduty_webhooks.parse_event(json.dumps(payload).encode())
    assert parsed is not None
    assert parsed.event_id == "01BWC8TEST"
    assert parsed.event_type == "incident.triggered"
    assert parsed.occurred_at == "2026-12-15T17:00:00.000Z"
    assert parsed.incident_id == "PINC99"
    assert parsed.incident_number == 42
    assert len(parsed.title) == 500
    assert parsed.status == "triggered"
    assert parsed.urgency == "high"
    assert parsed.service_name == "Checkout API"
    assert parsed.html_url == "https://acme.pagerduty.com/incidents/PINC99"

    js_url_payload = json.loads(json.dumps(payload))
    js_url_payload["event"]["data"]["html_url"] = "javascript:alert(1)"
    sanitized = pagerduty_webhooks.parse_event(json.dumps(js_url_payload).encode())
    assert sanitized is not None and sanitized.html_url == ""

    unsupported = {
        "event": {
            "id": "01BWC8OTHER",
            "event_type": "service.updated",
            "occurred_at": "2026-12-15T17:00:00.000Z",
            "data": {"id": "PSVC1"},
        }
    }
    assert pagerduty_webhooks.parse_event(json.dumps(unsupported).encode()) is None

    for event_type in pagerduty_webhooks.SUPPORTED_EVENTS:
        sample = json.loads(json.dumps(payload))
        sample["event"]["event_type"] = event_type
        event = pagerduty_webhooks.parse_event(json.dumps(sample).encode())
        assert event is not None and event.event_type == event_type

    nan_payload = (
        b'{"event": {"id": "E1", "event_type": "incident.triggered",'
        b' "data": {"id": "P1", "number": NaN}}}'
    )
    for bad_body in (
        b"not json",
        b'{"event": "wrong"}',
        b'{"event": {"id": "", "event_type": "incident.triggered", "data": {"id": "P1"}}}',
        b'{"event": {"id": "E1", "event_type": "incident.triggered", "data": {}}}',
        nan_payload,
    ):
        with pytest.raises(ValueError):
            pagerduty_webhooks.parse_event(bad_body)
