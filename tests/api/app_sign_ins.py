"""Connecting an app of the apps table that signs in through its MCP server the way the user
does: Connect on its tile, Allow on the app's page (`FakeMcpVendor.sign_in`), then the sign-in's
return."""

from urllib.parse import parse_qsl, urlsplit

from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser


def start(rpc: Rpc, app: str) -> str:
    """Press Connect on the app's tile: the page the user's browser opens."""
    return rpc.call("connection.start", {"provider": app})["url"]


def query(url: str) -> dict[str, str]:
    return dict(parse_qsl(urlsplit(url).query))


def connect_app(rpc: Rpc, browser: TestClient, fake: FakeMcpVendor, user: VendorUser) -> str:
    """Connect `user` through the app's page; the page the browser comes back to, as text."""
    url = start(rpc, fake.vendor.app)
    code = fake.sign_in(url, user)
    return browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]}).text
