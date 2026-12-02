"""Hosted MCP authenticates per request; cookies never become shared account credentials."""

from http.cookiejar import Cookie, DefaultCookiePolicy
from urllib.request import Request

import httpx


class _NoCookies(DefaultCookiePolicy):
    def set_ok(self, cookie: Cookie, request: Request) -> bool:
        return False


def without_cookies(client: httpx.AsyncClient) -> httpx.AsyncClient:
    """Retain transport pooling, but never accept or forward another slot's session cookies."""
    client.cookies.clear()
    client.cookies.jar.set_policy(_NoCookies())
    return client
