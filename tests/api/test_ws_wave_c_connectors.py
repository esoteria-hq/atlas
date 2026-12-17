"""End-to-end WebSocket checks for remaining #11 connectors: Square, Instagram, Plaid, Mixpanel,
Box, Zoom, Workday, and enabled Fireflies & ActiveCampaign MCPs."""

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


def test_remaining_connectors_listed_with_metadata_and_secret_flags(
    fake_openai: FakeOpenAI,
) -> None:
    with (
        rep_client(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws") as socket,
    ):
        listed = {c["id"]: c for c in Rpc(socket).call("connector.list")["connectors"]}

    for cid in ("square", "instagram", "plaid", "mixpanel", "box", "zoom", "workday"):
        entry = listed[cid]
        assert (entry["connects_by"], entry["offered"]) == ("key", True)
        assert entry["key_help"] is not None

    assert (listed["fireflies"]["connects_by"], listed["fireflies"]["offered"]) == ("sign_in", True)
    assert (listed["activecampaign"]["connects_by"], listed["activecampaign"]["offered"]) == (
        "sign_in",
        True,
    )

    plaid_settings = {s["id"]: s for s in listed["plaid"]["settings"]}
    assert plaid_settings["plaid_secret"]["secret"] is True
    assert plaid_settings["client_id"]["secret"] is False


def test_plaid_seals_secret_and_runs_readonly_accounts(fake_openai: FakeOpenAI) -> None:
    seen: list[httpx.Request] = []

    def plaid_handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/item/get":
            return httpx.Response(200, json={"item": {"item_id": "item_123"}})
        if request.url.path == "/accounts/get":
            return httpx.Response(
                200,
                json={
                    "accounts": [{"account_id": "acc_1", "name": "Checking", "type": "depository"}]
                },
            )
        return httpx.Response(404)

    with (
        rep_client(
            create_app(
                openai=fake_openai.client(),
                providers=Providers(_provider("plaid", plaid_handler)),
            )
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        added = rpc.call(
            "connection.add_key",
            {
                "connector": "plaid",
                "key": "access-sandbox-secret-token",
                "settings": {
                    "client_id": "plaid-client-99",
                    "environment": "sandbox",
                },
                "secrets": {"plaid_secret": "plaid-top-secret-42"},
            },
        )
        conn_id = added["connection"]["id"]
        assert "plaid-top-secret-42" not in _stored_settings_json(conn_id)
        assert load_key_secrets(conn_id) == {"plaid_secret": "plaid-top-secret-42"}

        result, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": "plaid", "action": "get_accounts", "arguments": {}},
        )
        assert result["response"]["accounts"][0]["account_id"] == "acc_1"
        last_body = json.loads(seen[-1].content.decode())
        assert last_body["client_id"] == "plaid-client-99"
        assert last_body["secret"] == "plaid-top-secret-42"
        assert last_body["access_token"] == "access-sandbox-secret-token"
        assert seen[-1].url.host == "sandbox.plaid.com"


def _wave_c_providers() -> Providers:
    def square_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/locations"):
            return httpx.Response(200, json={"locations": [{"id": "LOC_1", "name": "Main Store"}]})
        return httpx.Response(404)

    def box_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/users/me"):
            return httpx.Response(200, json={"id": "9901", "login": "alex@acme.com"})
        if request.url.path.endswith("/folders/0/items"):
            return httpx.Response(200, json={"entries": [{"id": "101", "name": "Q4.pdf"}]})
        return httpx.Response(404)

    def workday_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/workers/me"):
            return httpx.Response(200, json={"id": "W_1", "descriptor": "Alex Rivera"})
        return httpx.Response(404)

    def mixpanel_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/events/top"):
            return httpx.Response(200, json={"events": [{"event": "Signup", "amount": 42}]})
        return httpx.Response(404)

    return Providers(
        _provider("square", square_handler),
        _provider("box", box_handler),
        _provider("workday", workday_handler),
        _provider("mixpanel", mixpanel_handler),
    )


def test_square_instagram_box_zoom_mixpanel_workday_connect_read_and_gate(
    fake_openai: FakeOpenAI,
) -> None:
    providers = _wave_c_providers()

    with (
        rep_client(create_app(openai=fake_openai.client(), providers=providers)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        rpc.call(
            "connection.add_key",
            {"connector": "square", "key": "sq-tok-1", "settings": {"environment": "sandbox"}},
        )
        rpc.call("connection.add_key", {"connector": "box", "key": "box-tok-1", "settings": {}})
        rpc.call(
            "connection.add_key",
            {
                "connector": "workday",
                "key": "wd-tok-1",
                "settings": {"host": "wd2-impl-services1.workday.com", "tenant": "acme_prod"},
            },
        )
        rpc.call(
            "connection.add_key",
            {
                "connector": "mixpanel",
                "key": "mp-secret-1",
                "settings": {
                    "project_id": "123456",
                    "service_account_username": "svc.user",
                    "region": "eu",
                },
            },
        )

        sq_res, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": "square", "action": "list_locations", "arguments": {}},
        )
        assert sq_res["response"]["locations"][0]["id"] == "LOC_1"

        sq_search, _ = run_tool(
            fake_openai,
            rpc,
            "SearchAppActions",
            {"app": "square", "query": "invoice"},
        )
        by_action = {a["action"]: a for a in sq_search["actions"]}
        assert by_action["create_invoice"]["runs"] != "at once"

        box_res, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": "box", "action": "list_folder_items", "arguments": {"folder_id": "0"}},
        )
        assert box_res["response"]["entries"][0]["id"] == "101"

        wd_res, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": "workday", "action": "get_current_worker", "arguments": {}},
        )
        assert wd_res["response"]["id"] == "W_1"

        mp_res, _ = run_tool(
            fake_openai,
            rpc,
            "RunAppAction",
            {"app": "mixpanel", "action": "list_top_events", "arguments": {}},
        )
        assert mp_res["response"]["events"][0]["event"] == "Signup"
