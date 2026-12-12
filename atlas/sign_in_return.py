"""A sign-in's return from a provider: the address it comes back to, the routing state it
carries, and the page the user's browser shows; and the admin link, the other path that reaches a
profile without a user token.

The state is `v1.<profile>.<64 hex random>`, followed by `.<port>` for a sign-in coming back
through Esoteria's https page: the gateway reads the profile from it to forward the return, and
that profile accepts it only if it handed out this exact state, once, in the last 10 minutes
(docs/adr/2026-10-09-the-gateway-forwards-sign-in-returns.md). An admin link is
`/connect/<profile>.<64 hex random>`, forwarded the same way.
"""

import base64
import hashlib
import html
import os
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from starlette.types import Scope

PATH = "/oauth/callback"
# Where a sign-in through Esoteria's desktop app comes back (`loopback_return`).
LOOPBACK_PATH = "/"
ADMIN_LINK_PREFIX = "/connect/"
_STATE = re.compile(r"v1\.([a-z][a-z0-9-]{0,25})\.[0-9a-f]{64}(?:\.[0-9]{1,5})?")
_ADMIN_LINK = re.compile(r"([a-z][a-z0-9-]{0,25})\.[0-9a-f]{64}")


@dataclass(frozen=True)
class SignInReturn:
    """Where a sign-in comes back: the return address the provider is told, and, where that is
    Esoteria's https page (`through`), the engine's port the page sends the browser on to, which
    the sign-in's state carries."""

    address: str
    port: int | None = None


def public_url(headers: Mapping[str, str]) -> str | None:
    """Where the user's browser, and an app's sign-in server, reach this server: the host and
    scheme a reverse proxy saw (`X-Forwarded-Host`, or `Host` when `X-Forwarded-Proto` or
    `X-Forwarded-Prefix` is present, plus optional `X-Forwarded-Prefix`, the last hop of each;
    https when it names no scheme), else `ATLAS_PUBLIC_URL` if configured. None where no proxy
    names a host (development). `headers` are a request's, their names lowercase."""
    forwarded_host = _last_hop(headers.get("x-forwarded-host"))
    forwarded_proto = _last_hop(headers.get("x-forwarded-proto"))
    prefix = _last_hop(headers.get("x-forwarded-prefix")).rstrip("/")
    host = forwarded_host or (_last_hop(headers.get("host")) if (forwarded_proto or prefix) else "")
    if host:
        if prefix and not prefix.startswith("/"):
            prefix = "/" + prefix
        return f"{forwarded_proto or 'https'}://{host}{prefix}"
    configured = os.environ.get("ATLAS_PUBLIC_URL", "").strip().rstrip("/")
    if configured.startswith(("http://", "https://")) and urlsplit(configured).netloc:
        return configured
    return None


def own_app_return(public_url: str) -> str:
    """Where a sign-in through the user's own app comes back: the engine's address, its loopback
    host written `localhost`, the only http host the vendors take in a return address (Notion,
    HubSpot and Xero refuse `127.0.0.1`); an https address as it is."""
    parts = urlsplit(public_url)
    if parts.hostname not in {"127.0.0.1", "::1", "localhost"}:
        return public_url + PATH
    port = f":{parts.port}" if parts.port else ""
    return f"http://localhost{port}{PATH}"


def loopback_return(public_url: str, loopback: str) -> str:
    """Where a sign-in through Esoteria's desktop app comes back: the engine's port on the
    `loopback` host its vendor takes from a desktop app, with no path, written exactly as Google's
    desktop clients (`http://127.0.0.1:port`) and Microsoft's `http://localhost` registration
    expect it. The browser asks for it at the root (`LOOPBACK_PATH`)."""
    port = urlsplit(public_url).port
    return f"http://{loopback}:{port}" if port else f"http://{loopback}"


def through(public_url: str, address: str) -> SignInReturn:
    """A sign-in coming back through Esoteria's https page at `address`, which sends the browser
    on to the engine's root (`LOOPBACK_PATH`) at the port of `public_url`."""
    return SignInReturn(address, urlsplit(public_url).port)


def _last_hop(value: str | None) -> str:
    return value.split(",")[-1].strip() if value else ""


def mint_state(profile: str, port: int | None = None) -> str:
    """A fresh, unguessable state for a sign-in `profile` starts, carrying the engine's `port`
    for a sign-in that comes back through Esoteria's https page."""
    state = f"v1.{profile}.{secrets.token_hex(32)}"
    return f"{state}.{port}" if port is not None else state


def profile_of(state: str) -> str | None:
    """The profile a well-formed state names, or None."""
    match = _STATE.fullmatch(state)
    return match[1] if match else None


def mint_admin_link(profile: str) -> str:
    """A fresh, unguessable admin link's last part, `<profile>.<random>`, for `profile`."""
    return f"{profile}.{secrets.token_hex(32)}"


def admin_link_of(path: str) -> str | None:
    """The admin link a request path carries (its last part), when it is well formed; else None."""
    return _link_of(path, ADMIN_LINK_PREFIX)


# A share's address (`atlas.api.shares`): `/shared/<profile>.<random>`, as an admin link's is.
SHARE_PREFIX = "/shared/"


def profile_of_share(path: str) -> str | None:
    """The profile a share's address names, when it is well formed; else None."""
    link = _link_of(path, SHARE_PREFIX)
    return profile_of_admin_link(link) if link else None


def is_share(scope: Scope) -> bool:
    """A request for a share's page, which reaches its profile without a token."""
    return (
        scope["type"] == "http"
        and scope["method"] == "GET"
        and scope["path"].startswith(SHARE_PREFIX)
    )


def _link_of(path: str, prefix: str) -> str | None:
    if not path.startswith(prefix):
        return None
    token = path.removeprefix(prefix)
    return token if _ADMIN_LINK.fullmatch(token) else None


def profile_of_admin_link(token: str) -> str | None:
    """The profile a well-formed admin link names, or None."""
    match = _ADMIN_LINK.fullmatch(token)
    return match[1] if match else None


@dataclass(frozen=True)
class Page:
    """What the user's browser shows when a sign-in comes back, with a link to pass on when
    there is one (an IT admin's approval page)."""

    status: int
    heading: str
    text: str
    link: str | None = None

    def html(self) -> str:
        heading, text = html.escape(self.heading, quote=False), html.escape(self.text, quote=False)
        link = (
            f"<p><a href='{html.escape(self.link)}'>{html.escape(self.link, quote=False)}</a></p>"
            if self.link
            else ""
        )
        return (
            "<!doctype html><html><head><meta charset='utf-8'><title>Atlas</title>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            f"<style>{_STYLE}</style></head>"
            f"<body><h1>{heading}</h1><p>{text}</p>{link}</body></html>"
        )


def style_source(style: str) -> str:
    """The policy source that lets a browser apply exactly `style`, a page's `<style>`."""
    return f"'sha256-{base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()}'"


_STYLE = (
    "body{font-family:system-ui,sans-serif;max-width:32rem;margin:4rem auto;"
    "padding:0 1rem;color:#1a1a1a;overflow-wrap:anywhere}"
)

LOCKED_DOWN_PAGE_HEADERS = {
    "Content-Security-Policy": "; ".join(
        (
            "default-src 'none'",
            f"style-src {style_source(_STYLE)}",
            "form-action 'none'",
            "base-uri 'none'",
            "frame-ancestors 'none'",
        )
    ),
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}

EXPIRED = Page(
    400, "Not connected", "This link expired or was already used. Start again from Atlas."
)
APPROVED = Page(
    200,
    "Approved",
    "Atlas is approved for your company. Your colleague can connect from Atlas now.",
)
NOT_APPROVED = Page(
    200,
    "Not approved",
    "Atlas isn't approved for your company, so your colleague can't connect it yet.",
)
