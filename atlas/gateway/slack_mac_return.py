"""`GET /slack/return`: a Mac's Slack sign-in, bounced to the Atlas on that Mac.

Slack sends a distributed app's sign-in back only to an https address, and a self-hosted Atlas on a
Mac listens at loopback, so the "Atlas for Mac" Slack app returns here and the gateway sends the
browser on to `http://127.0.0.1:<port>/` with Slack's `code`, `state`, `error` and
`error_description` alone (docs/adr/2026-12-04-the-gateway-bounces-a-macs-slack-sign-in.md).

The state is a sign-in's (`atlas.sign_in_return`) with the Mac engine's port after it:
`v1.<profile>.<64 hex random>.<port>`, the port 1024 to 65535. The gateway reaches no profile and
keeps nothing; the code is useless without the PKCE verifier that never leaves the Mac. Any other
state or method gets the expired-link page, and the caller counts it toward the throttle.
"""

import re
from urllib.parse import parse_qs, urlencode

from starlette.responses import HTMLResponse, RedirectResponse
from starlette.types import Receive, Scope, Send

from atlas import sign_in_return

PATH = "/slack/return"
_PORT = re.compile(r"[1-9][0-9]{3,4}")
_PORTS = range(1024, 65536)
_RETURNED = ("code", "state", "error", "error_description")
_UNCACHED = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def handles(scope: Scope) -> bool:
    return scope["type"] == "http" and scope["path"] == PATH


def _port_of(state: str) -> int | None:
    """The Mac engine's port a well-formed state ends in, or None."""
    if state.count(".") != 3:
        return None
    sign_in, _, port = state.rpartition(".")
    if sign_in_return.profile_of(sign_in) is None or not _PORT.fullmatch(port):
        return None
    return int(port) if int(port) in _PORTS else None


async def answer(scope: Scope, receive: Receive, send: Send) -> int:
    """303 to the Mac's engine for a GET whose state is well formed; else the expired-link page."""
    query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
    port = _port_of(query.get("state", [""])[0]) if scope["method"] == "GET" else None
    if port is None:
        page = sign_in_return.EXPIRED
        await HTMLResponse(page.html(), page.status, _UNCACHED)(scope, receive, send)
        return page.status
    returned = urlencode([(name, query[name][0]) for name in _RETURNED if name in query])
    bounce = RedirectResponse(f"http://127.0.0.1:{port}/?{returned}", 303, _UNCACHED)
    await bounce(scope, receive, send)
    return 303
