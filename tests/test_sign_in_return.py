"""Reverse-proxy subpath prefixes stay intact in sign-in return URLs and WebSocket addresses."""

import base64
import hashlib
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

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


def test_callback_route_guards_return_to_atlas_for_relayed_and_admin_pages(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from atlas.store import db

    database = sqlite3.connect(":memory:", check_same_thread=False)
    db.migrate(database)
    app = FastAPI()
    tracker = sign_ins.SignIns(
        database=database,
        providers=Providers(),
        profile="rowan",
        clock=MovableClock(datetime(2026, 10, 15, 12, 0, tzinfo=UTC)),
    )
    sign_ins.add_sign_in_routes(app, tracker)
    client = TestClient(app)

    monkeypatch.setattr(self_hosted_web, "web_dist_dir", lambda: None)
    without_web = client.get("/oauth/callback")
    assert without_web.status_code == 400
    assert "Return to Atlas" not in without_web.text

    monkeypatch.setattr(self_hosted_web, "web_dist_dir", lambda: tmp_path)
    normal = client.get("/oauth/callback")
    assert normal.status_code == 400
    assert "href='/app'" in normal.text
    assert "Return to Atlas" in normal.text

    relayed = client.get("/oauth/callback", headers={"Authorization": "Bearer relay-tok"})
    assert relayed.status_code == 400
    assert "href='/app'" not in relayed.text
    assert "Return to Atlas" not in relayed.text

    approved = client.get("/oauth/callback", params={"admin_consent": "True"})
    assert approved.status_code == 200
    assert "href='/app'" not in approved.text
    assert "Return to Atlas" not in approved.text

    not_approved = client.get(
        "/oauth/callback", params={"admin_consent": "True", "error": "consent_required"}
    )
    assert not_approved.status_code == 200
    assert "href='/app'" not in not_approved.text
    assert "Return to Atlas" not in not_approved.text


def test_with_web_return_attaches_only_for_non_relayed_user_pages(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(self_hosted_web, "web_dist_dir", lambda: tmp_path)
    user_flow = SignInFlow("google", "v", "http://localhost:8700/oauth/callback", 0.0, 3600.0)
    admin_flow = SignInFlow(
        "stripe", "v", "https://atlas.example/oauth/callback", 0.0, 3600.0, admin_link="digest"
    )

    normal = sign_in_pages.with_web_return(
        sign_in_pages.connected_page(user_flow, "priya@acme.com", ["Gmail"], [])
    )
    assert normal.return_href == "/app"
    assert "href='/app'" in normal.html()

    relayed = sign_in_pages.with_web_return(
        sign_in_pages.connected_page(user_flow, "priya@acme.com", ["Gmail"], []),
        relayed=True,
    )
    assert relayed.return_href is None
    assert "Return to Atlas" not in relayed.html()

    for external_page in (
        sign_in_return.APPROVED,
        sign_in_return.NOT_APPROVED,
        sign_in_pages.connected_page(admin_flow, "finance@acme.com", [], []),
    ):
        wrapped = sign_in_pages.with_web_return(external_page)
        assert wrapped.return_href == ""
        assert "Return to Atlas" not in wrapped.html()
        assert "href='/app'" not in wrapped.html()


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
