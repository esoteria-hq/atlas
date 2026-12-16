"""End-to-end WebSocket checks for Wave A2 & B connectors (warehouses, commerce, analytics, ads)."""

import json
from typing import Any

import httpx

from atlas import apps
from atlas.api.app import create_app
from atlas.integrations import api_keys
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.tokens import load_key_secrets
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


def test_wave_a2_b_connectors_listed_with_metadata(fake_openai: FakeOpenAI) -> None:
    with (
        rep_client(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws") as socket,
    ):
        listed = {c["id"]: c for c in Rpc(socket).call("connector.list")["connectors"]}

    for cid in (
        "bigquery",
        "snowflake",
        "shopify",
        "google_analytics",
        "google_ads",
        "meta_ads",
    ):
        entry = listed[cid]
        assert (entry["connects_by"], entry["offered"]) == ("key", True)
        assert entry["key_help"] is not None

    gads_settings = {s["id"]: s for s in listed["google_ads"]["settings"]}
    assert gads_settings["developer_token"]["secret"] is True
    assert gads_settings["customer_id"]["secret"] is False


def test_bigquery_and_snowflake_connect_and_run_readonly(fake_openai: FakeOpenAI) -> None:
    def bq_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/datasets"):
            return httpx.Response(
                200,
                json={"datasets": [{"datasetReference": {"datasetId": "analytics"}}]},
            )
        if request.url.path.endswith("/queries"):
            return httpx.Response(
                200,
                json={
                    "jobComplete": True,
                    "schema": {"fields": [{"name": "total", "type": "INTEGER"}]},
                    "rows": [{"f": [{"v": "42"}]}],
                },
            )
        return httpx.Response(404)

    def sf_handler(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = json.loads(request.content.decode()) if request.content else {}
        stmt = str(body.get("statement", ""))
        if "CURRENT_ACCOUNT" in stmt or "SELECT 1" in stmt:
            return httpx.Response(
                200,
                json={
                    "resultSetMetaData": {"rowType": [{"name": "OK"}]},
                    "data": [["1"]],
                },
            )
        return httpx.Response(
            200,
            json={
                "resultSetMetaData": {"rowType": [{"name": "name"}]},
                "data": [["ANALYTICS_DB"]],
            },
        )

    providers = Providers(_provider("bigquery", bq_handler), _provider("snowflake", sf_handler))
    with (
        rep_client(create_app(openai=fake_openai.client(), providers=providers)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        bq = rpc.call(
            "connection.add_key",
            {
                "connector": "bigquery",
                "key": "ya29.bq-token",
                "settings": {"project_id": "acme-analytics-prod"},
            },
        )["connection"]
        assert bq["provider"] == "bigquery"

        sf = rpc.call(
            "connection.add_key",
            {
                "connector": "snowflake",
                "key": "sf-pat-token",
                "settings": {"account": "acme-us-east", "warehouse": "REPORTING_WH"},
            },
        )["connection"]
        assert sf["provider"] == "snowflake"

        bq_found, _ = run_tool(
            fake_openai, rpc, "SearchAppActions", {"app": "bigquery", "query": "query"}
        )
        assert all(a["runs"] == "at once" for a in bq_found["actions"])

        sf_found, _ = run_tool(
            fake_openai, rpc, "SearchAppActions", {"app": "snowflake", "query": "query"}
        )
        assert all(a["runs"] == "at once" for a in sf_found["actions"])

        bq_res, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {
                "app": "bigquery",
                "action": "query_readonly",
                "arguments": {"query": "SELECT 42 AS total"},
            },
        )
        assert bq_res["response"]["rows"][0] == {"total": "42"}


def test_shopify_and_google_ads_seal_secrets_and_gate_mutations(fake_openai: FakeOpenAI) -> None:
    def shopify_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/shop.json"):
            return httpx.Response(
                200,
                json={
                    "shop": {
                        "id": 101,
                        "name": "Acme Goods",
                        "myshopify_domain": "acme-goods.myshopify.com",
                    }
                },
            )
        if request.url.path.endswith("/products.json"):
            return httpx.Response(200, json={"products": [{"id": 1, "title": "Widget"}]})
        return httpx.Response(404)

    def gads_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(":searchStream"):
            return httpx.Response(
                200,
                json=[
                    {
                        "results": [
                            {
                                "customer": {
                                    "id": "1234567890",
                                    "descriptiveName": "Acme Ads",
                                }
                            }
                        ]
                    }
                ],
            )
        return httpx.Response(200, json={"resourceNames": ["customers/1234567890"]})

    providers = Providers(
        _provider("shopify", shopify_handler), _provider("google_ads", gads_handler)
    )
    with (
        rep_client(create_app(openai=fake_openai.client(), providers=providers)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        sh = rpc.call(
            "connection.add_key",
            {
                "connector": "shopify",
                "key": "shpat_secret_123",
                "settings": {"shop_domain": "acme-goods.myshopify.com"},
            },
        )["connection"]
        assert sh["provider"] == "shopify"

        ga = rpc.call(
            "connection.add_key",
            {
                "connector": "google_ads",
                "key": "ya29.ads-token",
                "settings": {"customer_id": "123-456-7890"},
                "secrets": {"developer_token": "dev-secret-999"},
            },
        )["connection"]
        raw = _stored_settings_json(ga["id"])
        assert "dev-secret-999" not in raw and "developer_token" not in raw
        assert load_key_secrets(ga["id"]) == {"developer_token": "dev-secret-999"}

        sh_found, _ = run_tool(
            fake_openai, rpc, "SearchAppActions", {"app": "shopify", "query": "order"}
        )
        runs = {a["action"]: a["runs"] for a in sh_found["actions"]}
        assert runs["list_orders"] == "at once"
        assert runs["cancel_order"] != "at once"

        ga_found, _ = run_tool(
            fake_openai, rpc, "SearchAppActions", {"app": "google_ads", "query": "campaign"}
        )
        ga_runs = {a["action"]: a["runs"] for a in ga_found["actions"]}
        assert ga_runs["search_campaigns"] == "at once"
        assert ga_runs["update_campaign_budget"] != "at once"
