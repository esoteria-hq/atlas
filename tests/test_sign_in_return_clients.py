"""Client-specific OAuth return targets for desktop, self-hosted web, and hosted website flows."""

import asyncio
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, parse_qsl, urlsplit

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from atlas import sign_in_return
from atlas.api import auth, custom_mcp, self_hosted_web, sign_in_pages, sign_ins
from atlas.api.app import create_app
from atlas.api.contracts.custom_mcp import McpStartParams
from atlas.integrations.providers import Providers
from atlas.store import db
from atlas.store.sign_in_flows import SignInFlow
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_granola import granola
from tests.fakes.fake_mcp_vendor import VendorUser
from tests.fakes.fake_microsoft import FakeMicrosoft


def test_callback_route_uses_flow_client_and_omits_return_for_expired_and_admin(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    database = sqlite3.connect(":memory:", check_same_thread=False)
    db.migrate(database)
    fake_ms = FakeMicrosoft()
    fake_ms.accept_code("desktop-direct", "priya@acme.com", name="Priya")
    fake_ms.accept_code("desktop-relayed", "priya@acme.com", name="Priya")
    fake_ms.accept_code("web-with-dist", "priya@acme.com", name="Priya")
    fake_ms.accept_code("web-no-dist", "priya@acme.com", name="Priya")
    fake_ms.accept_code("website-code", "priya@acme.com", name="Priya")
    app = FastAPI()
    tracker = sign_ins.SignIns(
        database=database,
        providers=Providers(fake_ms.provider()),
        profile="rowan",
        clock=MovableClock(datetime(2026, 10, 15, 12, 0, tzinfo=UTC)),
    )
    sign_ins.add_sign_in_routes(app, tracker)
    client = TestClient(app)
    back = sign_in_return.SignInReturn("http://localhost:8700/oauth/callback")

    monkeypatch.setattr(self_hosted_web, "web_dist_dir", lambda: tmp_path)

    for params, headers, expected_status in (
        ({}, {}, 400),
        ({}, {"Authorization": "Bearer relay-tok"}, 400),
        ({"admin_consent": "True"}, {}, 200),
        ({"admin_consent": "True", "error": "consent_required"}, {}, 200),
    ):
        response = client.get("/oauth/callback", params=params, headers=headers)
        assert response.status_code == expected_status
        assert "href='/app'" not in response.text
        assert "Return to Atlas" not in response.text

    desktop_started = asyncio.run(
        tracker.start("microsoft", back, context=sign_ins.StartContext(client="desktop"))
    )
    desktop_state = dict(parse_qsl(urlsplit(desktop_started.url).query))["state"]
    desktop_direct = client.get(
        "/oauth/callback", params={"code": "desktop-direct", "state": desktop_state}
    )
    assert desktop_direct.status_code == 200
    assert (
        "<a class='btn btn-primary' href='atlas://connectors'>Return to Atlas</a>"
        in desktop_direct.text
    )
    assert "href='/app'" not in desktop_direct.text
    assert "target='_blank'" not in desktop_direct.text

    relayed_started = asyncio.run(
        tracker.start("microsoft", back, context=sign_ins.StartContext(client="desktop"))
    )
    relayed_state = dict(parse_qsl(urlsplit(relayed_started.url).query))["state"]
    desktop_relayed = client.get(
        "/oauth/callback",
        params={"code": "desktop-relayed", "state": relayed_state},
        headers={"Authorization": "Bearer relay-tok"},
    )
    assert desktop_relayed.status_code == 200
    assert (
        "<a class='btn btn-primary' href='atlas://connectors'>Return to Atlas</a>"
        in desktop_relayed.text
    )
    assert "href='/app'" not in desktop_relayed.text

    web_started = asyncio.run(
        tracker.start("microsoft", back, context=sign_ins.StartContext(client="web"))
    )
    web_state = dict(parse_qsl(urlsplit(web_started.url).query))["state"]
    web_page = client.get("/oauth/callback", params={"code": "web-with-dist", "state": web_state})
    assert web_page.status_code == 200
    assert "<a class='btn btn-primary' href='/app'>Return to Atlas</a>" in web_page.text

    monkeypatch.setattr(self_hosted_web, "web_dist_dir", lambda: None)
    web_no_dist_started = asyncio.run(
        tracker.start("microsoft", back, context=sign_ins.StartContext(client="web"))
    )
    web_no_dist_state = dict(parse_qsl(urlsplit(web_no_dist_started.url).query))["state"]
    web_no_dist = client.get(
        "/oauth/callback", params={"code": "web-no-dist", "state": web_no_dist_state}
    )
    assert web_no_dist.status_code == 200
    assert "Return to Atlas" not in web_no_dist.text

    website_started = asyncio.run(
        tracker.start("microsoft", back, context=sign_ins.StartContext(client="website"))
    )
    website_state = dict(parse_qsl(urlsplit(website_started.url).query))["state"]
    website_page = client.get(
        "/oauth/callback", params={"code": "website-code", "state": website_state}
    )
    assert website_page.status_code == 200
    assert "<a class='btn btn-primary' href='/'>Return to Atlas</a>" in website_page.text


@pytest.mark.anyio
async def test_sign_ins_finish_error_pages_use_flow_client_and_suppress_admin_link(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    database = sqlite3.connect(":memory:", check_same_thread=False)
    db.migrate(database)
    fake_ms = FakeMicrosoft()
    tracker = sign_ins.SignIns(
        database=database,
        providers=Providers(fake_ms.provider()),
        profile="rowan",
        clock=MovableClock(datetime(2026, 10, 15, 12, 0, tzinfo=UTC)),
    )
    back = sign_in_return.SignInReturn("http://localhost:8700/oauth/callback")
    monkeypatch.setattr(self_hosted_web, "web_dist_dir", lambda: tmp_path)

    async def boom(*_args: object, **_kwargs: object) -> object:
        raise httpx.ConnectError("network down")

    monkeypatch.setattr(sign_ins, "exchange_code", boom)

    cases: tuple[tuple[Literal["desktop", "web", "website"], str], ...] = (
        ("desktop", "atlas://connectors"),
        ("web", "/app"),
        ("website", "/"),
    )
    for client_name, expected_href in cases:
        started = await tracker.start(
            "microsoft", back, context=sign_ins.StartContext(client=client_name)
        )
        state = dict(parse_qsl(urlsplit(started.url).query))["state"]
        page = await tracker.finish(sign_ins.Returned(code="any", state=state))
        assert page.status == 502
        assert page.return_href == expected_href
        assert f"href='{expected_href}'" in page.html()

    admin_started = await tracker.start(
        "microsoft", back, context=sign_ins.StartContext(admin_link="ab" * 32, client="desktop")
    )
    admin_state = dict(parse_qsl(urlsplit(admin_started.url).query))["state"]
    admin_page = await tracker.finish(sign_ins.Returned(code="any", state=admin_state))
    assert admin_page.status == 502
    assert admin_page.return_href == ""
    assert "Return to Atlas" not in admin_page.html()


def test_return_href_for_and_pages_use_flow_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_ms = FakeMicrosoft()
    now = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)

    monkeypatch.setattr(self_hosted_web, "web_dist_dir", lambda: tmp_path)
    assert sign_in_pages.return_href_for("desktop") == "atlas://connectors"
    assert sign_in_pages.return_href_for("web") == "/app"
    assert sign_in_pages.return_href_for("website") == "/"
    assert sign_in_pages.return_href_for("desktop", admin_link="digest") == ""
    assert sign_in_pages.return_href_for("web", admin_link="digest") == ""
    assert sign_in_pages.return_href_for("website", admin_link="digest") == ""

    cases: tuple[tuple[Literal["desktop", "web", "website"], str], ...] = (
        ("desktop", "atlas://connectors"),
        ("web", "/app"),
        ("website", "/"),
    )
    for client_name, expected_href in cases:
        flow = SignInFlow(
            "microsoft",
            "v",
            "http://localhost:8700/oauth/callback",
            0.0,
            3600.0,
            client=client_name,
        )
        connected = sign_in_pages.connected_page(flow, "priya@acme.com", ["Mail"], [])
        assert connected.return_href == expected_href
        assert f"href='{expected_href}'" in connected.html()

        refused_admin = sign_in_pages.refused_page(
            flow,
            fake_ms.provider(),
            sign_in_pages.ProviderRefusal("access_denied", "AADSTS90094: Admin approval required."),
            profile="rowan",
            now=now,
        )
        assert refused_admin.page.return_href == expected_href
        assert f"href='{expected_href}'" in refused_admin.page.html()

        refused_declined = sign_in_pages.refused_page(
            flow,
            fake_ms.provider(),
            sign_in_pages.ProviderRefusal("access_denied", ""),
            profile="rowan",
            now=now,
        )
        assert refused_declined.page.return_href == expected_href
        assert f"href='{expected_href}'" in refused_declined.page.html()

    admin_flow = SignInFlow(
        "microsoft",
        "v",
        "https://atlas.example/oauth/callback",
        0.0,
        3600.0,
        admin_link="digest",
        client="desktop",
    )
    admin_connected = sign_in_pages.connected_page(admin_flow, "finance@acme.com", [], [])
    assert admin_connected.return_href == ""
    assert "Return to Atlas" not in admin_connected.html()

    admin_refused = sign_in_pages.refused_page(
        admin_flow,
        fake_ms.provider(),
        sign_in_pages.ProviderRefusal("access_denied", ""),
        profile="rowan",
        now=now,
    )
    assert admin_refused.page.return_href == ""
    assert "Return to Atlas" not in admin_refused.page.html()

    monkeypatch.setattr(self_hosted_web, "web_dist_dir", lambda: None)
    assert sign_in_pages.return_href_for("desktop") == "atlas://connectors"
    assert sign_in_pages.return_href_for("web") == ""
    assert sign_in_pages.return_href_for("website") == "/"
    web_flow = SignInFlow(
        "microsoft", "v", "http://localhost:8700/oauth/callback", 0.0, 3600.0, client="web"
    )
    web_no_dist = sign_in_pages.connected_page(web_flow, "priya@acme.com", ["Mail"], [])
    assert web_no_dist.return_href == ""
    assert "Return to Atlas" not in web_no_dist.html()


@pytest.mark.anyio
async def test_hosted_mcp_finish_sets_return_href_for_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    clock = MovableClock(datetime(2026, 10, 15, 12, 0, tzinfo=UTC))
    database = sqlite3.connect(":memory:", check_same_thread=False)
    db.migrate(database)
    vendor = granola(clock, [])

    monkeypatch.setattr(self_hosted_web, "web_dist_dir", lambda: tmp_path)
    async with httpx.AsyncClient(transport=vendor) as http:
        hosted = custom_mcp.HostedMcp(
            database=database,
            providers=Providers(custom_http=http),
            clock=clock,
            profile="rowan",
        )
        cases: tuple[tuple[Literal["desktop", "web", "website"], str], ...] = (
            ("desktop", "atlas://connectors"),
            ("web", "/app"),
            ("website", "/"),
        )
        for client_name, expected_href in cases:
            started = await hosted.start(
                McpStartParams(
                    name="Granola",
                    url="https://mcp.granola.ai/mcp",
                    auth="oauth",
                    preset_id="granola",
                ),
                clock().timestamp(),
                "http://127.0.0.1:8700",
                client=client_name,
            )
            assert started.authorization_url is not None
            code = vendor.sign_in(
                started.authorization_url, VendorUser("priya@acme.com", name="Priya")
            )
            state = parse_qs(urlsplit(started.authorization_url).query)["state"][0]
            page = await hosted.finish(sign_ins.Returned(code=code, state=state))
            assert page is not None
            assert page.return_href == expected_href
            assert f"<a class='btn btn-primary' href='{expected_href}'>Return to Atlas</a>" in (
                page.html()
            )

        monkeypatch.setattr(self_hosted_web, "web_dist_dir", lambda: None)
        started_no_dist = await hosted.start(
            McpStartParams(
                name="Granola",
                url="https://mcp.granola.ai/mcp",
                auth="oauth",
                preset_id="granola",
            ),
            clock().timestamp(),
            "http://127.0.0.1:8700",
            client="web",
        )
        assert started_no_dist.authorization_url is not None
        code_no_dist = vendor.sign_in(
            started_no_dist.authorization_url, VendorUser("priya@acme.com", name="Priya")
        )
        state_no_dist = parse_qs(urlsplit(started_no_dist.authorization_url).query)["state"][0]
        page_no_dist = await hosted.finish(
            sign_ins.Returned(code=code_no_dist, state=state_no_dist)
        )
        assert page_no_dist is not None
        assert page_no_dist.return_href == ""
        assert "Return to Atlas" not in page_no_dist.html()


def test_ws_sets_connection_client_from_auth_and_headers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dist = tmp_path / "web_dist"
    (dist / "web").mkdir(parents=True)
    (dist / "web" / "index.html").write_text(
        "<!doctype html><html><head></head><body></body></html>", encoding="utf-8"
    )
    monkeypatch.setenv("ATLAS_WEB_DIST", str(dist))

    auth.save_token("ws-client-token")
    fake_ms = FakeMicrosoft()
    fake_ms.accept_code("desktop-ws-code", "priya@acme.com", name="Priya")
    fake_ms.accept_code("web-ws-code", "priya@acme.com", name="Priya")
    fake_ms.accept_code("website-ws-code", "priya@acme.com", name="Priya")
    client = TestClient(create_app(providers=Providers(fake_ms.provider())))

    with client.websocket_connect(
        "/ws", headers={"Authorization": "Bearer ws-client-token"}
    ) as desktop_ws:
        desktop_url: str = Rpc(desktop_ws).call("connection.start", {"provider": "microsoft"})[
            "url"
        ]
    desktop_state = dict(parse_qsl(urlsplit(desktop_url).query))["state"]
    desktop_resp = client.get(
        "/oauth/callback", params={"code": "desktop-ws-code", "state": desktop_state}
    )
    assert desktop_resp.status_code == 200
    assert (
        "<a class='btn btn-primary' href='atlas://connectors'>Return to Atlas</a>"
        in desktop_resp.text
    )
    assert "href='/app'" not in desktop_resp.text

    with client.websocket_connect(
        "/ws",
        headers={
            "Authorization": "Bearer ws-client-token",
            "X-Atlas-Device": "web-device-1",
            "X-Atlas-Device-Kind": "website",
        },
    ) as website_ws:
        website_url: str = Rpc(website_ws).call("connection.start", {"provider": "microsoft"})[
            "url"
        ]
    website_state = dict(parse_qsl(urlsplit(website_url).query))["state"]
    website_resp = client.get(
        "/oauth/callback", params={"code": "website-ws-code", "state": website_state}
    )
    assert website_resp.status_code == 200
    assert "<a class='btn btn-primary' href='/'>Return to Atlas</a>" in website_resp.text

    signed_in = client.post("/sign-in", data={"token": "ws-client-token"}, follow_redirects=False)
    assert signed_in.status_code == 303
    with client.websocket_connect("/ws", headers={"Origin": "http://testserver"}) as web_ws:
        web_url: str = Rpc(web_ws).call("connection.start", {"provider": "microsoft"})["url"]
    web_state = dict(parse_qsl(urlsplit(web_url).query))["state"]
    web_resp = client.get("/oauth/callback", params={"code": "web-ws-code", "state": web_state})
    assert web_resp.status_code == 200
    assert "<a class='btn btn-primary' href='/app'>Return to Atlas</a>" in web_resp.text
