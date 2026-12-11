"""A website Device's requests: its key in a cookie, and only from the website itself.

A browser sends the cookie with any request to the website's address, wherever the page that
made it came from, so every request that changes something and every socket carrying it must
come from the website (`Origin` the website's own, `Sec-Fetch-Site` same-origin when sent)
(docs/adr/2026-10-17-the-website-keeps-its-key-in-a-cookie.md).
"""

from http.cookies import CookieError, SimpleCookie

from starlette.datastructures import Headers
from starlette.types import Scope

KEY_COOKIE = "__Host-atlas"
# The Set-Cookie that takes a website key out of the browser.
CLEARED = f"{KEY_COOKIE}=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Lax"
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def website_key(scope: Scope) -> str | None:
    """The website Device's key the request's cookie carries, or None."""
    header = Headers(scope=scope).get("cookie")
    if not header:
        return None
    cookies = SimpleCookie()
    try:
        cookies.load(header)
    except CookieError:
        return None
    morsel = cookies.get(KEY_COOKIE)
    return morsel.value if morsel and morsel.value else None


def needs_same_site(scope: Scope) -> bool:
    """Whether the request may act, so must come from the website: a socket, or a method that
    changes something."""
    return scope["type"] == "websocket" or scope.get("method", "GET") not in _SAFE_METHODS


def same_site(scope: Scope, public_url: str | None) -> bool:
    """Whether the request comes from a page of the website at `public_url`."""
    headers = Headers(scope=scope)
    fetched_from = headers.get("sec-fetch-site")
    return (
        public_url is not None
        and headers.get("origin") == public_url
        and fetched_from in (None, "same-origin")
    )


def label(user_agent: str) -> str:
    """What the Devices list calls a browser: its name and computer, as its User-Agent says."""
    name = next(
        (
            shown
            for marker, shown in (
                ("Edg/", "Edge"),
                ("Firefox/", "Firefox"),
                ("Chrome/", "Chrome"),
                ("Safari/", "Safari"),
            )
            if marker in user_agent
        ),
        "A browser",
    )
    computer = next(
        (
            shown
            for marker, shown in (
                ("iPhone", "an iPhone"),
                ("iPad", "an iPad"),
                ("Android", "an Android phone"),
                ("Macintosh", "a Mac"),
                ("Windows", "Windows"),
                ("CrOS", "a Chromebook"),
                ("Linux", "Linux"),
            )
            if marker in user_agent
        ),
        None,
    )
    return f"{name} on {computer}" if computer else name
