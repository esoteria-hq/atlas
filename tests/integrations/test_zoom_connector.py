"""Tests for the Zoom v2 REST API connector, catalogue, ID/UUID validation, and approval gates."""

import json
from typing import Any, cast

import httpx
import pytest
from jsonschema import Draft202012Validator

from atlas.apps_entry import ApiRoute, KeyCheck
from atlas.apps_workplace_connectors import WORKPLACE_CONNECTOR_APPS, ZOOM_APP
from atlas.integrations import api_apps, zoom_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.tools import connector_actions
from atlas.tools.app_rules import capped, how_it_runs

pytestmark = pytest.mark.anyio

TOKEN = "zoom_s2s_secret_token_abcdef123456"

EXPECTED_READS = (
    "get_current_user",
    "list_meetings",
    "get_meeting",
    "list_recordings",
    "get_meeting_summary",
    "list_past_participants",
)
EXPECTED_WRITES = (
    "create_meeting",
    "update_meeting",
)
EXPECTED_NEVER = ("delete_meeting",)


def _mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_zoom_app_metadata_catalogue_and_approval_gates() -> None:
    assert ZOOM_APP in WORKPLACE_CONNECTOR_APPS
    assert ZOOM_APP.id == "zoom"
    assert ZOOM_APP.name == "Zoom"
    assert ZOOM_APP.shelf == "mail_and_calendar"
    assert ZOOM_APP.connects_by == "key"
    assert ZOOM_APP.only_listed is True
    assert ZOOM_APP.key_help is not None
    assert ZOOM_APP.key_check == KeyCheck("get_current_user", account=("id",))

    assert isinstance(ZOOM_APP.route, ApiRoute)
    assert ZOOM_APP.route.base == "https://api.zoom.us/v2"
    assert ZOOM_APP.route.hosts == ("api.zoom.us",)
    assert ZOOM_APP.route.auth == "bearer"
    assert ZOOM_APP.route.response_bytes == 2 * 1024 * 1024
    assert {
        "access_token",
        "token",
        "authorization",
        "start_url",
        "password",
        "encrypted_password",
    }.issubset(set(ZOOM_APP.route.withheld))

    actions = api_apps.actions(ZOOM_APP)
    methods = api_apps.methods(ZOOM_APP)
    assert set(methods) == set(EXPECTED_READS) | set(EXPECTED_WRITES) | set(EXPECTED_NEVER)
    assert {action.id for action in actions} == (
        set(EXPECTED_READS) | set(EXPECTED_WRITES) | set(EXPECTED_NEVER)
    )
    assert set(ZOOM_APP.free) == set(EXPECTED_READS)
    assert set(ZOOM_APP.changes) == set(EXPECTED_WRITES)
    assert set(ZOOM_APP.seen_by_others) == set(EXPECTED_WRITES)
    assert set(ZOOM_APP.never) == set(EXPECTED_NEVER)

    for action_id in EXPECTED_READS:
        method = methods[action_id]
        assert method.reads is True, action_id
        assert method.http_method == "GET", action_id
        assert how_it_runs(ZOOM_APP, action_id) == "reads", action_id
        assert api_apps.has_input_schema(ZOOM_APP, action_id), action_id
        assert method.input_schema is not None
        assert method.input_schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(method.input_schema)

    for action_id in EXPECTED_WRITES:
        method = methods[action_id]
        assert method.reads is False, action_id
        assert how_it_runs(ZOOM_APP, action_id) == "changes", action_id
        row = connector_actions.app_action(ZOOM_APP, action_id, method.about)
        assert row is not None and row.effect == "sends", action_id
        assert api_apps.has_input_schema(ZOOM_APP, action_id), action_id
        assert method.input_schema is not None
        assert method.input_schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(method.input_schema)

    for action_id in EXPECTED_NEVER:
        assert how_it_runs(ZOOM_APP, action_id) == "never", action_id
        assert connector_actions.app_action(ZOOM_APP, action_id, methods[action_id].about) is None
    assert how_it_runs(ZOOM_APP, "delete_recording") == "never"

    for capped_op in ("list_meetings", "list_recordings", "list_past_participants"):
        schema = methods[capped_op].input_schema
        assert schema is not None
        assert capped(ZOOM_APP, capped_op, {"page_size": 300}, schema["properties"]) == {
            "page_size": 100
        }


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "   ",
        "0",
        "-123",
        "abc123",
        "../users/me",
        "84512345678/recordings",
        "84512345678?foo=1",
        "84512345678#frag",
        "1" * 21,
        "84512345678\r\nX-Inject: 1",
        True,
        None,
    ],
)
async def test_zoom_rejects_invalid_numeric_meeting_ids_before_network(bad_id: object) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await zoom_api.send(http, TOKEN, "get_meeting", {"meeting_id": bad_id})
        assert exc.value.kind == "failed"

        with pytest.raises(ProviderError) as update_exc:
            await zoom_api.send(
                http, TOKEN, "update_meeting", {"meeting_id": bad_id, "topic": "Sync"}
            )
        assert update_exc.value.kind == "failed"

    assert called is False


@pytest.mark.parametrize(
    "bad_ref",
    [
        "",
        "   ",
        ".",
        "..",
        "abc..def",
        "uuid/with/slash",
        "uuid\\backslash",
        "uuid?query=1",
        "uuid#frag",
        "uuid%2Fencoded",
        "uuid with space",
        "uuid\nheader",
        "0",
        "1" * 21,
        True,
    ],
)
async def test_zoom_rejects_unsafe_meeting_uuids_before_network(bad_ref: object) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await zoom_api.send(http, TOKEN, "get_meeting_summary", {"meeting_id": bad_ref})
        assert exc.value.kind == "failed"

        with pytest.raises(ProviderError) as part_exc:
            await zoom_api.send(http, TOKEN, "list_past_participants", {"meeting_id": bad_ref})
        assert part_exc.value.kind == "failed"

    assert called is False


async def test_zoom_read_operations_and_safe_uuid_encoding() -> None:
    seen: list[httpx.Request] = []
    safe_uuid = "AbC123+XyZ=="
    routes: dict[str, dict[str, Any]] = {
        "/v2/users/me": {
            "id": "usr_42",
            "first_name": "Grace",
            "last_name": "Hopper",
            "email": "grace@example.com",
        },
        "/v2/users/me/meetings": {"meetings": [{"id": 84512345678, "topic": "Weekly Sync"}]},
        "/v2/meetings/84512345678": {"id": 84512345678, "topic": "Weekly Sync"},
        "/v2/users/me/recordings": {"meetings": [{"id": 84512345678, "recording_count": 2}]},
        "/v2/meetings/AbC123%2BXyZ%3D%3D/meeting_summary": {"summary_title": "Weekly Sync Summary"},
        "/v2/past_meetings/84512345678/participants": {
            "participants": [{"name": "Grace Hopper", "duration": 1800}]
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        payload = routes.get(request.url.raw_path.decode("ascii").split("?", 1)[0])
        if payload is None:
            raise AssertionError(f"Unexpected {request.method} {request.url}")
        return httpx.Response(200, json=payload)

    async with _mock_client(handler) as http:
        assert (await zoom_api.send(http, TOKEN, "get_current_user", {})).json()["id"] == "usr_42"
        assert (
            await zoom_api.send(http, TOKEN, "list_meetings", {"type": "upcoming", "page_size": 30})
        ).json()["meetings"][0]["id"] == 84512345678
        assert (
            await zoom_api.send(http, TOKEN, "get_meeting", {"meeting_id": 84512345678})
        ).json()["topic"] == "Weekly Sync"
        assert (
            await zoom_api.send(
                http, TOKEN, "list_recordings", {"from": "2026-04-01", "page_size": 25}
            )
        ).json()["meetings"][0]["recording_count"] == 2
        assert (
            await zoom_api.send(http, TOKEN, "get_meeting_summary", {"meeting_id": safe_uuid})
        ).json()["summary_title"] == "Weekly Sync Summary"
        assert (
            await zoom_api.send(
                http,
                TOKEN,
                "list_past_participants",
                {"meeting_id": "84512345678", "page_size": 50},
            )
        ).json()["participants"][0]["name"] == "Grace Hopper"

    assert len(seen) == 6
    for req in seen:
        assert req.url.scheme == "https"
        assert req.url.host == "api.zoom.us"
        assert req.headers["authorization"] == f"Bearer {TOKEN}"


async def test_zoom_write_operations_send_expected_methods_and_payloads() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "POST" and request.url.path == "/v2/users/me/meetings":
            body = json.loads(request.content.decode("utf-8"))
            assert body == {
                "topic": "Architecture Review",
                "type": 2,
                "duration": 45,
                "settings": {"waiting_room": True, "auto_recording": "cloud"},
            }
            return httpx.Response(201, json={"id": 91234567890, "topic": "Architecture Review"})
        if request.method == "PATCH" and request.url.path == "/v2/meetings/91234567890":
            body = json.loads(request.content.decode("utf-8"))
            assert body == {"topic": "Updated Review", "duration": 60}
            return httpx.Response(204)
        raise AssertionError(f"Unexpected {request.method} {request.url}")

    async with _mock_client(handler) as http:
        created = await zoom_api.send(
            http,
            TOKEN,
            "create_meeting",
            {
                "topic": "Architecture Review",
                "type": 2,
                "duration": 45,
                "settings": {"waiting_room": True, "auto_recording": "cloud"},
            },
        )
        assert created.json()["id"] == 91234567890

        updated = await zoom_api.send(
            http,
            TOKEN,
            "update_meeting",
            {"meeting_id": 91234567890, "topic": "Updated Review", "duration": 60},
        )
        assert updated.status_code == 204

    assert [req.method for req in seen] == ["POST", "PATCH"]


async def test_zoom_rejects_deleted_and_unknown_actions_before_network() -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        for disallowed in ("delete_meeting", "delete_recording"):
            with pytest.raises(ProviderError) as exc:
                await zoom_api.send(http, TOKEN, disallowed, {"meeting_id": "84512345678"})
            assert exc.value.kind == "not_allowed"
    assert called is False


async def test_zoom_check_key_succeeds_and_refuses_bad_token() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL("https://api.zoom.us/v2/users/me")
        return httpx.Response(
            200,
            json={
                "id": "usr_42",
                "first_name": "Grace",
                "last_name": "Hopper",
                "email": "grace@example.com",
            },
        )

    async with _mock_client(ok_handler) as http:
        account = await zoom_api.check_key(ZOOM_APP, http, TOKEN, {})
    assert account == KeyAccount(key="usr_42", name="Grace Hopper", address="grace@example.com")

    def bad_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"code": 124, "message": f"Invalid token {TOKEN}"})

    async with _mock_client(bad_handler) as http:
        with pytest.raises(KeyRefused) as refused:
            await zoom_api.check_key(ZOOM_APP, http, TOKEN, {})
    assert TOKEN not in str(refused.value)


@pytest.mark.parametrize(
    ("status", "expected_kind"),
    [
        (401, "token_refused"),
        (403, "not_allowed"),
        (404, "not_found"),
        (429, "rate_limited"),
    ],
)
async def test_zoom_error_mapping_and_token_redaction(status: int, expected_kind: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        headers = {"Retry-After": "9"} if status == 429 else {}
        return httpx.Response(
            status,
            headers=headers,
            json={"code": status, "message": f"Zoom refused token {TOKEN}"},
        )

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await zoom_api.send(http, TOKEN, "get_current_user", {})

    assert exc.value.kind == expected_kind
    assert exc.value.status == status
    assert TOKEN not in str(exc.value)
    assert TOKEN not in exc.value.said
    if status == 429:
        assert exc.value.retry_after == 9.0


async def test_zoom_response_exceeding_2mb_is_rejected() -> None:
    oversized = b'{"meetings":"' + (b"x" * (2 * 1024 * 1024 + 64)) + b'"}'

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=oversized, headers={"content-type": "application/json"})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError, match="byte limit"):
            await zoom_api.send(http, TOKEN, "list_meetings", {})
