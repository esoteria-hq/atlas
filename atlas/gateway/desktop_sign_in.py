"""Atlas Cloud sign-in via the system browser (RFC 8252): PKCE bound to the desktop loopback
address or the registered iPhone callback.

`GET /desktop/authorize?challenge=&return=&state=&name=`: a browser not signed in to the website
signs in first and comes back; then the user says yes for that device. `POST
/desktop/authorize` (from the website alone) sends the browser to the app's `return`
with a one-time code and the app's `state`. `POST /desktop/token` (the app, with `code`,
`verifier` and `return`) trades it, once, within five minutes, for the app's Device key
(docs/adr/2026-10-17-accounts-and-a-key-per-device.md). An invited guest's
free week starts at that trade (`atlas.gateway.invites`).
"""

import base64
import hashlib
import html
import re
import secrets
from collections.abc import Callable
from urllib.parse import urlencode

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.types import Receive, Scope, Send

from atlas import sign_in_return
from atlas.gateway import browser, pages, settings
from atlas.gateway.accounts import Accounts, DesktopCode, Device

AUTHORIZE = "/desktop/authorize"
TOKEN = "/desktop/token"
_IPHONE = "ai.esoteria.atlas:/oauth/callback"
_VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")  # RFC 7636 §4.1
_CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}")
_LOOPBACK = re.compile(r"http://(127\.0\.0\.1|\[::1\]):(\d{1,5})(/[A-Za-z0-9._~/-]*)?")
_FORM_BYTES = 4096


def handles(scope: Scope) -> bool:
    return scope["type"] == "http" and (scope["path"], scope["method"]) in (
        (AUTHORIZE, "GET"),
        (AUTHORIZE, "POST"),
        (TOKEN, "POST"),
    )


# The providers the app may name, to sign in with straight away.
_PROVIDERS = frozenset({"google", "microsoft"})


class DesktopSignIn:
    def __init__(
        self,
        accounts: Accounts,
        most_users: Callable[[], int] = lambda: settings.read().most_reps,
    ) -> None:
        """`most_users` is how many users' Atlases the server holds, for a guest's build."""
        self._accounts = accounts
        self._most_users = most_users

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> int:
        request = Request(scope, receive)
        if scope["path"] == TOKEN:
            response = await self._trade(request)
        elif scope["method"] == "GET":
            response = self._ask(request, scope)
        else:
            response = await self._yes(request, scope)
        response.headers["Cache-Control"] = "no-store"
        await response(scope, receive, send)
        return response.status_code

    def _ask(self, request: Request, scope: Scope) -> Response:
        asked = _asked({k: [v] for k, v in request.query_params.items()})
        if asked is None:
            return pages.page(
                "Can't sign in", "<p>That sign-in link isn't one Atlas made.</p>", 400
            )
        device = self._website_device(scope)
        if device is None:
            # The app's Continue with Google or Microsoft goes straight to that provider.
            target = f"{AUTHORIZE}?{request.url.query}"
            named = request.query_params.get("provider")
            page = f"/sign-in/{named}" if named in _PROVIDERS else "/sign-in"
            return RedirectResponse(f"{page}?" + urlencode({"next": target}), status_code=303)
        account = self._accounts.account(device.account)
        who = html.escape(account.email if account and account.email else "you", quote=False)
        name = html.escape(asked["name"], quote=False)
        hidden = "".join(
            f"<input type='hidden' name='{k}' value='{html.escape(v)}'>" for k, v in asked.items()
        )
        return pages.page(
            "Sign in on iPhone" if asked["return"] == _IPHONE else "Sign in on this computer",
            f"<h1>Sign in to Atlas on {name}?</h1>"
            f"<p>The Atlas app on {name} will work as {who}.</p>"
            f"<form method='post' action='{AUTHORIZE}'>{hidden}"
            "<button class='button' type='submit'>Sign in</button></form>"
            "<p class='small'>Didn't start this from the Atlas app? Close this tab.</p>",
        )

    async def _yes(self, request: Request, scope: Scope) -> Response:
        public_url = sign_in_return.public_url(Headers(scope=scope))
        if not browser.same_site(scope, public_url):
            return Response(status_code=403)
        asked = _asked(await pages.form(request, _FORM_BYTES) or {})
        device = self._website_device(scope)
        if asked is None or device is None:
            return pages.page("Can't sign in", "<p>Start again from the Atlas app.</p>", 400)
        code = self._accounts.make_desktop_code(
            DesktopCode(device.account, asked["challenge"], asked["return"], asked["name"])
        )
        query = urlencode({"code": code, "state": asked["state"]})
        return RedirectResponse(f"{asked['return']}?{query}", status_code=303)

    async def _trade(self, request: Request) -> Response:
        form = await pages.form(request, _FORM_BYTES) or {}
        code, verifier, back = (form.get(k, [""])[0] for k in ("code", "verifier", "return"))
        made = self._accounts.take_desktop_code(code) if code else None
        if (
            made is None
            or made.return_to != back
            or not _VERIFIER.fullmatch(verifier)
            or not secrets.compare_digest(_s256(verifier), made.challenge)
        ):
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        device, key = self._accounts.add_device(
            made.account,
            "desktop",
            made.label,
            platform="ios" if made.return_to == _IPHONE else None,
        )
        # An invited guest's free week starts at their first sign-in to the app.
        self._accounts.invites.start(made.account, self._most_users())
        return JSONResponse({"key": key, "device_id": device.id})

    def _website_device(self, scope: Scope) -> Device | None:
        key = browser.website_key(scope)
        device = self._accounts.device_for(key) if key else None
        return device if device is not None and device.kind == "website" else None


def _asked(fields: dict[str, list[str]]) -> dict[str, str] | None:
    """The app's ask as the link or form carries it; None when any part isn't the app's."""
    asked = {k: fields.get(k, [""])[0] for k in ("challenge", "return", "state", "name")}
    loopback = _LOOPBACK.fullmatch(asked["return"])
    if (
        not _CHALLENGE.fullmatch(asked["challenge"])
        or (asked["return"] != _IPHONE and (loopback is None or not 1 <= int(loopback[2]) <= 65535))
        or not 1 <= len(asked["state"]) <= 200
        or not 1 <= len(asked["name"].strip()) <= 100
    ):
        return None
    asked["name"] = asked["name"].strip()
    return asked


def _s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
