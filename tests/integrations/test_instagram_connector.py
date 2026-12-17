"""Tests for the Instagram Graph API connector, catalogue, validation, gates, and skill."""

import json
from typing import Any, cast

import httpx
import pytest
from jsonschema import Draft202012Validator

from atlas.apps_commerce_social_connectors import COMMERCE_SOCIAL_CONNECTOR_APPS, INSTAGRAM_APP
from atlas.apps_entry import ApiRoute, KeyCheck
from atlas.integrations import api_apps, instagram_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.skills import catalog
from atlas.tools import connector_actions
from atlas.tools.app_rules import capped, how_it_runs

pytestmark = pytest.mark.anyio

IG_TOKEN = "IGAA_test_instagram_secret_token_77777"
IG_ACCOUNT_ID = "17841405309211844"
SETTINGS = {"ig_account_id": IG_ACCOUNT_ID}

EXPECTED_READS = (
    "get_account",
    "list_media",
    "get_media",
    "get_media_insights",
    "list_comments",
    "list_stories",
)
EXPECTED_WRITES = (
    "publish_media",
    "reply_to_comment",
)


def _mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_instagram_app_metadata_catalogue_and_approval_gates() -> None:
    assert INSTAGRAM_APP in COMMERCE_SOCIAL_CONNECTOR_APPS
    assert INSTAGRAM_APP.id == "instagram"
    assert INSTAGRAM_APP.name == "Instagram"
    assert INSTAGRAM_APP.shelf == "outreach"
    assert INSTAGRAM_APP.connects_by == "key"
    assert INSTAGRAM_APP.only_listed is True
    assert INSTAGRAM_APP.key_help is not None
    assert INSTAGRAM_APP.key_check == KeyCheck("get_account", account=("id",))

    assert isinstance(INSTAGRAM_APP.route, ApiRoute)
    assert INSTAGRAM_APP.route.base == "https://graph.facebook.com/v21.0"
    assert INSTAGRAM_APP.route.hosts == ("graph.facebook.com",)
    assert INSTAGRAM_APP.route.auth == "bearer"
    assert INSTAGRAM_APP.route.response_bytes == 2 * 1024 * 1024
    assert set(INSTAGRAM_APP.route.withheld) >= {"access_token", "token", "appsecret_proof"}

    settings_by_id = {s.id: s for s in INSTAGRAM_APP.settings}
    assert set(settings_by_id) == {"ig_account_id"}
    ig_setting = settings_by_id["ig_account_id"]
    assert ig_setting.label == "Instagram Business Account ID"
    assert ig_setting.asked == "with_key"
    assert ig_setting.identity is True
    assert ig_setting.secret is False

    actions = api_apps.actions(INSTAGRAM_APP)
    methods = api_apps.methods(INSTAGRAM_APP)
    assert set(methods) == set(EXPECTED_READS) | set(EXPECTED_WRITES)
    assert {action.id for action in actions} == set(EXPECTED_READS) | set(EXPECTED_WRITES)
    assert set(INSTAGRAM_APP.free) == set(EXPECTED_READS)
    assert set(INSTAGRAM_APP.changes) == set(EXPECTED_WRITES)
    assert set(INSTAGRAM_APP.seen_by_others) == set(EXPECTED_WRITES)

    for action_id in EXPECTED_READS:
        method = methods[action_id]
        assert method.reads is True, action_id
        assert method.http_method != "DELETE", action_id
        assert how_it_runs(INSTAGRAM_APP, action_id) == "reads", action_id
        assert api_apps.has_input_schema(INSTAGRAM_APP, action_id), action_id
        assert method.input_schema is not None
        assert method.input_schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(method.input_schema)

    for action_id in EXPECTED_WRITES:
        method = methods[action_id]
        assert method.reads is False, action_id
        assert method.http_method != "DELETE", action_id
        assert how_it_runs(INSTAGRAM_APP, action_id) == "changes", action_id
        row = connector_actions.app_action(INSTAGRAM_APP, action_id, method.about)
        assert row is not None and row.effect == "sends", action_id
        assert api_apps.has_input_schema(INSTAGRAM_APP, action_id), action_id
        assert method.input_schema is not None
        assert method.input_schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(method.input_schema)

    assert how_it_runs(INSTAGRAM_APP, "delete_comment") == "never"

    for capped_action in ("list_media", "list_comments", "list_stories"):
        schema = methods[capped_action].input_schema
        assert schema is not None
        assert capped(INSTAGRAM_APP, capped_action, {"limit": 500}, schema["properties"]) == {
            "limit": 100
        }


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("17841405309211844", "17841405309211844"),
        ("  12345  ", "12345"),
    ],
)
def test_validate_ig_account_id_accepts_numeric_ids(raw: str, expected: str) -> None:
    assert instagram_api.validate_ig_account_id(raw) == expected


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "   ",
        "0",
        "act_12345",
        "acme_official",
        "../17841405309211844",
        "17841405309211844/media",
        "https://evil.com/17841405309211844",
        "17841405309211844?access_token=x",
        "17841405309211844\r\nX-Inject: 1",
    ],
)
async def test_ssrf_invalid_ig_account_id_rejected_before_network(bad_id: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"id": "1"})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await instagram_api.send(http, IG_TOKEN, "get_account", {}, {"ig_account_id": bad_id})
        assert exc.value.kind == "needs_reconnect"

        with pytest.raises(KeyRefused):
            await instagram_api.check_key(INSTAGRAM_APP, http, IG_TOKEN, {"ig_account_id": bad_id})

    assert called is False


async def test_instagram_reads_writes_and_check_key() -> None:
    seen: list[httpx.Request] = []
    routes: dict[tuple[str, str], dict[str, Any]] = {
        ("GET", f"/v21.0/{IG_ACCOUNT_ID}"): {
            "id": IG_ACCOUNT_ID,
            "username": "acme_brand",
            "followers_count": 4200,
        },
        ("GET", f"/v21.0/{IG_ACCOUNT_ID}/media"): {
            "data": [{"id": "18001", "media_type": "IMAGE"}]
        },
        ("GET", "/v21.0/18001"): {"id": "18001", "caption": "Launch day"},
        ("GET", "/v21.0/18001/insights"): {
            "data": [{"name": "impressions", "values": [{"value": 1500}]}]
        },
        ("GET", "/v21.0/18001/comments"): {"data": [{"id": "19001", "text": "Love this!"}]},
        ("GET", f"/v21.0/{IG_ACCOUNT_ID}/stories"): {
            "data": [{"id": "20001", "media_type": "VIDEO"}]
        },
        ("POST", f"/v21.0/{IG_ACCOUNT_ID}/media"): {"id": "30001"},
        ("POST", f"/v21.0/{IG_ACCOUNT_ID}/media_publish"): {"id": "30002"},
        ("POST", "/v21.0/19001/replies"): {"id": "19002"},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        payload = routes.get((request.method, request.url.path))
        if payload is None:
            raise AssertionError(f"Unexpected {request.method} {request.url}")
        return httpx.Response(200, json=payload)

    async with _mock_client(handler) as http:
        account = await instagram_api.check_key(INSTAGRAM_APP, http, IG_TOKEN, SETTINGS)
        assert account == KeyAccount(key=IG_ACCOUNT_ID, name="@acme_brand")

        assert (
            await instagram_api.send(http, IG_TOKEN, "list_media", {"limit": 25}, SETTINGS)
        ).json()["data"][0]["id"] == "18001"
        assert (
            await instagram_api.send(http, IG_TOKEN, "get_media", {"media_id": "18001"}, SETTINGS)
        ).json()["caption"] == "Launch day"
        assert (
            await instagram_api.send(
                http,
                IG_TOKEN,
                "get_media_insights",
                {"media_id": 18001, "metric": "impressions,reach"},
                SETTINGS,
            )
        ).json()["data"][0]["name"] == "impressions"
        assert (
            await instagram_api.send(
                http, IG_TOKEN, "list_comments", {"media_id": "18001", "limit": 20}, SETTINGS
            )
        ).json()["data"][0]["id"] == "19001"
        assert (
            await instagram_api.send(http, IG_TOKEN, "list_stories", {"limit": 10}, SETTINGS)
        ).json()["data"][0]["id"] == "20001"

        # Publish via existing creation_id (single POST)
        pub_direct = await instagram_api.send(
            http, IG_TOKEN, "publish_media", {"creation_id": "30001"}, SETTINGS
        )
        assert pub_direct.json()["id"] == "30002"

        # Publish via image_url + caption (container create + publish)
        pub_full = await instagram_api.send(
            http,
            IG_TOKEN,
            "publish_media",
            {
                "image_url": "https://cdn.acme.example/photo.jpg",
                "caption": "New release!\nAvailable now.",
            },
            SETTINGS,
        )
        assert pub_full.json()["id"] == "30002"

        reply_resp = await instagram_api.send(
            http,
            IG_TOKEN,
            "reply_to_comment",
            {"comment_id": "19001", "message": "Thank you!"},
            SETTINGS,
        )
        assert reply_resp.json()["id"] == "19002"

    for req in seen:
        assert req.url.scheme == "https"
        assert req.url.host == "graph.facebook.com"
        assert req.headers["authorization"] == f"Bearer {IG_TOKEN}"
        assert "access_token" not in str(req.url)

    assert json.loads(seen[-4].content.decode()) == {"creation_id": "30001"}
    assert json.loads(seen[-3].content.decode()) == {
        "image_url": "https://cdn.acme.example/photo.jpg",
        "caption": "New release!\nAvailable now.",
    }
    assert json.loads(seen[-2].content.decode()) == {"creation_id": "30001"}
    assert json.loads(seen[-1].content.decode()) == {"message": "Thank you!"}


@pytest.mark.parametrize(
    ("action", "arguments"),
    [
        ("get_media", {"media_id": "../me"}),
        ("get_media_insights", {"media_id": "18001/insights", "metric": "impressions"}),
        ("get_media_insights", {"media_id": "18001", "metric": "impressions&access_token=1"}),
        ("list_comments", {"media_id": "abc"}),
        ("publish_media", {}),
        ("publish_media", {"image_url": "http://insecure.example/img.jpg"}),
        ("publish_media", {"creation_id": "../123"}),
        ("reply_to_comment", {"comment_id": "../19001", "message": "Hi"}),
        ("reply_to_comment", {"comment_id": "19001", "message": ""}),
    ],
)
async def test_instagram_rejects_traversal_and_invalid_inputs_before_network(
    action: str, arguments: dict[str, Any]
) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await instagram_api.send(http, IG_TOKEN, action, arguments, SETTINGS)
        assert exc.value.kind == "failed"

        with pytest.raises(ProviderError) as unknown:
            await instagram_api.send(http, IG_TOKEN, "delete_comment", {}, SETTINGS)
        assert unknown.value.kind == "not_allowed"

    assert called is False


@pytest.mark.parametrize(
    ("status", "body", "expected_kind"),
    [
        (401, {"error": {"message": f"Invalid {IG_TOKEN}", "code": 190}}, "token_refused"),
        (400, {"error": {"message": f"Expired {IG_TOKEN}", "code": 190}}, "token_refused"),
        (403, {"error": {"message": "Permission denied", "code": 200}}, "not_allowed"),
        (404, {"error": {"message": "Not found"}}, "not_found"),
        (
            400,
            {"error": {"message": "Missing object", "code": 100, "error_subcode": 33}},
            "not_found",
        ),
        (429, {"error": {"message": "Too many calls", "code": 17}}, "rate_limited"),
        (400, {"error": {"message": "App limit reached", "code": 4}}, "rate_limited"),
    ],
)
async def test_instagram_error_mapping_and_token_redaction(
    status: int, body: dict[str, Any], expected_kind: str
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)

    async with _mock_client(handler) as http:
        with pytest.raises(ProviderError) as exc:
            await instagram_api.send(http, IG_TOKEN, "get_account", {}, SETTINGS)
    assert exc.value.kind == expected_kind
    assert IG_TOKEN not in str(exc.value)
    assert IG_TOKEN not in exc.value.said


async def test_instagram_check_key_refuses_bad_token_and_enforces_2mb_and_no_redirects() -> None:
    def bad_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401, json={"error": {"message": f"Bad token {IG_TOKEN}", "code": 190}}
        )

    async with _mock_client(bad_handler) as http:
        with pytest.raises(KeyRefused) as refused:
            await instagram_api.check_key(INSTAGRAM_APP, http, IG_TOKEN, SETTINGS)
    assert IG_TOKEN not in str(refused.value)

    oversized = b'{"data":"' + (b"x" * (2 * 1024 * 1024 + 64)) + b'"}'

    def big_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=oversized, headers={"content-type": "application/json"})

    async with _mock_client(big_handler) as http:
        with pytest.raises(ProviderError, match="byte limit"):
            await instagram_api.send(http, IG_TOKEN, "list_media", {}, SETTINGS)

    def redirect_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})

    async with _mock_client(redirect_handler) as http:
        with pytest.raises(ProviderError, match="redirected"):
            await instagram_api.send(http, IG_TOKEN, "get_account", {}, SETTINGS)


def test_using_instagram_skill_loads_cleanly() -> None:
    skills = {s.name: s for s in catalog.catalog() if s.origin == "bundled"}
    assert "using-instagram" in skills
    skill = skills["using-instagram"]
    assert skill.problem is None
    assert skill.requires_tools == ("SearchAppActions", "RunAppAction")
    body = catalog.read_member(skill.directory, "SKILL.md").decode()
    workflows = catalog.read_member(skill.directory, "references/workflows.md").decode()
    assert 'app="instagram"' in body
    assert "publish_media" in body and "reply_to_comment" in workflows
