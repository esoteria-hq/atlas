"""Public socket behavior for bounded connected research APIs with independent HTTP fixtures."""

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI


class ResearchApis:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.oversized_identity = False
        self.product = "serp"
        self.page_reply: httpx.Response | None = None

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if str(request.url) == "https://api.exa.ai/v0/teams/me":
            assert request.headers["authorization"] == "Bearer exa-example-key"
            return httpx.Response(
                200,
                json={
                    "id": "team_42",
                    "name": "Acme research",
                    "padding": "x" * 2_000_001 if self.oversized_identity else "",
                },
            )
        if str(request.url) == "https://api.apify.com/v2/users/me":
            assert request.headers["authorization"] == "Bearer apify-example-key"
            return httpx.Response(
                200,
                json={
                    "data": {
                        "id": "user_42",
                        "username": "acme",
                        "email": "sales@acme.com",
                        "proxy": {"password": "never-show"},
                    }
                },
            )
        if str(request.url) == "https://api.apify.com/v2/actor-runs/run42":
            return httpx.Response(
                200,
                json={
                    "data": {"id": "run42", "status": "SUCCEEDED", "defaultDatasetId": "dataset42"}
                },
            )
        if str(request.url) == "https://api.brightdata.com/status":
            return httpx.Response(
                200, json={"customer": "customer42", "status": "active", "can_make_requests": True}
            )
        if str(request.url) == "https://api.brightdata.com/zone/get_all_zones":
            return httpx.Response(
                200, json=[{"name": "acme_serp", "type": self.product, "status": "active"}]
            )
        if request.url.host == "api.brightdata.com" and request.url.path == "/request":
            assert request.url.params.get("async") == "false"
            if self.page_reply is not None:
                return self.page_reply
            assert json.loads(request.content) == {
                "zone": "acme_serp",
                "url": "https://www.google.com/search?q=Acme+launch",
                "format": "json",
                "method": "GET",
            }
            return httpx.Response(
                200, json={"organic": [{"link": "https://acme.com/news", "title": "Launch"}]}
            )
        if request.url.path == "/v2/datasets/dataset42/items":
            assert request.url.params["limit"] == "50"
            assert request.url.params["offset"] == "50"
            return httpx.Response(
                200, json=[{"name": "Acme"}], headers={"X-Apify-Pagination-Total": "101"}
            )
        if str(request.url) == "https://api.exa.ai/search":
            assert json.loads(request.content) == {
                "query": "Acme launch",
                "numResults": 2,
                "type": "auto",
            }
            return httpx.Response(
                200,
                json={
                    "requestId": "req_42",
                    "results": [
                        {
                            "id": "https://acme.com/news",
                            "url": "https://acme.com/news",
                            "title": "Launch",
                        }
                    ],
                },
            )
        raise AssertionError(f"Unexpected vendor request: {request.method} {request.url}")


def research_providers(vendor: ResearchApis) -> Providers:
    http = httpx.AsyncClient(transport=httpx.MockTransport(vendor.answer))
    return Providers(
        *(
            Provider(
                OAuthApp(
                    provider=p,
                    name=p,
                    client_id="",
                    client_secret="",
                    authorize_url="",
                    token_url="",
                    scopes=(),
                ),
                http,
            )
            for p in ("exa", "apify", "bright_data")
        )
    )


@pytest.fixture
def research_api_engine(fake_openai: FakeOpenAI) -> Iterator[tuple[Rpc, TestClient, ResearchApis]]:
    vendor = ResearchApis()
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(),
                providers=research_providers(vendor),
                run_briefs=False,
                restart_within=0,
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket), browser, vendor


def test_exa_connects_without_a_search_and_discovers_its_internal_guide(
    research_api_engine: tuple[Rpc, TestClient, ResearchApis], fake_openai: FakeOpenAI
) -> None:
    rpc, _, vendor = research_api_engine
    result = rpc.call(
        "connection.add_key", {"connector": "exa", "key": "exa-example-key", "settings": {}}
    )
    assert result["refused"] is None
    assert result["connection"]["provider"] == "exa"
    discovered, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"app": "exa", "query": "search"}
    )
    assert discovered["usage_guides"]["exa"] == "using-exa"
    assert {a["action"] for a in discovered["actions"]} >= {"search"}
    assert [str(r.url) for r in vendor.requests] == ["https://api.exa.ai/v0/teams/me"]


def test_exa_paid_search_refuses_missing_allocation_before_http(
    research_api_engine: tuple[Rpc, TestClient, ResearchApis], fake_openai: FakeOpenAI
) -> None:
    rpc, _, vendor = research_api_engine
    rpc.call("connection.add_key", {"connector": "exa", "key": "exa-example-key", "settings": {}})
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "exa", "action": "search", "arguments": {"query": "Acme launch", "numResults": 2}},
    )
    assert "error" in result, result
    assert "research rates" in result["error"]
    assert len(vendor.requests) == 1


def test_exa_search_records_uncertain_units_and_keeps_requested_result_count(
    research_api_engine: tuple[Rpc, TestClient, ResearchApis], fake_openai: FakeOpenAI
) -> None:
    rpc, _, vendor = research_api_engine
    paths.config_file().write_text(
        "research_rates:\n  exa:\n    dated: 2026-10-11\n    usd_per_unit: 0.01\n"
        "    exclusive_profile: true\n    retention_policy: atlas_default\n"
        "    retention_review: fixture-only\n    profile_day_units: 100\n    task_units: 30\n"
        "    operations: {exa_search: 10, exa_get_contents: 5}\n"
    )
    rpc.call("connection.add_key", {"connector": "exa", "key": "exa-example-key", "settings": {}})
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "exa", "action": "search", "arguments": {"query": "Acme launch", "numResults": 2}},
    )
    assert "response" in result, result
    assert result["response"]["results"][0]["url"] == "https://acme.com/news"
    assert result["response"]["usage"]["status"] == "uncertain"
    assert result["response"]["usage"]["reserved_units"] == 10
    assert len(vendor.requests) == 2


def test_apify_connects_and_reads_a_run_without_exposing_proxy_credentials(
    research_api_engine: tuple[Rpc, TestClient, ResearchApis], fake_openai: FakeOpenAI
) -> None:
    rpc, _, _ = research_api_engine
    connected = rpc.call(
        "connection.add_key", {"connector": "apify", "key": "apify-example-key", "settings": {}}
    )
    assert connected["refused"] is None
    identity, _ = run_tool(fake_openai, rpc, "RunAppAction", {"app": "apify", "action": "get_user"})
    assert "never-show" not in str(identity)
    read, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "apify", "action": "get_run", "arguments": {"runId": "run42"}},
    )
    assert read["response"]["data"]["status"] == "SUCCEEDED"
    found, _ = run_tool(fake_openai, rpc, "SearchAppActions", {"app": "apify", "query": "run"})
    assert found["usage_guides"]["apify"] == "using-apify"


def test_exa_refuses_oversized_identity_without_storing_the_key(
    research_api_engine: tuple[Rpc, TestClient, ResearchApis],
) -> None:
    rpc, _, vendor = research_api_engine
    vendor.oversized_identity = True
    added = rpc.call(
        "connection.add_key", {"connector": "exa", "key": "exa-example-key", "settings": {}}
    )
    assert added["connection"] is None
    assert "response" in added["refused"]
    assert rpc.call("connection.list")["connections"] == []


def test_bright_data_verifies_a_zone_before_connecting(
    research_api_engine: tuple[Rpc, TestClient, ResearchApis], fake_openai: FakeOpenAI
) -> None:
    rpc, _, vendor = research_api_engine
    bad = rpc.call(
        "connection.add_key",
        {
            "connector": "bright_data",
            "key": "bright-example-key",
            "settings": {"zone": "other_zone", "product": "serp"},
        },
    )
    assert "zone" in bad["refused"].lower()
    assert bad["connection"] is None
    good = rpc.call(
        "connection.add_key",
        {
            "connector": "bright_data",
            "key": "bright-example-key",
            "settings": {"zone": "acme_serp", "product": "serp"},
        },
    )
    assert good["refused"] is None
    found, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"app": "bright_data", "query": "search"}
    )
    assert found["usage_guides"]["bright_data"] == "using-bright-data"
    assert all(r.url.path != "/request" for r in vendor.requests)


def test_connect_refuses_unrequested_private_fields_without_contacting_provider(
    research_api_engine: tuple[Rpc, TestClient, ResearchApis],
) -> None:
    rpc, _, vendor = research_api_engine
    added = rpc.call(
        "connection.add_key",
        {
            "connector": "exa",
            "key": "exa-example-key",
            "settings": {},
            "secrets": {"not_asked": "private-example"},
        },
    )
    assert added["connection"] is None
    assert "private" in added["refused"]
    assert vendor.requests == []


def allocate(provider: str, operations: dict[str, int]) -> None:
    paths.config_file().write_text(
        "research_rates:\n" + f"  {provider}:\n"
        "    dated: 2026-10-26\n    usd_per_unit: 0.01\n    exclusive_profile: true\n"
        "    retention_policy: atlas_default\n    retention_review: fixture-only\n"
        "    profile_day_units: 1000\n    task_units: 1000\n"
        + "    operations: "
        + json.dumps(operations)
        + "\n"
    )


def connect_bright(rpc: Rpc, *, product: str = "serp") -> None:
    result = rpc.call(
        "connection.add_key",
        {
            "connector": "bright_data",
            "key": "bright-example-key",
            "settings": {"zone": "acme_serp", "product": product},
        },
    )
    assert result["refused"] is None, result


def test_bright_data_search_uses_verified_zone_fixed_google_query_and_synchronous_response(
    research_api_engine: tuple[Rpc, TestClient, ResearchApis],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, _, vendor = research_api_engine
    allocate("bright_data", {"bright_data_serp_search": 1, "bright_data_read_public_page": 1})
    connect_bright(rpc)
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "bright_data",
            "action": "serp_search",
            "arguments": {"query": "Acme launch"},
        },
    )
    assert result["response"]["organic"][0]["link"] == "https://acme.com/news"
    assert result["response"]["usage"]["reserved_units"] == 1
    assert vendor.requests[-1].url.params["async"] == "false"


@pytest.mark.parametrize(
    "url",
    [
        "http://acme.com",
        "https://127.0.0.1",
        "https://localhost/x",
        "https://acme.com:8443",
        "https://user:secret@acme.com",
        "https://acme.com/?token=private",
    ],
)
def test_bright_data_page_refuses_private_or_credential_bearing_destinations(
    research_api_engine: tuple[Rpc, TestClient, ResearchApis],
    fake_openai: FakeOpenAI,
    url: str,
) -> None:
    rpc, _, vendor = research_api_engine
    vendor.product = "unblocker"
    allocate("bright_data", {"bright_data_serp_search": 1, "bright_data_read_public_page": 1})
    connect_bright(rpc, product="unblocker")
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "bright_data", "action": "read_public_page", "arguments": {"url": url}},
    )
    assert "error" in result and not any(r.url.path == "/request" for r in vendor.requests)


def test_bright_data_page_uses_the_selected_product_and_bounds_the_decoded_result(
    research_api_engine: tuple[Rpc, TestClient, ResearchApis],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, _, vendor = research_api_engine
    vendor.product = "unblocker"
    allocate("bright_data", {"bright_data_read_public_page": 1})
    connect_bright(rpc, product="unblocker")
    vendor.page_reply = httpx.Response(200, text="A public page")
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "bright_data",
            "action": "read_public_page",
            "arguments": {"url": "https://acme.com/news"},
        },
    )
    assert result["response"]["text"] == "A public page"
    assert json.loads(vendor.requests[-1].content) == {
        "url": "https://acme.com/news",
        "zone": "acme_serp",
        "format": "raw",
        "method": "GET",
    }
    vendor.page_reply = httpx.Response(200, text="x" * 2_000_001)
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "bright_data",
            "action": "read_public_page",
            "arguments": {"url": "https://acme.com/news"},
        },
    )
    assert "byte limit" in result["error"] and "response" not in result


def test_apify_result_reads_use_an_actual_bounded_default_and_explicit_offset(
    research_api_engine: tuple[Rpc, TestClient, ResearchApis],
    fake_openai: FakeOpenAI,
) -> None:
    rpc, _, vendor = research_api_engine
    allocate("apify", {"apify_get_dataset_items": 50})
    rpc.call(
        "connection.add_key", {"connector": "apify", "key": "apify-example-key", "settings": {}}
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "apify",
            "action": "get_dataset_items",
            "arguments": {"datasetId": "dataset42", "offset": 50},
        },
    )
    assert result["response"]["items"][0]["name"] == "Acme"
    assert result["response"]["usage"]["reserved_units"] == 50
    assert vendor.requests[-1].url.params["limit"] == "50"


@pytest.mark.parametrize(
    "provider,action,arguments",
    [
        ("apify", "run_actor", {"actorId": "arbitrary"}),
        ("bright_data", "trigger_dataset", {"dataset_id": "bulk"}),
    ],
)
def test_unbounded_job_launches_are_not_exposed_as_connected_actions(
    research_api_engine: tuple[Rpc, TestClient, ResearchApis],
    fake_openai: FakeOpenAI,
    provider: str,
    action: str,
    arguments: dict[str, Any],
) -> None:
    rpc, _, vendor = research_api_engine
    if provider == "apify":
        rpc.call(
            "connection.add_key", {"connector": "apify", "key": "apify-example-key", "settings": {}}
        )
    else:
        connect_bright(rpc)
    before = len(vendor.requests)
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": provider, "action": action, "arguments": arguments},
    )
    assert "error" in result and len(vendor.requests) == before
