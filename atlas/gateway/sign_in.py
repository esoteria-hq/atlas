"""Signing in to Atlas at the website: the page, the trip to Google or Microsoft, and back.

`GET /sign-in` is the page; `GET /sign-in/<provider>[?next=<path>]` sends the browser to the
provider with a state good once, for that browser alone (its `SIGN_IN_COOKIE`); `GET
/sign-in/return` takes it back, finds the Account the identity holds (by its subject, else the
email it first signs in with, else a new Account for that email) and makes the browser a website
Device, its key in `KEY_COOKIE`; `POST /sign-out` signs that Device out. Anyone with a verified
email gets in; what their Account may do is its Plan's to say
(docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md).
"""

import html
import logging
import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from urllib.parse import quote, urlencode

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response
from starlette.types import Receive, Scope, Send

from atlas import sign_in_return
from atlas.gateway import brand, browser, pages, settings
from atlas.gateway.accounts import WEBSITE_LIFETIME, Account, Accounts, SignIn
from atlas.gateway.openid import Identity, OpenId, Provider, SignInRefused

PAGE = "/sign-in"
RETURN = "/sign-in/return"
SIGN_OUT = "/sign-out"
KEY_COOKIE = browser.KEY_COOKIE
SIGN_IN_COOKIE = "__Host-atlas-sign-in"
_PROVIDER_PATH = re.compile(r"/sign-in/(google|microsoft)")
_LABELS = {"google": "Google", "microsoft": "Microsoft"}

log = logging.getLogger("atlas.gateway")


def handles(scope: Scope) -> bool:
    path = scope["path"]
    if scope["type"] != "http":
        return False
    if scope["method"] == "POST":
        return path == SIGN_OUT
    return scope["method"] == "GET" and (
        path in (PAGE, RETURN) or bool(_PROVIDER_PATH.fullmatch(path))
    )


class SignInPages:
    def __init__(
        self,
        accounts: Accounts,
        openid: OpenId,
        providers: Mapping[str, Provider],
        signed_out: Callable[[str], None],
        most_reps: Callable[[], int] = lambda: settings.read().most_reps,
    ):
        """`signed_out` is told each Device signed out here, so its open sockets close;
        `most_reps` is how many users' Atlases the server holds, for a Free plan's build."""
        self._accounts = accounts
        self._openid = openid
        self._providers = providers
        self._signed_out = signed_out
        self._most_reps = most_reps

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> int:
        request = Request(scope, receive)
        public_url = sign_in_return.public_url(Headers(scope=scope))
        if public_url is None:  # reached without Caddy: nowhere for a provider to come back to
            response: Response = Response(status_code=404)
        elif scope["path"] == PAGE:
            response = self._page(target=_local(request.query_params.get("next")))
        elif scope["path"] == RETURN:
            response = await self._return(request, public_url)
        elif scope["path"] == SIGN_OUT:
            response = self._sign_out(scope, public_url)
        else:
            response = await self._start(request, public_url)
        await response(scope, receive, send)
        return response.status_code

    def _page(
        self, status: int = 200, notice: str | None = None, target: str = "/"
    ) -> HTMLResponse:
        return HTMLResponse(page(list(self._providers), notice, target), status_code=status)

    async def _start(self, request: Request, public_url: str) -> Response:
        provider = self._providers.get(request.url.path.removeprefix("/sign-in/"))
        if provider is None:
            # One not set up here (the app's Welcome offers both): the page, with those that are.
            target = _local(request.query_params.get("next"))
            after = "" if target == "/" else "?" + urlencode({"next": target})
            return RedirectResponse(f"{PAGE}{after}", status_code=303)
        secret, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        target = _local(request.query_params.get("next"))
        state = self._accounts.start_sign_in(secret, SignIn(provider.name, nonce, verifier, target))
        url = await self._openid.authorize_url(
            provider, redirect_uri=public_url + RETURN, state=state, nonce=nonce, verifier=verifier
        )
        response = RedirectResponse(url, status_code=302)
        response.set_cookie(
            SIGN_IN_COOKIE, secret, max_age=600, secure=True, httponly=True, samesite="lax"
        )
        return response

    async def _return(self, request: Request, public_url: str) -> Response:
        params = request.query_params
        started = self._accounts.finish_sign_in(
            params.get("state", ""), request.cookies.get(SIGN_IN_COOKIE)
        )
        provider = self._providers.get(started.provider) if started else None
        if started is None or provider is None or "code" not in params:
            return self._ended(400, "That sign-in expired. Start again.")
        try:
            identity = await self._openid.identity(
                provider,
                code=params["code"],
                redirect_uri=public_url + RETURN,
                verifier=started.verifier,
                nonce=started.nonce,
            )
        except SignInRefused as refused:
            log.warning("sign-in with %s refused: %s", provider.name, refused)
            return self._ended(400, f"{_LABELS[provider.name]} didn't sign you in. Start again.")
        account, refusal = self._account(identity)
        if account is None:
            return self._ended(403, refusal)
        self._accounts.record_sign_in(account.id, identity.issuer, identity.subject, identity.name)
        self._give_free_plan(account)
        _, key = self._accounts.add_device(
            account.id, "website", browser.label(request.headers.get("user-agent", ""))
        )
        response = RedirectResponse(started.next, status_code=303)
        response.set_cookie(
            KEY_COOKIE,
            key,
            max_age=int(WEBSITE_LIFETIME),
            secure=True,
            httponly=True,
            samesite="lax",
        )
        response.delete_cookie(SIGN_IN_COOKIE, secure=True, httponly=True, samesite="lax")
        return response

    def _account(self, identity: Identity) -> tuple[Account | None, str]:
        """The Account `identity` holds, a new one for its email, else why not, in the words the
        page shows."""
        held = self._accounts.account_for_subject(identity.issuer, identity.subject)
        if held is not None:
            return held, ""
        label = _LABELS[identity.issuer]
        if identity.email is None:
            return (
                None,
                f"{label} didn't confirm your email address, so Atlas can't tell who you are.",
            )
        known = self._accounts.account_for_email(identity.email)
        if known is None:
            return self._accounts.make_account(identity.email), ""
        if known.issuer is not None:
            first = _LABELS.get(known.issuer, known.issuer)
            return None, (
                f"{identity.email} signs in to Atlas with the {first} account it first used."
            )
        return known, ""

    def _give_free_plan(self, account: Account) -> None:
        """An email Esoteria gave a Free plan before it signed in gets it now, and its Atlas
        built (or a place on the waiting list)."""
        if account.email is None:
            return
        given, until = self._accounts.plans.take_from_guest_list(account.email)
        if given:
            self._accounts.plans.give_free(account.id, until)
            self._accounts.jobs.build_or_wait(account.id, self._most_reps())

    def _sign_out(self, scope: Scope, public_url: str) -> Response:
        if not browser.same_site(scope, public_url):
            return Response(status_code=403)
        key = browser.website_key(scope)
        device = self._accounts.device_for(key) if key else None
        if device is not None and self._accounts.sign_out(device.account, device.id):
            self._signed_out(device.id)
        response = RedirectResponse(PAGE, status_code=303)
        response.delete_cookie(KEY_COOKIE, secure=True, httponly=True, samesite="lax")
        return response

    def _ended(self, status: int, notice: str) -> HTMLResponse:
        response = self._page(status, notice)
        response.delete_cookie(SIGN_IN_COOKIE, secure=True, httponly=True, samesite="lax")
        return response


def page(providers: list[str], notice: str | None, target: str = "/") -> str:
    """The sign-in page: Continue with each provider set up here, on to `target` after, and why
    the last try failed."""
    told = f"<p class='notice'>{html.escape(notice, quote=False)}</p>" if notice else ""
    return pages.frame("Sign in", _BODY.format(notice=told, buttons=buttons(providers, target)))


def buttons(providers: Sequence[str], target: str = "/") -> str:
    """Continue with each provider set up here, on to `target` after; else that none is."""
    after = "" if target == "/" else "?" + urlencode({"next": target})
    made = "".join(
        f"<a class='button provider' href='{html.escape(f'/sign-in/{name}{after}')}'>"
        f"{_MARKS[name]}<span>Continue with {_LABELS[name]}</span></a>"
        for name in providers
        if name in _LABELS
    )
    return made or _NONE


def _local(target: str | None) -> str:
    """Where to go after signing in: a path on this site, else the website's start."""
    if target and target.startswith("/") and not target.startswith(("//", "/\\")):
        return quote(target, safe="/?&=#%-._~+:@!$'()*,;")
    return "/"


_NONE = "<p class='notice'>Signing in isn't set up on this server yet.</p>"
_MARKS = {"google": brand.GOOGLE, "microsoft": brand.MICROSOFT}
_BODY = """<div class='centered'>
<h1>Sign in to Atlas</h1>
<p>Use your work account. New here? This sets you up.</p>
{notice}{buttons}
<p class='small'>By continuing you agree to the <a href='https://esoteria.ai/terms.html'>Terms</a>
and the <a href='https://esoteria.ai/privacy.html'>Privacy policy</a>.</p>
</div>"""
