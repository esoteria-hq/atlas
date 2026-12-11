"""The website, served by the gateway at the server's own address
(docs/adr/2026-10-17-the-website-keeps-its-key-in-a-cookie.md): `GET /` is its page to a browser
signed in as a website Device and sends anyone else to sign in, and an invited guest with no Plan
whose free week hasn't started to the Plan's page, which sends them on to their invite's page to
start it (or, once they asked on a full server, shows the waiting list); `GET /web/<file>` is its
build (`bun run web:build`, packed into the release's `web/`), the app's code and nothing of the
user's, to anyone. The page goes out with a policy that lets it reach its own address alone, and
Stripe's card box once a publishable key is set
(docs/adr/2026-10-21-the-card-box-is-stripes-own-frame.md).
"""

import mimetypes
from collections.abc import Callable
from pathlib import Path
from urllib.parse import unquote, urlencode

from starlette.datastructures import Headers
from starlette.responses import FileResponse, RedirectResponse, Response
from starlette.types import Receive, Scope, Send

from atlas import sign_in_return
from atlas.gateway import browser
from atlas.gateway.accounts import Accounts
from atlas.gateway.plans import MANAGE
from atlas.gateway.settings import Settings

FILES = "/web/"
# Vite names each built asset by its contents, so one under assets/ never changes.
_FOR_GOOD = "public, max-age=31536000, immutable"
_A_WHILE = "public, max-age=300"
# Stripe's own list for its script and Payment Element (docs.stripe.com/security/guide, CSP).
_STRIPE_SCRIPT = "https://js.stripe.com https://*.js.stripe.com"
_STRIPE_FRAMES = f"{_STRIPE_SCRIPT} https://hooks.stripe.com"
_STRIPE_API = "https://api.stripe.com"
_STRIPE_IMAGES = "https://*.stripe.com"


def handles(scope: Scope) -> bool:
    return (
        scope["type"] == "http"
        and scope["method"] in ("GET", "HEAD")
        and (scope["path"] == "/" or scope["path"].startswith(FILES))
    )


class Website:
    def __init__(self, accounts: Accounts, root: Path, settings: Callable[[], Settings]) -> None:
        self._accounts = accounts
        self._root = root
        self._settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> int:
        response = self._page(scope) if scope["path"] == "/" else self._file(scope["path"])
        await response(scope, receive, send)
        return response.status_code

    def _page(self, scope: Scope) -> Response:
        key = browser.website_key(scope)
        device = self._accounts.device_for(key) if key else None
        if device is None or device.kind != "website":
            # Back here after signing in, with the ask kept (`?card=1`: the Mac app's card step).
            query = scope.get("query_string", b"").decode()
            after = f"?{urlencode({'next': f'/?{query}'})}" if query else ""
            return RedirectResponse(f"/sign-in{after}", status_code=303)
        if self._waiting_guest(device.account):
            # Not Start your Atlas and its price: the Plan's page shows how to start the week.
            return RedirectResponse(MANAGE, status_code=303)
        page = self._root / "web" / "index.html"
        if not page.is_file():
            return Response("The website isn't on this server.", status_code=404)
        public_url = sign_in_return.public_url(Headers(scope=scope)) or ""
        return FileResponse(
            page,
            media_type="text/html; charset=utf-8",
            headers={
                "Cache-Control": "no-cache",
                "Content-Security-Policy": _policy(
                    public_url, card_box=self._settings().publishable_key is not None
                ),
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "same-origin",
            },
        )

    def _waiting_guest(self, account_id: str) -> bool:
        """An invited guest with no Plan whose free week hasn't started."""
        guest = self._accounts.invites.guest(account_id)
        return (
            guest is not None
            and guest.started_at is None
            and self._accounts.plans.of(account_id) is None
        )

    def _file(self, path: str) -> Response:
        name = unquote(path.removeprefix(FILES))
        root = self._root.resolve()
        found = (root / name).resolve()
        if not name or not found.is_relative_to(root) or not found.is_file():
            return Response(status_code=404)
        kind = mimetypes.guess_type(found.name)[0] or "application/octet-stream"
        return FileResponse(
            found,
            media_type=kind,
            headers={
                "Cache-Control": _FOR_GOOD if name.startswith("assets/") else _A_WHILE,
                "X-Content-Type-Options": "nosniff",
            },
        )


def _policy(public_url: str, *, card_box: bool = False) -> str:
    """What the page may reach: its own address, its socket there, the sandboxed frames of pages
    Atlas made (blob:) and of Canvases (its own address, `atlas.api.canvas_pages`), forms posted
    here going on to Stripe's checkout, Stripe's card box when `card_box`, and nothing may frame
    it."""
    socket = public_url.replace("https://", "wss://", 1).replace("http://", "ws://", 1)
    scripts, frames, images, reach = (
        ["'self'"],
        ["'self'", "blob:"],
        ["'self'", "data:", "blob:"],
        ["'self'"],
    )
    if socket:
        reach.append(socket)
    if card_box:
        scripts.append(_STRIPE_SCRIPT)
        frames.append(_STRIPE_FRAMES)
        images.append(_STRIPE_IMAGES)
        reach.append(_STRIPE_API)
    return "; ".join(
        [
            "default-src 'self'",
            f"script-src {' '.join(scripts)}",
            "style-src 'self' 'unsafe-inline'",
            f"img-src {' '.join(images)}",
            "media-src 'self' blob:",
            f"frame-src {' '.join(frames)}",
            "worker-src 'self' blob:",
            f"connect-src {' '.join(reach)}",
            "frame-ancestors 'none'",
            "base-uri 'none'",
            # Continue to payment posts /plan/start, which redirects to Stripe's checkout.
            "form-action 'self' https://checkout.stripe.com",
        ]
    )
