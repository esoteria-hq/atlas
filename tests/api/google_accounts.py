"""Connecting the fake Google's and Microsoft's accounts the way the user does: Connect, then the
sign-in's return."""

from urllib.parse import parse_qsl, urlsplit

from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft


def consent_query(rpc: Rpc) -> dict[str, str]:
    """Press Connect Google: the consent page's query parameters."""
    url: str = rpc.call("connection.start", {"provider": "google"})["url"]
    return dict(parse_qsl(urlsplit(url).query))


def sign_in(rpc: Rpc, browser: TestClient, code: str) -> str:
    """Start Connect Google, come back from the consent page with `code`; the page's text."""
    state = consent_query(rpc)["state"]
    return browser.get("/oauth/callback", params={"code": code, "state": state}).text


def connect_google(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    address: str,
    *,
    name: str = "",
    scopes: list[str] | None = None,
) -> str:
    """Connect `address` with what Connect Google asks for, or with the `scopes` given; its
    connection id."""
    code = f"code-for-{address}"
    fake_google.accept_code(code, address, name=name, scopes=scopes)
    sign_in(rpc, browser, code)
    connections = rpc.call("connection.list")["connections"]
    return next(c["id"] for c in connections if c["address"] == address.lower())


def connect_microsoft(
    rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft, address: str, *, name: str = ""
) -> str:
    """Connect `address` at Microsoft with every product; its connection id."""
    code = f"ms-code-for-{address}"
    fake_microsoft.accept_code(code, address, name=name)
    url: str = rpc.call("connection.start", {"provider": "microsoft"})["url"]
    state = dict(parse_qsl(urlsplit(url).query))["state"]
    browser.get("/oauth/callback", params={"code": code, "state": state})
    connections = rpc.call("connection.list")["connections"]
    return next(
        c["id"]
        for c in connections
        if c["address"] == address.lower() and c["provider"] == "microsoft"
    )
