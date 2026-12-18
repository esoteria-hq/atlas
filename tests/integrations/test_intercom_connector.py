"""Tests for the live Intercom REST API connector, catalogue, regional routing, and gating."""

import json
from typing import Any

import httpx
import pytest

from atlas.apps_entry import ApiRoute, KeyCheck
from atlas.integrations import api_apps, api_keys
from atlas.integrations.errors import ProviderError
from atlas.integrations.intercom_api import INTERCOM_APP
from atlas.integrations.keys import KeyRefused
from atlas.skills import catalog
from atlas.tools import connector_actions
from atlas.tools.app_rules import capped, how_it_runs

type Json = dict[str, Any]

EXPECTED_READS = (
    "get_me",
    "list_conversations",
    "get_conversation",
    "search_conversations",
    "search_contacts",
    "get_contact",
    "list_companies",
    "list_articles",
    "get_article",
    "list_admins",
)
EXPECTED_WRITES = (
    "reply_conversation",
    "create_note",
    "create_article",
)
EXPECTED_SEEN_BY_OTHERS = ("reply_conversation", "create_article")


def test_intercom_app_contract_and_catalogue_schemas() -> None:
    assert INTERCOM_APP.id == "intercom"
    assert INTERCOM_APP.name == "Intercom"
    assert INTERCOM_APP.shelf == "crm"
    assert INTERCOM_APP.connects_by == "key"
    assert INTERCOM_APP.switched_off is None
    assert INTERCOM_APP.only_listed is True
    assert INTERCOM_APP.key_help is not None
    assert INTERCOM_APP.key_check == KeyCheck("get_me", account=("app.id_code", "id"))

    route = INTERCOM_APP.route
    assert isinstance(route, ApiRoute)
    assert route.base == "https://api.intercom.io"
    assert route.hosts == ("api.intercom.io", "api.eu.intercom.io", "api.au.intercom.io")
    assert route.region_bases == {
        "us": "https://api.intercom.io",
        "eu": "https://api.eu.intercom.io",
        "au": "https://api.au.intercom.io",
    }
    assert route.auth == "bearer"
    assert route.headers == {"Intercom-Version": "2.11", "Accept": "application/json"}
    assert route.response_bytes == 2 * 1024 * 1024
    assert route.withheld == ("access_token", "token")

    assert len(INTERCOM_APP.settings) == 1
    region_setting = INTERCOM_APP.settings[0]
    assert region_setting.id == "region"
    assert region_setting.kind == "choice"
    assert region_setting.asked == "with_key"
    assert region_setting.default == "us"
    assert region_setting.identity is True
    assert [choice[0] for choice in region_setting.choices] == ["us", "eu", "au"]

    actions = api_apps.actions(INTERCOM_APP)
    action_ids = [action.id for action in actions]
    assert len(action_ids) == 13
    assert set(action_ids) == set(EXPECTED_READS) | set(EXPECTED_WRITES)

    methods = api_apps.methods(INTERCOM_APP)
    for action in actions:
        assert api_apps.has_input_schema(INTERCOM_APP, action.id) is True
        assert action.input_schema.get("type") == "object"
        assert action.input_schema.get("additionalProperties") is False
        method = methods[action.id]
        assert method.http_method != "DELETE"
        if action.id in EXPECTED_READS:
            assert method.reads is True
        else:
            assert method.reads is False


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("region", "expected_host"),
    [
        ("us", "api.intercom.io"),
        ("eu", "api.eu.intercom.io"),
        ("au", "api.au.intercom.io"),
    ],
)
async def test_intercom_routes_to_selected_region_with_bearer_and_version_headers(
    region: str, expected_host: str
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "type": "conversation.list",
                "conversations": [{"id": "conv_1", "state": "open"}],
                "access_token": "leaked-secret",
                "nested": {"token": "nested-secret", "keep": "ok"},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        answer = await api_apps.run(
            INTERCOM_APP,
            http,
            "intercom-pat-secret",
            "list_conversations",
            {"per_page": 25, "display_as": "plaintext"},
            settings={"region": region},
        )

    assert len(seen) == 1
    req = seen[0]
    assert req.method == "GET"
    assert req.url.host == expected_host
    assert req.url.path == "/conversations"
    assert req.url.params["per_page"] == "25"
    assert req.url.params["display_as"] == "plaintext"
    assert req.headers["authorization"] == "Bearer intercom-pat-secret"
    assert req.headers["intercom-version"] == "2.11"
    assert req.headers["accept"] == "application/json"
    assert "access_token" not in answer
    assert "token" not in answer["nested"]
    assert answer["nested"]["keep"] == "ok"


@pytest.mark.anyio
@pytest.mark.parametrize("bad_settings", [{}, {"region": ""}, {"region": "ap"}])
async def test_intercom_rejects_unknown_or_missing_region_without_sending(
    bad_settings: dict[str, str],
) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as exc:
            await api_apps.run(
                INTERCOM_APP,
                http,
                "intercom-pat-secret",
                "get_me",
                {},
                settings=bad_settings,
            )

    assert exc.value.kind == "needs_reconnect"
    assert called is False


@pytest.mark.anyio
async def test_intercom_post_search_and_write_payloads() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True, "path": request.url.path})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        await api_apps.run(
            INTERCOM_APP,
            http,
            "pat-123",
            "search_conversations",
            {
                "query": {"field": "state", "operator": "=", "value": "open"},
                "pagination": {"per_page": 10},
            },
            settings={"region": "us"},
        )
        await api_apps.run(
            INTERCOM_APP,
            http,
            "pat-123",
            "search_contacts",
            {"query": {"field": "email", "operator": "=", "value": "ada@example.com"}},
            settings={"region": "eu"},
        )
        await api_apps.run(
            INTERCOM_APP,
            http,
            "pat-123",
            "reply_conversation",
            {
                "id": "conv_42",
                "message_type": "comment",
                "type": "admin",
                "admin_id": "adm_7",
                "body": "Thanks for reaching out.",
            },
            settings={"region": "us"},
        )
        await api_apps.run(
            INTERCOM_APP,
            http,
            "pat-123",
            "create_note",
            {"id": "cnt_9", "body": "Renewal call scheduled.", "admin_id": "adm_7"},
            settings={"region": "au"},
        )
        await api_apps.run(
            INTERCOM_APP,
            http,
            "pat-123",
            "create_article",
            {"title": "Resetting SSO", "author_id": 7, "state": "draft", "body": "<p>Steps</p>"},
            settings={"region": "us"},
        )

    assert len(seen) == 5
    assert seen[0].url == httpx.URL("https://api.intercom.io/conversations/search")
    assert json.loads(seen[0].content) == {
        "query": {"field": "state", "operator": "=", "value": "open"},
        "pagination": {"per_page": 10},
    }
    assert seen[1].url == httpx.URL("https://api.eu.intercom.io/contacts/search")
    assert json.loads(seen[1].content) == {
        "query": {"field": "email", "operator": "=", "value": "ada@example.com"},
    }
    assert seen[2].url == httpx.URL("https://api.intercom.io/conversations/conv_42/reply")
    assert json.loads(seen[2].content) == {
        "message_type": "comment",
        "type": "admin",
        "admin_id": "adm_7",
        "body": "Thanks for reaching out.",
    }
    assert seen[3].url == httpx.URL("https://api.au.intercom.io/contacts/cnt_9/notes")
    assert json.loads(seen[3].content) == {
        "body": "Renewal call scheduled.",
        "admin_id": "adm_7",
    }
    assert seen[4].url == httpx.URL("https://api.intercom.io/articles")
    assert json.loads(seen[4].content) == {
        "title": "Resetting SSO",
        "author_id": 7,
        "state": "draft",
        "body": "<p>Steps</p>",
    }


@pytest.mark.anyio
async def test_intercom_schema_validation_and_path_traversal_refusal() -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as extra_err:
            await api_apps.run(
                INTERCOM_APP,
                http,
                "pat-123",
                "get_me",
                {"unexpected": "nope"},
                settings={"region": "us"},
            )
        assert extra_err.value.kind == "failed"

        with pytest.raises(ProviderError) as climb_err:
            await api_apps.run(
                INTERCOM_APP,
                http,
                "pat-123",
                "get_conversation",
                {"id": "../admins"},
                settings={"region": "us"},
            )
        assert climb_err.value.kind == "failed"

    assert called is False


@pytest.mark.anyio
async def test_intercom_key_check_succeeds_and_refuses_401() -> None:
    seen: list[httpx.Request] = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "type": "admin",
                "id": "551234",
                "name": "Jordan Lee",
                "email": "jordan@acme.com",
                "app": {"type": "app", "id_code": "ws_xyz9", "name": "Acme Support"},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as http:
        account = await api_keys.check_key(
            INTERCOM_APP, http, "valid-intercom-token", {"region": "eu"}
        )

    assert account.key == "eu:ws_xyz9:551234"
    assert account.name == "ws_xyz9 · 551234"
    assert len(seen) == 1
    assert seen[0].url == httpx.URL("https://api.eu.intercom.io/me")
    assert seen[0].headers["authorization"] == "Bearer valid-intercom-token"
    assert seen[0].headers["intercom-version"] == "2.11"

    def unauthorized(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={
                "type": "error.list",
                "errors": [{"code": "token_unauthorized", "message": "Access Token Invalid"}],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(unauthorized)) as http:
        with pytest.raises(KeyRefused) as exc:
            await api_keys.check_key(INTERCOM_APP, http, "bad-token", {"region": "us"})

    assert "didn't accept that key" in str(exc.value)

    def incomplete(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"type": "admin", "id": "551234"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(incomplete)) as http:
        with pytest.raises(KeyRefused) as incomplete_exc:
            await api_keys.check_key(INTERCOM_APP, http, "partial-token", {"region": "us"})

    assert "didn't say whose account" in str(incomplete_exc.value)


def test_intercom_gating_seen_by_others_and_caps() -> None:
    for action_id in EXPECTED_READS:
        assert how_it_runs(INTERCOM_APP, action_id) == "reads"
        row = connector_actions.app_action(INTERCOM_APP, action_id, "read")
        assert row is not None and row.effect == "reads"

    for action_id in EXPECTED_WRITES:
        assert how_it_runs(INTERCOM_APP, action_id) == "changes"

    assert INTERCOM_APP.seen_by_others == EXPECTED_SEEN_BY_OTHERS
    reply_row = connector_actions.app_action(INTERCOM_APP, "reply_conversation", "reply")
    article_row = connector_actions.app_action(INTERCOM_APP, "create_article", "article")
    note_row = connector_actions.app_action(INTERCOM_APP, "create_note", "note")
    assert reply_row is not None and reply_row.effect == "sends"
    assert article_row is not None and article_row.effect == "sends"
    assert note_row is not None and note_row.effect == "changes"

    assert how_it_runs(INTERCOM_APP, "delete_contact") == "never"
    assert how_it_runs(INTERCOM_APP, "delete_article") == "never"

    for capped_action in ("list_conversations", "list_companies", "list_articles"):
        assert capped(INTERCOM_APP, capped_action, {"per_page": 150}, ("per_page",)) == {
            "per_page": 50
        }
        assert capped(INTERCOM_APP, capped_action, {}, ("per_page",)) == {"per_page": 50}
        assert capped(INTERCOM_APP, capped_action, {"per_page": 20}, ("per_page",)) == {
            "per_page": 20
        }


def test_using_intercom_skill_is_active_and_documents_regions_and_gates() -> None:
    skills = {skill.name: skill for skill in catalog.catalog() if skill.origin == "bundled"}
    intercom_skill = skills["using-intercom"]
    assert intercom_skill.requires_tools == ("SearchAppActions", "RunAppAction")
    body = catalog.read_member(intercom_skill.directory, "SKILL.md").decode("utf-8")
    assert "disabled in the current Atlas build" not in body
    assert "api.eu.intercom.io" in body and "api.au.intercom.io" in body
    assert "reply_conversation" in body and "create_article" in body and "create_note" in body
