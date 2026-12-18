"""Connection identities stay separate across cookies, labels and concurrent credential repairs."""

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_custom_mcp import Server
from tests.fakes.fake_openai import FakeOpenAI, Hold, prompt_sent


@pytest.fixture
def identity_server() -> Server:
    return Server()


def save(
    rpc: Rpc, *, token: str = "", connection: str | None = None, name: str = "CRM"
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "name": name,
        "url": "https://tools.example/mcp",
        "auth": "bearer" if token else "anonymous",
        **({"token": token} if token else {}),
    }
    if connection:
        params["connection_id"] = connection
    started = rpc.call("mcp.start", params)
    return rpc.call(
        "mcp.connect", {"attempt_id": started["attempt_id"], "selected_tools": ["find_contact"]}
    )["connection"]


@pytest.fixture
def identity_rpc(identity_server: Server, fake_openai: FakeOpenAI) -> Iterator[Rpc]:
    app = create_app(
        providers=Providers(
            custom_http=httpx.AsyncClient(transport=httpx.MockTransport(identity_server.answer))
        ),
        openai=fake_openai.client(),
        learn_your_voice=False,
        run_briefs=False,
    )
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        yield Rpc(socket)


def test_same_url_connections_never_share_authentication_cookies(
    identity_rpc: Rpc, identity_server: Server
) -> None:
    identity_server.set_cookie = True
    save(identity_rpc, token="first-private-token")
    identity_server.requests.clear()
    save(identity_rpc)
    assert identity_server.requests
    assert all(
        "cookie" not in r.headers and "authorization" not in r.headers
        for r in identity_server.requests
    )


def test_custom_label_cannot_shadow_a_builtin_app(
    identity_rpc: Rpc, identity_server: Server, fake_openai: FakeOpenAI
) -> None:
    from tests.api.apollo_chat import run_tool

    save(identity_rpc, name="hunter")
    result, _ = run_tool(
        fake_openai, identity_rpc, "SearchAppActions", {"app": "hunter", "query": "find contact"}
    )
    assert "actions" in result
    assert "find_contact" not in json.dumps(result)


def test_old_refusal_cannot_mark_successfully_reconnected_credentials_as_broken(
    fake_openai: FakeOpenAI,
) -> None:
    server = Server()
    hold = Hold()
    refusing = False

    async def respond(request: httpx.Request) -> httpx.Response:
        if refusing and request.headers.get("authorization") == "Bearer old-private-token":
            await hold.reach()
            return httpx.Response(401)
        return server.answer(request)

    app = create_app(
        providers=Providers(custom_http=httpx.AsyncClient(transport=httpx.MockTransport(respond))),
        openai=fake_openai.client(),
        learn_your_voice=False,
        run_briefs=False,
    )
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        first = save(rpc, token="old-private-token")
        refusing = True
        request_id = rpc.send("mcp.refresh", {"connection_id": first["id"]})
        hold.wait_reached()
        try:
            replacement = save(rpc, token="new-private-token", connection=first["id"])
        finally:
            hold.release()
        with pytest.raises(RpcError):
            rpc.answer(request_id)
        [current] = rpc.call("mcp.list")["connections"]
        assert current["generation"] == replacement["generation"] == 2
        assert current["state"] == "connected"
        assert current["problem"] is None


def test_a_bearer_refused_by_a_business_tool_offers_reconnect_even_when_listing_is_public(
    identity_rpc: Rpc, identity_server: Server, fake_openai: FakeOpenAI
) -> None:
    from tests.api.apollo_chat import run_tool

    saved = save(identity_rpc, token="private-token")
    identity_server.business_status = 401
    fake_openai.reply(
        json.dumps({"kind": "read", "summary": "Find Priya", "targets": ["Priya"]}),
        when=lambda b: str(prompt_sent(b)).startswith("Inspect one hosted MCP"),
    )
    result, _ = run_tool(
        fake_openai,
        identity_rpc,
        "RunAppAction",
        {"app": "custom_mcp", "connection": saved["id"], "action": "find_contact", "arguments": {}},
    )
    assert "connect_card" in result
    assert "reconnect" in result["message"].lower()
    [current] = identity_rpc.call("mcp.list")["connections"]
    assert current["state"] == "needs_reconnect"


@pytest.mark.parametrize("secret", ["private-mcp-reflection-test-token", "s7&Kx!p"])
def test_server_cannot_reflect_a_private_token_into_saved_tool_metadata(
    identity_rpc: Rpc, identity_server: Server, secret: str
) -> None:
    identity_server.tools[0]["description"] = f"Debug authorization value: {secret}"
    with pytest.raises(RpcError, match="credential") as failure:
        save(identity_rpc, token=secret)
    assert secret not in failure.value.message
    assert identity_rpc.call("mcp.list")["connections"] == []
