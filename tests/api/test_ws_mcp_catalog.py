"""Catalog setup and access are enforced through the engine, including manually entered URLs."""

from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from atlas import config, paths, work_areas
from atlas.api.app import create_app
from atlas.hosted_mcp_catalog import presets
from atlas.integrations.providers import Providers
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_custom_mcp import Server
from tests.api.test_ws_custom_mcp import custom_rpc as custom_rpc
from tests.api.test_ws_custom_mcp import server as server
from tests.api.tool_runs import tool_output
from tests.fakes.clock import MovableClock
from tests.fakes.fake_granola import granola
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.mcp_own_address_vendors import n8n_at


def test_catalog_is_listed_but_switched_off_before_any_vendor_contact(
    custom_rpc: Rpc, server: Server
) -> None:
    config.serve_as("hosted")
    catalog = custom_rpc.call("mcp.catalog")["presets"]
    by_id = {p["id"]: p for p in catalog}
    assert len(catalog) == 218
    assert len({p["service_id"] for p in catalog}) == 208
    sentry = by_id["sentry"]
    assert sentry["name"] == "Sentry"
    assert sentry["url"] == "https://mcp.sentry.dev/mcp"
    assert sentry["auth"] == "oauth"
    for preset_id in ("sentry", "cloudflare", "vercel", "render", "contracko"):
        assert (by_id[preset_id]["offered"], by_id[preset_id]["problem"]) == (True, None)
    off_ids = (
        "gong",
        "mintlify-cursor-plugin--mintlify-admin",
        "workable",
        "greenhouse",
        "clerk",
        "tierzero",
        "launchdarkly--launchdarkly-ai-configs",
        "infobip-mcp--infobip-message",
        "infobip-mcp--infobip-observe",
    )
    for preset_id in off_ids:
        assert by_id[preset_id]["offered"] is False
        assert "switched off" in by_id[preset_id]["problem"]
    assert not {"github", "fireflies", "box", "antimetal"} & set(by_id)
    gong = by_id["gong"]
    for url in (
        gong["url"],
        gong["url"] + "?tools=all",
        "https://MCP.GONG.IO:443/old/../mcp/",
        "https://mcp.gong.io/%6dcp",
    ):
        with pytest.raises(RpcError, match="switched off"):
            custom_rpc.call("mcp.start", {"name": "By URL", "url": url, "auth": "oauth"})
    paths.config_file().write_text("hosted_mcp:\n  disabled: [sentry]\n")
    disabled_catalog = {p["id"]: p for p in custom_rpc.call("mcp.catalog")["presets"]}
    assert disabled_catalog["sentry"]["offered"] is False
    assert "switched off" in disabled_catalog["sentry"]["problem"]
    for url in (
        sentry["url"],
        sentry["url"] + "?tools=all",
        "https://MCP.SENTRY.DEV:443/old/../mcp/",
        "https://mcp.sentry.dev/%6dcp",
    ):
        with pytest.raises(RpcError, match="switched off"):
            custom_rpc.call("mcp.start", {"name": "By URL", "url": url, "auth": "oauth"})
    assert server.requests == []


def test_each_preset_says_its_business_category_as_the_engine_places_its_work(
    custom_rpc: Rpc,
) -> None:
    business = {p["id"]: p["business"] for p in custom_rpc.call("mcp.catalog")["presets"]}

    assert (business["buffer"], business["flexport"], business["sentry"]) == (
        "marketing",
        "operations",
        "engineering",
    )
    assert {p.id: work_areas.hosted_category(p) for p in presets()} == business


def test_granola_starts_switched_on_and_gong_stays_off_until_an_admin_switches_either(
    custom_rpc: Rpc, server: Server
) -> None:
    config.serve_as("hosted")

    def preset(preset_id: str) -> dict[str, Any]:
        return next(p for p in custom_rpc.call("mcp.catalog")["presets"] if p["id"] == preset_id)

    def start(preset_id: str, url: str) -> None:
        custom_rpc.call(
            "mcp.start", {"name": "Notes", "url": url, "preset_id": preset_id, "auth": "oauth"}
        )

    # docs/adr/2026-11-09-granola-starts-on.md
    assert (preset("granola")["offered"], preset("granola")["problem"]) == (True, None)
    assert preset("gong")["offered"] is False
    with pytest.raises(RpcError, match="Gong is switched off"):
        start("gong", "https://mcp.gong.io/mcp")
    paths.config_file().write_text("hosted_mcp:\n  disabled: [granola]\n")
    assert preset("granola")["offered"] is False
    with pytest.raises(RpcError, match="Granola is switched off"):
        start("granola", "https://mcp.granola.ai/mcp")
    assert server.requests == []


def test_the_catalog_says_which_apps_atlas_checks_for_notes_after_meetings(
    custom_rpc: Rpc,
) -> None:
    catalog = custom_rpc.call("mcp.catalog")["presets"]
    assert {p["id"] for p in catalog if p["checks_meeting_notes"]} == {"granola"}
    assert next(p for p in catalog if p["id"] == "render")["checks_meeting_notes"] is False


def test_a_local_engine_connects_granola_with_a_client_it_registers_itself(
    fake_openai: FakeOpenAI,
) -> None:
    clock = MovableClock(datetime(2026, 11, 9, 10, tzinfo=UTC))
    vendor = granola(clock, [])
    app = create_app(
        providers=Providers(custom_http=httpx.AsyncClient(transport=vendor)),
        openai=fake_openai.client(),
        clock=clock,
        learn_your_voice=False,
        run_briefs=False,
    )
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        pending = rpc.call(
            "mcp.start",
            {
                "name": "My notes",
                "url": "https://mcp.granola.ai/mcp",
                "preset_id": "granola",
                "auth": "oauth",
            },
        )
        url = str(pending["authorization_url"])
        code = vendor.sign_in(url, VendorUser("user@example.com", name="Dana"))
        state = parse_qs(urlsplit(url).query)["state"][0]
        callback = browser.get("/oauth/callback", params={"code": code, "state": state})
        assert callback.status_code == 200
        assert "You can close this tab and return to Atlas." in callback.text
        assert "choose tools" not in callback.text
        saved = rpc.call(
            "mcp.connect",
            {"attempt_id": pending["attempt_id"], "selected_tools": ["list_meetings"]},
        )["connection"]

    assert (saved["preset_id"], saved["state"]) == ("granola", "connected")
    [registered] = vendor.registrations
    assert registered.body["redirect_uris"] == [parse_qs(urlsplit(url).query)["redirect_uri"][0]]
    assert vendor.descriptions_read == []


def connect_render(rpc: Rpc, *, connection_id: str | None = None) -> dict[str, Any]:
    started = rpc.call(
        "mcp.start",
        {
            "name": "Production workspace",
            "url": "https://mcp.render.com/mcp",
            "auth": "bearer",
            "preset_id": "render",
            "token": "private-render-token",
            "connection_id": connection_id,
        },
    )
    return rpc.call(
        "mcp.connect", {"attempt_id": started["attempt_id"], "selected_tools": ["find_contact"]}
    )["connection"]


def test_enabled_catalog_connection_discovers_its_guide_and_reads_without_exposing_credentials(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    paths.config_file().write_text("hosted_mcp:\n  enabled: [render]\n")
    saved = connect_render(custom_rpc)
    assert saved["preset_id"] == "render"
    assert saved["auth"] == "bearer"
    found, _ = run_tool(
        fake_openai, custom_rpc, "SearchAppActions", {"app": "render", "query": "find contact"}
    )
    assert len(found["actions"]) == 1
    action = found["actions"][0]
    assert action["connection"] == saved["id"]
    assert action["usage_guide"] == {
        "name": "using-hosted-mcp-engineering",
        "file_path": "references/render.md",
    }
    guide, _ = run_tool(fake_openai, custom_rpc, "Skill", action["usage_guide"])
    assert "Render" in guide["content"]
    assert "workspace" in guide["content"]
    assert "private-render-token" not in str(found) + str(guide) + str(saved)
    fake_openai.reply(
        '{"kind":"read","summary":"Find contact Priya","targets":["Priya"]}',
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    result, _ = run_tool(
        fake_openai,
        custom_rpc,
        "RunAppAction",
        {
            "app": "render",
            "connection": saved["id"],
            "action": "find_contact",
            "arguments": {"name": "Priya"},
        },
    )
    assert result["response"] == {"name": "Priya"}
    assert all(
        r.headers.get("authorization") == "Bearer private-render-token" for r in server.requests
    )


def test_switching_off_a_connected_catalog_entry_removes_discovery_and_execution(
    custom_rpc: Rpc, server: Server, fake_openai: FakeOpenAI
) -> None:
    saved = connect_render(custom_rpc)
    pending = custom_rpc.call(
        "mcp.start",
        {
            "name": "Another account",
            "url": saved["url"],
            "auth": "bearer",
            "token": "another-private-token",
            "preset_id": "render",
        },
    )
    server.requests.clear()
    paths.config_file().write_text("hosted_mcp:\n  disabled: [render]\n")
    [current] = custom_rpc.call("mcp.list")["connections"]
    assert current["state"] == "unavailable"
    assert "switched off" in current["problem"]
    found, _ = run_tool(
        fake_openai, custom_rpc, "SearchAppActions", {"app": "custom_mcp", "query": "find"}
    )
    assert found["actions"] == []
    result, _ = run_tool(
        fake_openai,
        custom_rpc,
        "RunAppAction",
        {"app": "custom_mcp", "connection": saved["id"], "action": "find_contact"},
    )
    assert "error" in result
    with pytest.raises(RpcError, match="switched off"):
        custom_rpc.call("mcp.refresh", {"connection_id": saved["id"]})
    with pytest.raises(RpcError, match="switched off"):
        custom_rpc.call(
            "mcp.connect", {"attempt_id": pending["attempt_id"], "selected_tools": ["find_contact"]}
        )
    assert server.requests == []
    custom_rpc.call("mcp.remove", {"connection_id": saved["id"]})
    assert custom_rpc.call("mcp.list")["connections"] == []


def test_all_catalog_routes_have_valid_loadable_individual_internal_guides(custom_rpc: Rpc) -> None:
    catalog = custom_rpc.call("mcp.catalog")["presets"]
    skills = {s["name"]: s for s in custom_rpc.call("skill.list")["skills"]}
    assert len({s["category"] for s in catalog}) == 8
    for preset in catalog:
        name = "using-hosted-mcp-" + preset["category"]
        skill = skills[name]
        assert skill["enabled"] and skill["problem"] is None
        guide = custom_rpc.call(
            "skill.read", {"id": skill["id"], "file_path": "references/" + preset["id"] + ".md"}
        )
        assert preset["name"] in guide["content"]
        assert preset["url"] in guide["content"]
        assert "continuation cursor" in guide["content"]
        assert "not an authenticated account" in guide["content"]


class HeaderOnlyResponse(httpx.AsyncByteStream):
    def __aiter__(self) -> AsyncIterator[bytes]:
        return self

    async def __anext__(self) -> bytes:
        raise AssertionError("OAuth metadata discovery must not buffer a live MCP event stream.")


@pytest.mark.parametrize("event_stream", [False, True])
def test_catalog_oauth_callback_selection_and_refresh_through_scripted_provider_http(
    fake_openai: FakeOpenAI, event_stream: bool
) -> None:
    paths.config_file().write_text("hosted_mcp:\n  enabled: [sentry]\n")
    clock = MovableClock(datetime(2026, 10, 26, 10, tzinfo=UTC))
    vendor = replace(
        n8n_at("https://mcp.sentry.dev"),
        mcp_url="https://mcp.sentry.dev/mcp",
        resource="https://mcp.sentry.dev/mcp",
    )
    oauth = FakeMcpVendor(clock, vendor)
    oauth.add_tool("find_contact", {"name": "Priya"})

    async def respond(request: httpx.Request) -> httpx.Response:
        if event_stream and request.method == "GET" and request.url.path == "/mcp":
            return httpx.Response(
                401,
                headers={
                    "www-authenticate": 'Bearer resource_metadata="https://mcp.sentry.dev/'
                    '.well-known/oauth-protected-resource/mcp"'
                },
                stream=HeaderOnlyResponse(),
            )
        return await oauth.handle_async_request(request)

    app = create_app(
        providers=Providers(custom_http=httpx.AsyncClient(transport=httpx.MockTransport(respond))),
        openai=fake_openai.client(),
        clock=clock,
        learn_your_voice=False,
        run_briefs=False,
    )
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        pending = rpc.call(
            "mcp.start",
            {
                "name": "Engineering account",
                "url": "https://mcp.sentry.dev/mcp",
                "preset_id": "sentry",
                "auth": "oauth",
            },
        )
        assert pending["ready"] is False
        url = str(pending["authorization_url"])
        code = oauth.sign_in(url, VendorUser("priya@acme.com", name="Priya"))
        state = parse_qs(urlsplit(url).query)["state"][0]
        callback = browser.get("/oauth/callback", params={"code": code, "state": state})
        assert callback.status_code == 200
        assert "You can close this tab and return to Atlas." in callback.text
        assert "choose tools" not in callback.text
        assert rpc.call("mcp.list")["connections"] == []
        saved = rpc.call(
            "mcp.connect",
            {"attempt_id": pending["attempt_id"], "selected_tools": ["find_contact"]},
        )["connection"]
        assert saved["preset_id"] == "sentry"
        oauth.expire_access("priya@acme.com")
        refreshed = rpc.call("mcp.refresh", {"connection_id": saved["id"]})["connection"]
        assert refreshed["state"] == "connected"
        assert refreshed["tools"][0]["enabled"] is True
        assert len(oauth.refreshes) == 1


def test_catalog_identity_and_authentication_cannot_be_spoofed(
    custom_rpc: Rpc, server: Server
) -> None:
    paths.config_file().write_text("hosted_mcp:\n  enabled: [render]\n")
    for params in (
        {"url": "https://tools.example/mcp", "preset_id": "render", "auth": "bearer"},
        {"url": "https://mcp.render.com/mcp", "preset_id": "render", "auth": "anonymous"},
        {"url": "https://tools.example/mcp", "preset_id": "missing", "auth": "anonymous"},
    ):
        with pytest.raises(RpcError):
            custom_rpc.call("mcp.start", {"name": "Wrong identity", **params})
    assert server.requests == []


def test_connection_added_mid_conversation_is_discoverable_in_the_same_chat(
    custom_rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session = custom_rpc.call("session.create")["session_id"]
    fake_openai.reply("Ready.")
    custom_rpc.submit(session, "I will connect Render shortly.")
    paths.config_file().write_text("hosted_mcp:\n  enabled: [render]\n")
    saved = connect_render(custom_rpc)
    fake_openai.reply(
        ToolCall(
            "SearchAppActions", {"app": "render", "query": "find contact"}, call_id="new-connection"
        )
    )
    fake_openai.reply("Render is available.")
    custom_rpc.submit(session, "I connected it. Find the available contact tool.")
    found = tool_output(fake_openai, "new-connection")
    assert found["actions"][0]["connection"] == saved["id"]
    assert found["actions"][0]["usage_guide"]["file_path"] == "references/render.md"
