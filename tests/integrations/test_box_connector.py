"""Tests for the Box v2.0 REST API connector, catalogue, ID validation, and approval gates."""

import json
from typing import Any, cast

import httpx
import pytest
from jsonschema import Draft202012Validator

from atlas.apps_entry import ApiRoute, KeyCheck
from atlas.apps_workplace_connectors import BOX_APP, WORKPLACE_CONNECTOR_APPS
from atlas.integrations import api_apps, box_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.tools import connector_actions
from atlas.tools.app_rules import capped, how_it_runs

pytestmark = pytest.mark.anyio

TOKEN = "box_dev_secret_token_9876543210"

EXPECTED_READS = (
    "get_current_user",
    "list_folder_items",
    "get_file",
    "get_folder",
    "search_content",
    "list_file_comments",
)
EXPECTED_WRITES = (
    "create_folder",
    "create_comment",
    "create_shared_link",
)


def _mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_box_app_metadata_catalogue_and_approval_gates() -> None:
    assert BOX_APP in WORKPLACE_CONNECTOR_APPS
    assert BOX_APP.id == "box"
    assert BOX_APP.name == "Box"
    assert BOX_APP.shelf == "docs"
    assert BOX_APP.connects_by == "key"
    assert BOX_APP.only_listed is True
    assert BOX_APP.key_help is not None
    assert BOX_APP.key_check == KeyCheck("get_current_user", account=("id",))

    assert isinstance(BOX_APP.route, ApiRoute)
    assert BOX_APP.route.base == "https://api.box.com/2.0"
    assert BOX_APP.route.hosts == ("api.box.com",)
    assert BOX_APP.route.auth == "bearer"
    assert BOX_APP.route.response_bytes == 2 * 1024 * 1024
    assert {"access_token", "token", "authorization"}.issubset(set(BOX_APP.route.withheld))

    actions = api_apps.actions(BOX_APP)
    methods = api_apps.methods(BOX_APP)
    assert set(methods) == set(EXPECTED_READS) | set(EXPECTED_WRITES)
    assert {action.id for action in actions} == set(EXPECTED_READS) | set(EXPECTED_WRITES)
    assert set(BOX_APP.free) == set(EXPECTED_READS)
    assert set(BOX_APP.changes) == set(EXPECTED_WRITES)
    assert set(BOX_APP.seen_by_others) == set(EXPECTED_WRITES)

    for action_id in EXPECTED_READS:
        method = methods[action_id]
        assert method.reads is True, action_id
        assert method.http_method == "GET", action_id
        assert how_it_runs(BOX_APP, action_id) == "reads", action_id
        assert api_apps.has_input_schema(BOX_APP, action_id), action_id
        assert method.input_schema is not None
        assert method.input_schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(method.input_schema)

    for action_id in EXPECTED_WRITES:
        method = methods[action_id]
        assert method.reads is False, action_id
        assert method.http_method != "DELETE", action_id
        assert how_it_runs(BOX_APP, action_id) == "changes", action_id
        row = connector_actions.app_action(BOX_APP, action_id, method.about)
        assert row is not None and row.effect == "sends", action_id
        assert api_apps.has_input_schema(BOX_APP, action_id), action_id
        assert method.input_schema is not None
        assert method.input_schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(method.input_schema)

    assert how_it_runs(BOX_APP, "delete_file") == "never"

    for capped_op in ("list_folder_items", "search_content", "list_file_comments"):
        schema = methods[capped_op].input_schema
        assert schema is not None
        assert capped(BOX_APP, capped_op, {"limit": 500}, schema["properties"]) == {"limit": 100}


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "   ",
        "../users/me",
        "12345/items",
        "12345?fields=id",
        "12345#frag",
        "-42",
        "abc123",
        "1" * 21,
        "123\r\nX-Inject: 1",
        True,
        None,
    ],
)
async def test_box_rejects_invalid_ids_before_network(bad_id: object) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await box_api.send(http, TOKEN, "get_file", {"file_id": bad_id})
        assert exc.value.kind == "failed"

        with pytest.raises(ProviderError) as folder_exc:
            await box_api.send(http, TOKEN, "get_folder", {"folder_id": bad_id})
        assert folder_exc.value.kind == "failed"

    assert called is False


async def test_box_file_id_rejects_zero_while_folder_allows_root_zero() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "0", "entries": []})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError):
            await box_api.send(http, TOKEN, "get_file", {"file_id": "0"})
        resp = await box_api.send(http, TOKEN, "list_folder_items", {"folder_id": "0"})
        assert resp.status_code == 200

    assert len(seen) == 1
    assert seen[0].url.path == "/2.0/folders/0/items"


async def test_box_read_operations_route_with_bearer_header() -> None:
    seen: list[httpx.Request] = []
    routes: dict[str, dict[str, Any]] = {
        "/2.0/users/me": {"id": "111222", "name": "Ada Lovelace", "login": "ada@example.com"},
        "/2.0/folders/0/items": {"entries": [{"type": "file", "id": "555"}], "total_count": 1},
        "/2.0/files/555": {"type": "file", "id": "555", "name": "Plan.pdf"},
        "/2.0/folders/777": {"type": "folder", "id": "777", "name": "Q4 Docs"},
        "/2.0/search": {"entries": [{"type": "file", "id": "555"}], "total_count": 1},
        "/2.0/files/555/comments": {"entries": [{"id": "901", "message": "Looks good"}]},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        payload = routes.get(request.url.path)
        if payload is None:
            raise AssertionError(f"Unexpected {request.method} {request.url}")
        return httpx.Response(200, json=payload)

    async with _mock_client(handler) as http:
        assert (await box_api.send(http, TOKEN, "get_current_user", {})).json()["id"] == "111222"
        assert (
            await box_api.send(
                http, TOKEN, "list_folder_items", {"folder_id": "0", "limit": 50, "sort": "name"}
            )
        ).json()["entries"][0]["id"] == "555"
        assert (await box_api.send(http, TOKEN, "get_file", {"file_id": 555})).json()[
            "name"
        ] == "Plan.pdf"
        assert (await box_api.send(http, TOKEN, "get_folder", {"folder_id": "777"})).json()[
            "name"
        ] == "Q4 Docs"
        assert (
            await box_api.send(
                http,
                TOKEN,
                "search_content",
                {"query": "roadmap", "type": "file", "ancestor_folder_ids": "0,777", "limit": 20},
            )
        ).json()["total_count"] == 1
        assert (
            await box_api.send(http, TOKEN, "list_file_comments", {"file_id": "555", "limit": 10})
        ).json()["entries"][0]["id"] == "901"

    assert len(seen) == 6
    for req in seen:
        assert req.url.scheme == "https"
        assert req.url.host == "api.box.com"
        assert req.headers["authorization"] == f"Bearer {TOKEN}"


async def test_box_write_operations_send_expected_methods_and_payloads() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = json.loads(request.content.decode("utf-8"))
        if request.method == "POST" and request.url.path == "/2.0/folders":
            assert body == {"name": "Design Reviews", "parent": {"id": "777"}}
            return httpx.Response(201, json={"type": "folder", "id": "888", "name": body["name"]})
        if request.method == "POST" and request.url.path == "/2.0/comments":
            assert body == {"item": {"type": "file", "id": "555"}, "message": "Ship it"}
            return httpx.Response(201, json={"type": "comment", "id": "902"})
        if request.method == "PUT" and request.url.path == "/2.0/files/555":
            assert request.url.params["fields"] == "shared_link"
            assert body == {
                "shared_link": {
                    "access": "company",
                    "permissions": {"can_download": False, "can_preview": True},
                }
            }
            return httpx.Response(
                200,
                json={"id": "555", "shared_link": {"url": "https://app.box.com/s/abc123"}},
            )
        raise AssertionError(f"Unexpected {request.method} {request.url}")

    async with _mock_client(handler) as http:
        folder = await box_api.send(
            http, TOKEN, "create_folder", {"name": "Design Reviews", "parent_id": "777"}
        )
        assert folder.json()["id"] == "888"

        comment = await box_api.send(
            http, TOKEN, "create_comment", {"file_id": "555", "message": "Ship it"}
        )
        assert comment.json()["id"] == "902"

        link = await box_api.send(
            http,
            TOKEN,
            "create_shared_link",
            {
                "item_id": "555",
                "item_type": "file",
                "access": "company",
                "permissions": {"can_download": False, "can_preview": True},
            },
        )
        assert link.json()["shared_link"]["url"] == "https://app.box.com/s/abc123"

    assert [req.method for req in seen] == ["POST", "POST", "PUT"]


async def test_box_rejects_unknown_action_before_network() -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await box_api.send(http, TOKEN, "delete_file", {"file_id": "555"})
    assert exc.value.kind == "not_allowed"
    assert called is False


async def test_box_check_key_succeeds_and_refuses_bad_token() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL("https://api.box.com/2.0/users/me")
        return httpx.Response(
            200,
            json={"id": "111222", "name": "Ada Lovelace", "login": "ada@example.com"},
        )

    async with _mock_client(ok_handler) as http:
        account = await box_api.check_key(BOX_APP, http, TOKEN, {})
    assert account == KeyAccount(key="111222", name="Ada Lovelace", address="ada@example.com")

    def bad_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": f"Invalid token {TOKEN}"})

    async with _mock_client(bad_handler) as http:
        with pytest.raises(KeyRefused) as refused:
            await box_api.check_key(BOX_APP, http, TOKEN, {})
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
async def test_box_error_mapping_and_token_redaction(status: int, expected_kind: str) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        headers = {"Retry-After": "15"} if status == 429 else {}
        return httpx.Response(
            status,
            headers=headers,
            json={"type": "error", "status": status, "message": f"Box refused token {TOKEN}"},
        )

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await box_api.send(http, TOKEN, "get_current_user", {})

    assert exc.value.kind == expected_kind
    assert exc.value.status == status
    assert TOKEN not in str(exc.value)
    assert TOKEN not in exc.value.said
    if status == 429:
        assert exc.value.retry_after == 15.0


async def test_box_response_exceeding_2mb_is_rejected() -> None:
    oversized = b'{"entries":"' + (b"x" * (2 * 1024 * 1024 + 64)) + b'"}'

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=oversized, headers={"content-type": "application/json"})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError, match="byte limit"):
            await box_api.send(http, TOKEN, "list_folder_items", {"folder_id": "0"})
