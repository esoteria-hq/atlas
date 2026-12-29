"""Tests for the Instagram Graph API connector, catalogue, validation, gates, and skill."""

import json
from typing import Any

import httpx
import pytest

from atlas.apps_commerce_social_connectors import INSTAGRAM_APP
from atlas.integrations import instagram_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused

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
