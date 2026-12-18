"""Reverse-proxy subpath prefixes stay intact in sign-in return URLs and WebSocket addresses."""

import base64
import hashlib
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.datastructures import URL

from atlas import sign_in_return
from atlas.api import custom_mcp, self_hosted_web, sign_in_pages, sign_ins, ws
from atlas.integrations.providers import Providers
from atlas.sign_in_return import ActionLink, Detail, Page
from atlas.store.sign_in_flows import SignInFlow
from tests.fakes.clock import MovableClock


def test_public_url_preserves_forwarded_prefix() -> None:
    assert (
        sign_in_return.public_url(
            {
                "x-forwarded-host": "atlas.example.com",
                "x-forwarded-proto": "https",
                "x-forwarded-prefix": "/atlas/",
            }
        )
        == "https://atlas.example.com/atlas"
    )
    assert (
        sign_in_return.public_url({"x-forwarded-host": "atlas.example.com"})
        == "https://atlas.example.com"
    )


def test_public_url_handles_standard_proxy_headers_and_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ATLAS_PUBLIC_URL", raising=False)
    assert (
        sign_in_return.public_url({"host": "atlas.example.com", "x-forwarded-proto": "https"})
        == "https://atlas.example.com"
    )
    assert (
        sign_in_return.public_url(
            {
                "host": "atlas.example.com",
                "x-forwarded-proto": "https",
                "x-forwarded-prefix": "/atlas/",
            }
        )
        == "https://atlas.example.com/atlas"
    )
    assert sign_in_return.public_url({"host": "127.0.0.1:8700"}) is None

    monkeypatch.setenv("ATLAS_PUBLIC_URL", "https://my.atlas.example/sub/")
    assert sign_in_return.public_url({"host": "127.0.0.1:8700"}) == "https://my.atlas.example/sub"


def test_socket_address_preserves_reverse_proxy_base_path() -> None:
    assert (
        ws.socket_address(URL("wss://atlas.example.com/atlas/ws"))
        == "https://atlas.example.com/atlas"
    )
    assert ws.socket_address(URL("ws://192.168.1.20:8700/ws")) == "http://192.168.1.20:8700"


def test_page_style_matches_csp_hash_and_brand_v66_tokens() -> None:
    style = sign_in_return.PAGE_STYLE
    expected_hash = f"'sha256-{base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()}'"
    csp = sign_in_return.LOCKED_DOWN_PAGE_HEADERS["Content-Security-Policy"]

    assert f"style-src {expected_hash}" in csp
    assert "default-src 'none'" in csp
    assert "form-action 'none'" in csp
    assert "base-uri 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "color-scheme:light dark" in style
    assert "@media (prefers-color-scheme:dark)" in style
    assert "--paper:#f3f2f4" in style
    assert "--paper:#09090d" in style
    assert "--paper-3:#272531" in style
    assert "--well:#0e0e13" in style
    assert "--ink-3:#a4a1ad" in style
    assert "--warn:#b4361f" in style
    assert "--warn:#ff5a44" in style
    assert ".mark circle[fill='#121117']{fill:#edebf0}" in style
    # Brand v6.6 forbids green checkmarks and green status tokens in CSS.
    for forbidden in ("#22c55e", "#16a34a", "#10b981", "#34a853", "#059669", "green"):
        assert forbidden not in style.lower()


def test_page_connected_google_renders_brand_bridge_well_and_title() -> None:
    page = Page(
        200,
        "Google is ready",
        "priya@acme.com is connected. You can go back to Atlas.",
        kind="connected",
        eyebrow="Connected",
        provider="google",
        provider_name="Google",
        account="priya@acme.com",
        granted=("Gmail", "Calendar", "Drive"),
        return_href="/app",
        hint="You can close this tab.",
    )
    rendered = page.html()

    assert "<meta name='color-scheme' content='light dark'>" in rendered
    assert "<title>Google connected · Atlas</title>" in rendered
    assert "<style>" + sign_in_return.PAGE_STYLE + "</style>" in rendered
    assert "class='bridge'" in rendered
    assert "class='mark'" in rendered
    assert "class='provider-mark'" in rendered
    assert "class='node'" in rendered
    assert "class='node warn'" not in rendered
    assert "class='node error'" not in rendered
    assert "<h1>Google is ready</h1>" in rendered
    assert "priya@acme.com is connected. You can go back to Atlas." in rendered
    assert "class='well'" in rendered
    assert ">Account<" in rendered
    assert ">Access<" in rendered
    assert ">Gmail<" in rendered and ">Calendar<" in rendered and ">Drive<" in rendered
    assert "href='/app'" in rendered and "Return to Atlas" in rendered
    assert "target='_blank'" not in rendered
    assert "You can close this tab." in rendered
    assert "<script" not in rendered.lower()
    assert not re.search(r"\sstyle\s*=", rendered, re.IGNORECASE)


def test_page_partial_renders_allowed_and_missing_chips_with_callout() -> None:
    page = Page(
        200,
        "Google is ready",
        "priya@acme.com is connected. You didn't tick Gmail, Drive.",
        kind="partial",
        eyebrow="Connected with partial access",
        provider="google",
        provider_name="Google",
        account="priya@acme.com",
        granted=("Calendar",),
        missing=("Gmail", "Drive"),
        callout_title="Some permissions were not granted",
        callout_text="Connect Google again from Atlas and tick Gmail, Drive.",
        hint="You can close this tab.",
    )
    rendered = page.html()

    assert "<title>Google connected · Atlas</title>" in rendered
    assert "Connected with partial access" in rendered
    assert ">Allowed<" in rendered
    assert "<span class='chip'>Calendar</span>" in rendered
    assert ">Not granted<" in rendered
    assert "<span class='chip off'>Gmail</span>" in rendered
    assert "<span class='chip off'>Drive</span>" in rendered
    assert "class='callout'" in rendered
    assert "Some permissions were not granted" in rendered
    assert "Connect Google again from Atlas and tick Gmail, Drive." in rendered


def test_page_warning_admin_gate_renders_details_action_and_copyable_link() -> None:
    admin_url = (
        "https://login.microsoftonline.com/organizations/v2.0/adminconsent"
        "?client_id=ms-app-123&scope=https%3A%2F%2Fgraph.microsoft.com%2F.default"
    )
    page = Page(
        200,
        "Microsoft needs admin approval",
        "Not connected: your company's IT admin needs to approve Atlas first.",
        admin_url,
        kind="warning",
        eyebrow="Not connected",
        provider="microsoft",
        provider_name="Microsoft",
        callout_title="Details for your IT admin",
        details=(
            Detail("Connector", "Microsoft"),
            Detail("Entra App ID", "ms-app-123"),
            Detail("Error code", "AADSTS90094"),
            Detail("Time (UTC)", "2026-10-15 12:30 UTC"),
        ),
        action=ActionLink("Open admin approval link", admin_url),
        return_href="/app",
        hint="You can close this tab.",
    )
    rendered = page.html()

    assert "<title>Microsoft needs admin approval · Atlas</title>" in rendered
    assert "class='wire warn'" in rendered
    assert "class='node warn'" in rendered
    assert "class='eyebrow warn'" in rendered
    assert "class='mono-table'" in rendered
    assert "<dt>Entra App ID</dt><dd>ms-app-123</dd>" in rendered
    assert "<dt>Error code</dt><dd>AADSTS90094</dd>" in rendered
    assert admin_url.replace("&", "&amp;") in rendered
    assert "class='btn btn-primary'" in rendered
    assert "Open admin approval link" in rendered
    assert "rel='noopener noreferrer'" in rendered
    assert "class='btn btn-paper'" in rendered
    assert "Return to Atlas" in rendered


def test_page_provider_marks_and_monogram_fallback() -> None:
    slack_html = Page(200, "Slack is ready", "ok", provider="slack", provider_name="Slack").html()
    navan_html = Page(200, "Navan is ready", "ok", provider="navan", provider_name="Navan").html()
    plain_html = Page(200, "Approved", "ok").html()

    assert "class='provider-mark'" in slack_html
    assert "class='mono-mark'" not in slack_html
    assert "<span class='mono-mark' aria-hidden='true'>N</span>" in navan_html
    assert navan_html.count("class='tile'") == 2
    assert plain_html.count("class='tile'") == 1


def test_page_legacy_positional_constructor_and_link_only() -> None:
    ok_page = Page(200, "Connected", "All set.", "https://admin.example.com/allow")
    err_page = Page(400, "Not connected", "Expired.")

    ok_html = ok_page.html()
    err_html = err_page.html()

    assert "<h1>Connected</h1>" in ok_html
    assert "href='https://admin.example.com/allow'" in ok_html
    assert "class='btn btn-paper'" in ok_html
    assert "rel='noopener noreferrer'" in ok_html
    assert "class='node error'" in err_html
    assert "class='wire warn'" in err_html


@pytest.mark.parametrize(
    "bad_href",
    [
        "javascript:alert(1)",
        "JAVASCRIPT:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "vbscript:msgbox(1)",
        "//evil.example.com/phish",
        "/\\evil.example.com",
        "https://example.com/\ninjected",
        "ftp://files.example.com/a",
        "file:///etc/passwd",
        "atlas://evil",
        "atlas://connectors?x=1",
        "atlas://connectors/extra",
        "atlas://connectors#frag",
    ],
)
def test_page_blocks_unsafe_hrefs_across_action_link_and_return_href(bad_href: str) -> None:
    page = Page(
        200,
        "Check",
        "Body",
        bad_href,
        action=ActionLink("Click", bad_href),
        return_href=bad_href,
    )
    rendered = page.html()

    assert "<a " not in rendered
    assert "href=" not in rendered


def test_page_accepts_desktop_return_href_without_external_attrs() -> None:
    page = Page(
        200,
        "Google is ready",
        "priya@acme.com is connected. You can go back to Atlas.",
        kind="connected",
        eyebrow="Connected",
        provider="google",
        provider_name="Google",
        return_href="atlas://connectors",
    )
    rendered = page.html()

    assert "<a class='btn btn-primary' href='atlas://connectors'>Return to Atlas</a>" in rendered
    assert "target='_blank'" not in rendered
    assert "↗" not in rendered


def test_page_escapes_html_and_xss_in_every_field() -> None:
    payload = "<script>alert('x')</script>&\"'"
    page = Page(
        200,
        payload,
        payload,
        "https://example.com/?a=1&b='2'",
        kind="warning",
        eyebrow=payload,
        provider="custom",
        provider_name=payload,
        account=payload,
        granted=(payload,),
        missing=(payload,),
        callout_title=payload,
        callout_text=payload,
        details=(Detail(payload, payload),),
        action=ActionLink(payload, "https://example.com/?a=1&b='2'"),
        hint=payload,
    )
    rendered = page.html()

    assert "<script>" not in rendered
    assert "</script>" not in rendered
    assert "&lt;script&gt;" in rendered
    assert "href='https://example.com/?a=1&amp;b=&#x27;2&#x27;'" in rendered
    assert not re.search(r"\sstyle\s*=", rendered, re.IGNORECASE)


def test_standard_pages_preserve_contracts() -> None:
    expired = sign_in_return.EXPIRED.html()
    approved = sign_in_return.APPROVED.html()
    not_approved = sign_in_return.NOT_APPROVED.html()

    assert sign_in_return.EXPIRED.status == 400
    assert "Not connected" in expired
    assert "Sign-in link expired" in expired
    assert "This link expired or was already used. Start again from Atlas." in expired
    assert "class='node error'" in expired

    assert sign_in_return.APPROVED.status == 200
    assert "<h1>Approved</h1>" in approved
    assert (
        "Atlas is approved for your company. Your colleague can connect from Atlas now." in approved
    )
    assert "class='node'" in approved

    assert sign_in_return.NOT_APPROVED.status == 200
    assert "<h1>Not approved</h1>" in not_approved
    assert (
        "Atlas isn't approved for your company, so your colleague can't connect it yet."
        in not_approved
    )
    assert "Atlas is approved" not in not_approved
    assert "class='node warn'" in not_approved


def test_callback_route_uses_flow_client_and_omits_return_for_expired_and_admin(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import asyncio
    from urllib.parse import parse_qsl, urlsplit

    from atlas.store import db
    from tests.fakes.fake_microsoft import FakeMicrosoft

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

    desktop_started = asyncio.run(tracker.start("microsoft", back, client="desktop"))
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

    relayed_started = asyncio.run(tracker.start("microsoft", back, client="desktop"))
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

    web_started = asyncio.run(tracker.start("microsoft", back, client="web"))
    web_state = dict(parse_qsl(urlsplit(web_started.url).query))["state"]
    web_page = client.get("/oauth/callback", params={"code": "web-with-dist", "state": web_state})
    assert web_page.status_code == 200
    assert "<a class='btn btn-primary' href='/app'>Return to Atlas</a>" in web_page.text

    monkeypatch.setattr(self_hosted_web, "web_dist_dir", lambda: None)
    web_no_dist_started = asyncio.run(tracker.start("microsoft", back, client="web"))
    web_no_dist_state = dict(parse_qsl(urlsplit(web_no_dist_started.url).query))["state"]
    web_no_dist = client.get(
        "/oauth/callback", params={"code": "web-no-dist", "state": web_no_dist_state}
    )
    assert web_no_dist.status_code == 200
    assert "Return to Atlas" not in web_no_dist.text

    website_started = asyncio.run(tracker.start("microsoft", back, client="website"))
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
    from urllib.parse import parse_qsl, urlsplit

    import httpx

    from atlas.store import db
    from tests.fakes.fake_microsoft import FakeMicrosoft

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
        started = await tracker.start("microsoft", back, client=client_name)
        state = dict(parse_qsl(urlsplit(started.url).query))["state"]
        page = await tracker.finish(sign_ins.Returned(code="any", state=state))
        assert page.status == 502
        assert page.return_href == expected_href
        assert f"href='{expected_href}'" in page.html()

    admin_started = await tracker.start("microsoft", back, admin_link="ab" * 32, client="desktop")
    admin_state = dict(parse_qsl(urlsplit(admin_started.url).query))["state"]
    admin_page = await tracker.finish(sign_ins.Returned(code="any", state=admin_state))
    assert admin_page.status == 502
    assert admin_page.return_href == ""
    assert "Return to Atlas" not in admin_page.html()


def test_return_href_for_and_pages_use_flow_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tests.fakes.fake_microsoft import FakeMicrosoft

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


def test_connected_page_partial_scopes_and_admin_link_do_not_repeat_copy() -> None:
    user_flow = SignInFlow("google", "v", "http://localhost:8700/oauth/callback", 0.0, 3600.0)
    partial = sign_in_pages.connected_page(
        user_flow, "priya@acme.com", ["Calendar"], ["Gmail", "Drive"]
    )
    partial_html = partial.html()

    assert partial.text == "priya@acme.com is connected. You can go back to Atlas."
    assert "You didn't tick" not in partial.text
    assert (
        partial.callout_text
        == "You didn't tick Gmail, Drive, so Atlas can't use them; connect again and tick them if"
        " you want it to."
    )
    assert partial_html.count("You didn't tick") == 1

    admin_flow = SignInFlow(
        "stripe", "v", "https://atlas.example/oauth/callback", 0.0, 3600.0, admin_link="digest"
    )
    admin_page = sign_in_pages.connected_page(admin_flow, "finance@acme.com", [], [])
    admin_html = admin_page.html()

    assert (
        admin_page.text
        == "finance@acme.com is connected to your colleague's Atlas. You can close this page."
    )
    assert admin_page.hint == ""
    assert "class='foot-hint'" not in admin_html
    assert admin_html.count("You can close this") == 1


@pytest.mark.anyio
async def test_preset_mcp_finish_does_not_repeat_close_tab_hint() -> None:
    from urllib.parse import parse_qs, urlsplit

    import httpx

    from atlas.api.contracts.custom_mcp import McpStartParams
    from atlas.store import db
    from tests.fakes.fake_granola import granola
    from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
    from tests.fakes.mcp_own_address_vendors import n8n_at

    clock = MovableClock(datetime(2026, 10, 15, 12, 0, tzinfo=UTC))
    database = sqlite3.connect(":memory:", check_same_thread=False)
    db.migrate(database)

    preset_vendor = granola(clock, [])
    async with httpx.AsyncClient(transport=preset_vendor) as preset_http:
        preset_mcp = custom_mcp.HostedMcp(
            database=database,
            providers=Providers(custom_http=preset_http),
            clock=clock,
            profile="rowan",
        )
        started = await preset_mcp.start(
            McpStartParams(
                name="Granola",
                url="https://mcp.granola.ai/mcp",
                auth="oauth",
                preset_id="granola",
            ),
            clock().timestamp(),
            "http://127.0.0.1:8700",
        )
        assert started.authorization_url is not None
        code = preset_vendor.sign_in(
            started.authorization_url, VendorUser("priya@acme.com", name="Priya")
        )
        state = parse_qs(urlsplit(started.authorization_url).query)["state"][0]
        preset_page = await preset_mcp.finish(sign_ins.Returned(code=code, state=state))

    assert preset_page is not None
    preset_html = preset_page.html()
    assert preset_page.text == "You can close this tab and return to Atlas."
    assert preset_page.hint == ""
    assert "class='foot-hint'" not in preset_html
    assert preset_html.count("You can close this") == 1

    custom_vendor = FakeMcpVendor(clock, n8n_at("https://tools.example"))
    custom_vendor.add_tool("find_contact", {"name": "Priya"}, description="Find a contact")
    async with httpx.AsyncClient(transport=custom_vendor) as custom_http:
        user_mcp = custom_mcp.HostedMcp(
            database=database,
            providers=Providers(custom_http=custom_http),
            clock=clock,
            profile="rowan",
        )
        started_custom = await user_mcp.start(
            McpStartParams(
                name="Company CRM",
                url="https://tools.example/mcp-server/http",
                auth="oauth",
            ),
            clock().timestamp(),
            "http://127.0.0.1:8700",
        )
        assert started_custom.authorization_url is not None
        custom_code = custom_vendor.sign_in(
            started_custom.authorization_url, VendorUser("priya@acme.com", name="Priya")
        )
        custom_state = parse_qs(urlsplit(started_custom.authorization_url).query)["state"][0]
        custom_page = await user_mcp.finish(sign_ins.Returned(code=custom_code, state=custom_state))

    assert custom_page is not None
    assert custom_page.text == "Return to Atlas to choose tools and press Connect."
    assert custom_page.hint == "You can close this tab."


@pytest.mark.anyio
async def test_hosted_mcp_finish_sets_return_href_for_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from urllib.parse import parse_qs, urlsplit

    import httpx

    from atlas.api.contracts.custom_mcp import McpStartParams
    from atlas.store import db
    from tests.fakes.fake_granola import granola
    from tests.fakes.fake_mcp_vendor import VendorUser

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
    from urllib.parse import parse_qsl, urlsplit

    from atlas.api import auth
    from atlas.api.app import create_app
    from tests.api.rpc import Rpc
    from tests.fakes.fake_microsoft import FakeMicrosoft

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
