"""The gateway app (one per server): checks a Device's key and its Account's Plan, then proxies
to that Account's profile.

A Device's key (`atlas.gateway.accounts`) reaches its profile carrying the profile's own token and
the Device's id (`atlas.gateway.credentials`): a desktop's as its bearer, a website's in its
cookie, from the website alone (`atlas.gateway.browser`), and only while the Account's Plan is good
and its profile built (`atlas.gateway.plans`); otherwise 402 says why, so the app shows Start your
plan, Setting up or Plan ended rather than signing the user out
(docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md). The shared key a
profile was set up with before Devices, in the registry, still reaches it until retired. Signing in
at the website (`atlas.gateway.sign_in`) is the gateway's own and reaches no profile.

It listens on a Unix socket only Caddy can open, so the last `X-Forwarded-For` hop is the real
client (docs/adr/2026-10-09-profiles-listen-on-unix-sockets.md). It never reads profile data.
These paths go without a token: a sign-in's return (`GET /oauth/callback`), forwarded to the
profile its state names (docs/adr/2026-10-09-the-gateway-forwards-sign-in-returns.md), or posted
back (`POST`, Copper's), which the gateway sends on as that GET and nothing else
(docs/adr/2026-10-12-a-sign-in-return-posted-back-is-sent-on-as-a-get.md); a Mac's Slack
sign-in (`GET /slack/return`, `atlas.gateway.slack_mac_return`), bounced to the Atlas on that Mac
and reaching no profile, a bad one getting the expired-link page and counting toward the
throttle (docs/adr/2026-12-04-the-gateway-bounces-a-macs-slack-sign-in.md); an admin link
(`GET /connect/<profile>.<random>`), forwarded to the profile it names; a registered
Linear event route, which names one profile and connection that verifies its raw-body signature
(docs/adr/2026-10-11-linear-events-route-to-the-verifying-profile.md); the one app-wide Slack
event route, verified here and sent on to each covered profile connection
(docs/adr/2026-10-14-slack-events-share-one-signed-app-callback.md); a registered Google, Graph or
custom webhook route, sent on untouched to the one profile that verifies it
(docs/adr/2026-10-15-source-callbacks-use-fixed-profile-routing.md); the shared Gmail, Linear and
GitHub doors, sent on to the profiles whose verified account the notice names
(docs/adr/2026-10-17-the-route-broker-routes-notices-by-verified-accounts.md); and Esoteria's client
description (`GET /oauth/client.json`), which the gateway answers itself for the host Caddy saw
and which reaches no profile
(docs/adr/2026-10-12-the-gateway-publishes-atlass-client-description.md); Atlas's Web Bot Auth
key directory (`GET /.well-known/http-message-signatures-directory`, `atlas.web_bot_auth`),
likewise the gateway's own; and Stripe's signed
events (`POST /stripe/events`, `atlas.gateway.stripe_events`), the gateway's own. The Plan's pages
(`/plan`, `atlas.gateway.plan_pages`) need a website sign-in but no Plan; the download page
(`/download`, `atlas.gateway.downloads`), an invite link's first page (`/invite/<code>`) and its
phone page (`/invite/<code>/show`, `atlas.gateway.invite_pages`) need nothing. A sign-in's return
or an admin link that names no registered profile, or that the profile refuses, gets the same
expired-link page and counts toward the throttle. An admin link is its own authority, so it is
never logged. A coding job's model call (`POST /model-relay/<profile>/v1/responses`) goes without
a Device's key too, sent on to the profile it names with the job's own token for it to check; one
naming no registered profile gets a 404, and that or a token the profile refuses counts toward the
throttle (docs/adr/2026-11-07-atlas-s-coding-agent-reaches-the-model-relay-through-the-gateway.md).
"""

import asyncio
import logging
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from starlette.datastructures import Headers
from starlette.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocket

from atlas import client_description, model_relay_route, paths, sign_in_return, web_bot_auth
from atlas.bearer import VIEWER_HEADER, RunsOn, presented_token, refuse
from atlas.gateway import (
    account,
    browser,
    callback_body,
    credentials,
    desktop_sign_in,
    downloads,
    invite_pages,
    pages,
    plan_pages,
    plans,
    settings,
    shared_doors,
    sign_in,
    slack_alerts,
    slack_callbacks,
    slack_mac_return,
    source_callbacks,
    stripe,
    stripe_events,
    website,
)
from atlas.gateway.accounts import Account, Accounts, Device
from atlas.gateway.billing import ShownPrice
from atlas.gateway.openid import OpenId, Provider, providers_from
from atlas.gateway.refusals import RefusalLines
from atlas.gateway.registry import Registry
from atlas.gateway.socket_relay import GatewayRelay, HttpRelay, RelayWatch, relay_websocket
from atlas.gateway.throttle import Throttle
from atlas.linear_event_route import route_of
from atlas.source_event_route import route_of as source_route

HEALTH_PATH = "/gateway/health"
# The most of a posted sign-in return's form the gateway reads, and the fields it sends on.
_FORM_BYTES = 8192
_RETURNED = ("code", "state", "error", "error_description")

log = logging.getLogger("atlas.gateway")


@dataclass(frozen=True)
class GatewayOptions:
    """Optional clocks, providers, transport, website build and Stripe wiring for
    `create_gateway`."""

    # real clock: the gateway's own clock, a default a test replaces
    clock: Callable[[], float] = time.monotonic
    wall_clock: Callable[[], float] = time.time
    providers: Mapping[str, Provider] | None = None
    internet: httpx.AsyncBaseTransport | None = None
    website: Path = paths.LIVE_RELEASE / "web"
    billing: stripe_events.Billing | None = None


def create_gateway(
    registry: Path,
    profile_sockets: Path,
    accounts: Path,
    options: GatewayOptions | None = None,
) -> ASGIApp:
    """`options.clock` times the throttles and refused-key lines; `options.wall_clock` a Device's
    expiry and each Plan. The sign-in `options.providers` and Esoteria's Stripe (`options.billing`)
    are those the environment and the gateway's settings have unless given; `options.internet`
    reaches them (tests give a fake)."""
    opts = options or GatewayOptions()
    store = Accounts(accounts, now=opts.wall_clock)
    billing = opts.billing
    if billing is None:
        key = os.environ.get(stripe.SECRET_KEY)
        billing = stripe_events.Billing(
            stripe.Stripe(key, opts.internet) if key else None,
            os.environ.get(stripe.WEBHOOK_SECRET),
            settings.cached(settings.read),
            slack_alerts.slack_alert(os.environ.get(slack_alerts.SLACK_WEBHOOK), opts.internet),
        )
    gateway = _Gateway(
        GatewayRelay(Registry(registry), HttpRelay(), profile_sockets),
        store,
        _GatewayGuards(Throttle(opts.clock), RefusalLines(opts.clock), opts.wall_clock),
        billing,
    )
    gateway.sign_in_with(
        OpenId(opts.internet),
        providers_from(os.environ) if opts.providers is None else opts.providers,
    )
    gateway.serve_website(opts.website)
    return gateway


@dataclass(frozen=True)
class _GatewayGuards:
    throttle: Throttle
    refusals: RefusalLines
    wall_clock: Callable[[], float]


class _Gateway:
    def __init__(
        self,
        door: GatewayRelay,
        accounts: Accounts,
        guards: _GatewayGuards,
        billing: stripe_events.Billing,
    ) -> None:
        self._door = door
        self._registry = door.registry
        self._accounts = accounts
        self._sign_in: sign_in.SignInPages | None = None
        self._desktop_sign_in = desktop_sign_in.DesktopSignIn(
            accounts, lambda: billing.settings().most_reps
        )
        self._providers: Mapping[str, Provider] = {}
        self._invite_pages = invite_pages.InvitePages(
            accounts, lambda: list(self._providers), billing.settings
        )
        self._billing = billing
        self._wall_clock = guards.wall_clock
        self._shown_prices: dict[RunsOn, ShownPrice] = {
            "atlas-key": ShownPrice(billing),
            "own-key": ShownPrice(billing, "own-key"),
        }
        self._plan_pages = plan_pages.PlanPages(
            accounts,
            billing,
            self._shown_prices,
            guards.wall_clock,
            self._end_sockets,
        )
        self._website: website.Website | None = None
        self._sockets = door.sockets
        self._throttle = guards.throttle
        self._refusals = guards.refusals
        self._http = door.relay
        # Each Device's open sockets, ended when it is signed out here.
        self._open: dict[str, set[asyncio.Event]] = {}

    def sign_in_with(self, openid: OpenId, providers: Mapping[str, Provider]) -> None:
        """Signing in at the website (`atlas.gateway.sign_in`) with these providers."""
        self._sign_in = sign_in.SignInPages(self._accounts, openid, providers, self._end_sockets)
        self._providers = providers

    def serve_website(self, root: Path) -> None:
        """The website's build, from `root` (`atlas.gateway.website`)."""
        self._website = website.Website(self._accounts, root, self._billing.settings)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._lifespan(receive, send)
            return
        if scope["type"] == "http" and scope["path"] == HEALTH_PATH:
            await JSONResponse({"ok": True})(scope, receive, send)
            return
        started = time.monotonic()  # real clock: measures a request for its log line
        profile, status = await self._route(scope, receive, send)
        log.info(
            "%s %s %s %d %dms",
            profile or "-",
            scope.get("method", "WS"),
            _logged_path(scope["path"]),
            status,
            (time.monotonic() - started) * 1000,  # real clock: measures a request for its log line
        )

    async def _route(self, scope: Scope, receive: Receive, send: Send) -> tuple[str | None, int]:
        # Only the gateway names a Device, on every way a request goes on (a sign-in's return and
        # an event's callback too).
        scope = credentials.unnamed(scope)
        address = _client_address(scope)
        wait = self._throttle.retry_after(address)
        if wait is not None and not self._signs_in(scope) and not self._known(scope):
            self._refused(address, scope, 429)
            return None, await _too_many(scope, receive, send, wait)
        if (event := await self._route_event(scope, receive, send)) is not None:
            return event
        if (named := await self._named_profile(scope, receive, send, address)) is not None:
            return named
        if (public := await self._route_public(scope, receive, send, address)) is not None:
            return None, public
        return await self._route_authenticated(scope, receive, send, address)

    async def _route_event(
        self, scope: Scope, receive: Receive, send: Send
    ) -> tuple[str | None, int] | None:
        if found := source_route(scope):
            answered = await self._route_source_event(scope, receive, send, found)
            if answered is not None:
                return answered
        if route := route_of(scope):
            if route == self._registry.linear_door():
                return None, await shared_doors.linear(self._door, scope, receive, send)
            return await self._linear_event(scope, receive, send, route)
        return None

    async def _route_source_event(
        self, scope: Scope, receive: Receive, send: Send, found: tuple[str, str]
    ) -> tuple[str | None, int] | None:
        provider, route = found
        if provider == "slack":
            return None, await slack_callbacks.deliver(self._door, scope, receive, send, route)
        if found == ("google", self._registry.gmail_door()):
            return await shared_doors.gmail(self._door, scope, receive, send)
        if provider == "github":
            if route != self._registry.github_door():
                await JSONResponse({"error": "Unknown event route."}, status_code=404)(
                    scope, receive, send
                )
                return None, 404
            return None, await shared_doors.github(self._door, scope, receive, send)
        if provider in {"google", "graph", "custom", "twilio", "whatsapp_business"}:
            return await source_callbacks.deliver(self._door, scope, receive, send, found)
        return None

    async def _route_public(
        self, scope: Scope, receive: Receive, send: Send, address: str
    ) -> int | None:
        if _is_posted(scope, sign_in_return.PATH):
            return await _sent_on_as_a_get(scope, receive, send)
        if slack_mac_return.handles(scope):
            return await self._slack_mac_return(scope, receive, send, address)
        if _is_get(scope, client_description.PATH):
            return await _client_description(scope, receive, send)
        if _is_get(scope, web_bot_auth.DIRECTORY_PATH):
            return await _key_directory(scope, receive, send, int(self._wall_clock()))
        return await self._route_public_app(scope, receive, send)

    async def _route_public_app(self, scope: Scope, receive: Receive, send: Send) -> int | None:
        if self._sign_in is not None and sign_in.handles(scope):
            return await self._sign_in(scope, receive, send)
        if desktop_sign_in.handles(scope):
            return await self._desktop_sign_in(scope, receive, send)
        if stripe_events.handles(scope):
            return await self._stripe_event(scope, receive, send)
        return await self._own_page(scope, receive, send)

    async def _route_authenticated(
        self, scope: Scope, receive: Receive, send: Send, address: str
    ) -> tuple[str | None, int]:
        token = presented_token(scope)
        cookie = None if token else browser.website_key(scope)
        key = token or cookie or ""
        if cookie and browser.needs_same_site(scope):
            public_url = sign_in_return.public_url(Headers(scope=scope))
            if not browser.same_site(scope, public_url):
                await refuse(scope, receive, send, 403, {})
                return None, 403
        caller = (
            self._identified(scope, token, "desktop")
            if token
            else self._identified(scope, cookie, "website")
            if cookie
            else None
        )
        if caller is None:
            return None, await self._unknown_key(scope, receive, send, address)
        who = caller.profile or (caller.account.id if caller.account else None)
        if account.handles(scope):
            ctx = account.AccountContext(
                accounts=self._accounts,
                account=caller.account,
                asking=caller.device,
                shared_key=caller.profile is not None
                and self._registry.has_shared_key(caller.profile),
                signed_out=self._end_sockets,
                shown_prices=self._shown_prices,
                paying=self._billing,
            )
            return who, await account.answer(scope, receive, send, ctx)
        relayed = self._relayed(scope, caller)
        if isinstance(relayed, plans.Standing):
            return who, await _plan_refused(relayed, scope, receive, send)
        if scope["type"] == "websocket":
            return who, await self._socket(caller, relayed, receive, send, key)
        socket = paths.profile_socket(relayed.profile, self._sockets)
        return who, await self._http.relay(relayed.scope, receive, send, socket)

    async def _own_page(self, scope: Scope, receive: Receive, send: Send) -> int | None:
        """The answer's status when the request is for a page the gateway shows itself (the
        Plan's, an invite link's, the download, the website); None for any other."""
        if plan_pages.handles(scope):
            return await self._plan_pages(scope, receive, send)
        if invite_pages.handles(scope):
            return await self._invite_pages(scope, receive, send)
        if downloads.handles(scope):
            return await downloads.answer(scope, receive, send, self._billing.settings)
        if self._website is not None and website.handles(scope):
            return await self._website(scope, receive, send)
        return None

    async def _socket(
        self,
        caller: "_Caller",
        relayed: "_Relayed",
        receive: Receive,
        send: Send,
        key: str,
    ) -> int:
        """A Device's socket stays open while it stays signed in and its Plan good: checked every
        `SEEN_EVERY`, which also keeps its last seen fresh, and at once when signed out here."""
        socket = paths.profile_socket(relayed.profile, self._sockets)
        if caller.device is None:
            return await relay_websocket(
                relayed.scope, receive, send, socket, RelayWatch(echo=relayed.echoed)
            )
        ended = asyncio.Event()
        self._open.setdefault(caller.device.id, set()).add(ended)
        try:
            return await relay_websocket(
                relayed.scope,
                receive,
                send,
                socket,
                RelayWatch(echo=relayed.echoed, ended=ended, still=lambda: self._still(key)),
            )
        finally:
            self._open.get(caller.device.id, set()).discard(ended)

    async def _unknown_key(self, scope: Scope, receive: Receive, send: Send, address: str) -> int:
        """401 for a key nothing knows, or none: a wrong key counts toward the throttle, and a
        website key that stopped working (expired, signed out) goes, counted, since a tab that
        keeps retrying it would turn its own address away from signing in again."""
        self._refused(address, scope, 401)
        token = presented_token(scope)
        if token:
            self._throttle.record_miss(address)
        gone = {"Set-Cookie": browser.CLEARED} if not token and browser.website_key(scope) else {}
        await refuse(scope, receive, send, 401, {"WWW-Authenticate": "Bearer", **gone})
        return 401

    def _refused(self, address: str, scope: Scope, status: int) -> None:
        """Log a key turned away, at most once an address a minute (`atlas.gateway.refusals`)."""
        key = presented_token(scope) or browser.website_key(scope)
        if line := self._refusals.line(address, scope, _logged_path(scope["path"]), status, key):
            log.info("%s", line)

    def _still(self, key: str) -> bool:
        device = self._accounts.device_for(key)
        held = self._accounts.account(device.account) if device else None
        return held is not None and self._accounts.plans.standing(held).state == "ok"

    def _end_sockets(self, device_id: str) -> None:
        for ended in self._open.pop(device_id, set()):
            ended.set()

    def _end_account_sockets(self, account_id: str) -> None:
        """Every open socket of the Account's Devices; each Device's next one is let through."""
        for device in self._accounts.devices(account_id):
            self._end_sockets(device.id)

    def _identified(self, scope: Scope, key: str, carried_by: str) -> "_Caller | None":
        """Who `key` is; None for a key nothing knows, or a Device's carried the other way (a
        website's as a bearer, a desktop's in a cookie)."""
        device: Device | None = self._accounts.device_for(key)
        if device is not None:
            held = self._accounts.account(device.account)
            if held is None or device.kind != carried_by:
                return None
            return _Caller(held, held.profile, device)
        if carried_by == "website":
            return None
        profile = self._registry.profile_for(key)
        if profile is None:
            return None
        return _Caller(self._accounts.account_of_profile(profile), profile, None)

    def _relayed(self, scope: Scope, caller: "_Caller") -> "_Relayed | plans.Standing":
        """The request as it goes to the caller's profile, or the Account's standing when its
        Plan doesn't let it through. A shared key no Account has goes through as before Plans."""
        plan = None
        if caller.account is not None:
            standing = self._accounts.plans.standing(caller.account)
            if standing.state != "ok":
                return standing
            plan = standing.plan
        profile = caller.profile
        token = self._accounts.profile_token(profile) if profile else None
        if profile is None or not self._registry.has(profile):
            return plans.Standing("setting-up", None, None, payment_failed=False)
        if token is None:
            # A profile made before the gateway held tokens: its shared key goes through as is.
            # No Account holds such a profile (`accounts.profile` names a row with its token), so
            # there is no Plan to name to it.
            return _Relayed(profile, scope, None)
        return _Relayed(
            profile, *credentials.on_behalf(scope, token, caller.device, caller.account, plan)
        )

    async def _stripe_event(self, scope: Scope, receive: Receive, send: Send) -> int:
        return await stripe_events.deliver(
            scope,
            receive,
            send,
            stripe_events.StripeDelivery(
                accounts=self._accounts,
                billing=self._billing,
                now=self._wall_clock,
                plan_moved=self._end_account_sockets,
            ),
        )

    async def _linear_event(
        self, scope: Scope, receive: Receive, send: Send, route: str
    ) -> tuple[str | None, int]:
        binding = self._registry.linear_event(route)
        if binding is None:
            await JSONResponse({"error": "Unknown event route."}, status_code=404)(
                scope, receive, send
            )
            return None, 404
        raw = await callback_body.read(scope, receive, send)
        if isinstance(raw, int):
            return None, raw

        async def replay():
            return {"type": "http.request", "body": raw, "more_body": False}

        profile, connection = binding
        scope = dict(scope)
        scope["headers"] = [
            (name, value)
            for name, value in scope.get("headers", [])
            if name != b"x-atlas-linear-connection"
        ] + [(b"x-atlas-linear-connection", connection.encode())]
        return profile, await self._http.relay(
            scope, replay, send, paths.profile_socket(profile, self._sockets)
        )

    def _known(self, scope: Scope) -> bool:
        """A key that works goes through a throttled address: an old Atlas still presenting a key
        its server stopped taking, on the user's own computer or a neighbour's behind one NAT,
        must not turn their signed-in Atlas away (the desktop reads a 429 as signed out). Every
        key is 64 random hex characters, so no guess gets through this way either."""
        if token := presented_token(scope):
            return self._identified(scope, token, "desktop") is not None
        cookie = browser.website_key(scope)
        return bool(cookie) and self._identified(scope, cookie, "website") is not None

    def _signs_in(self, scope: Scope) -> bool:
        """The pages a person signs in or gets Atlas through, which a throttled address still
        reaches: everything they take is a long random secret no guessing finds, and an old Atlas
        on that address (or a neighbour's) still presenting a key its server stopped taking must
        not keep its user from signing in again."""
        return (
            (self._sign_in is not None and sign_in.handles(scope))
            or desktop_sign_in.handles(scope)
            or plan_pages.handles(scope)
            or invite_pages.handles(scope)
            or downloads.handles(scope)
            or (self._website is not None and website.handles(scope))
        )

    async def _sign_in_return(
        self, scope: Scope, receive: Receive, send: Send, address: str
    ) -> tuple[str | None, int]:
        """Forward the return to the registered profile its state names; anything else gets the
        expired-link page every profile shows, and counts toward the throttle."""
        query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
        if query.get("admin_consent", [""])[0].lower() == "true":
            # An IT admin approving Atlas for their company: thanked here, whatever the state,
            # so the answer says nothing about which profiles exist.
            return None, await _page(sign_in_return.APPROVED, scope, receive, send)
        if "error" in query and "state" not in query:
            # OpenRouter's no names no sign-in, so it reaches no profile.
            return None, await _page(sign_in_return.DECLINED, scope, receive, send)
        profile = sign_in_return.profile_of(query.get("state", [""])[0])
        return await self._without_token(profile, scope, receive, send)

    async def _slack_mac_return(
        self, scope: Scope, receive: Receive, send: Send, address: str
    ) -> int:
        """A Mac's Slack sign-in bounced to its engine; a bad one counts toward the throttle."""
        status = await slack_mac_return.answer(scope, receive, send)
        if status != 303:
            self._throttle.record_miss(address)
        return status

    async def _without_token(
        self,
        profile: str | None,
        scope: Scope,
        receive: Receive,
        send: Send,
        guessed: frozenset[int] | None = None,
    ) -> tuple[str | None, int]:
        """Forward a sign-in's return, an admin link or a share to `profile` when it is
        registered; else, or when the profile refuses it (an answer in `guessed`, else any error),
        the expired-link page, counted toward the throttle."""
        address = _client_address(scope)
        if profile is None or not self._registry.has(profile):
            self._throttle.record_miss(address)
            return None, await _page(sign_in_return.EXPIRED, scope, receive, send)
        status = await self._http.relay(
            scope, receive, send, paths.profile_socket(profile, self._sockets)
        )
        if status in guessed if guessed is not None else status >= 400:
            # The profile didn't make this state or link: a guess, as a wrong token is.
            self._throttle.record_miss(address)
        return profile, status

    async def _named_profile(
        self, scope: Scope, receive: Receive, send: Send, address: str
    ) -> tuple[str | None, int] | None:
        """A request whose path names its profile and brings its own proof instead of a Device's
        key (a sign-in's return, an admin link, a coding job's model call, a share), answered;
        None for any other."""
        if _is_sign_in_return(scope):
            return await self._sign_in_return(scope, receive, send, address)
        if _is_admin_link(scope):
            link = sign_in_return.admin_link_of(scope["path"])
            profile = sign_in_return.profile_of_admin_link(link) if link else None
            return await self._without_token(profile, scope, receive, send)
        if (named := model_relay_route.profile_of(scope)) is not None:
            return await self._model_call(named, scope, receive, send, address)
        if sign_in_return.is_share(scope):
            # A share asking its viewer to sign in, or refusing the wrong one, is no guess.
            return await self._without_token(
                sign_in_return.profile_of_share(scope["path"]),
                self._viewed(scope),
                receive,
                send,
                guessed=frozenset({404}),
            )
        return None

    async def _model_call(
        self, profile: str, scope: Scope, receive: Receive, send: Send, address: str
    ) -> tuple[str | None, int]:
        """A coding job's model call, sent on to the registered profile it names with the job's
        token as it came, for the profile to check; one naming no such profile, or whose token the
        profile refuses, counts toward the throttle as a wrong key does."""
        if not self._registry.has(profile):
            self._throttle.record_miss(address)
            await JSONResponse({"error": "Unknown model relay."}, status_code=404)(
                scope, receive, send
            )
            return None, 404
        status = await self._http.relay(
            scope, receive, send, paths.profile_socket(profile, self._sockets)
        )
        if status == 401:
            self._throttle.record_miss(address)
        return profile, status

    def _viewed(self, scope: Scope) -> Scope:
        """A share's request as it goes on: none of the viewer's own credentials (their website
        key is no business of the profile the share is in), and the email their website sign-in
        proved, if they signed in, in the one header only the gateway sets
        (`atlas.api.shares`)."""
        key = browser.website_key(scope)
        device = self._accounts.device_for(key) if key else None
        held = (
            self._accounts.account(device.account) if device and device.kind == "website" else None
        )
        headers = [
            (name, value)
            for name, value in cast(list[tuple[bytes, bytes]], scope.get("headers", []))
            if name not in (b"cookie", b"authorization")
        ]
        if held is not None and held.email:
            headers.append((VIEWER_HEADER.encode(), held.email.encode()))
        relayed = dict(scope)
        relayed["headers"] = headers
        return relayed

    async def _lifespan(self, receive: Receive, send: Send) -> None:
        while True:
            message = await receive()
            if message["type"] == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif message["type"] == "lifespan.shutdown":
                await self._http.close()
                await send({"type": "lifespan.shutdown.complete"})
                return


@dataclass(frozen=True)
class _Caller:
    """Whose request it is: the Account (None for a shared key no Account has), its profile (None
    until built), and the Device (None for the shared key)."""

    account: Account | None
    profile: str | None
    device: Device | None


@dataclass(frozen=True)
class _Relayed:
    """The request as it goes to `profile`, and the subprotocol to echo to the client."""

    profile: str
    scope: Scope
    echoed: str | None


async def _plan_refused(
    standing: plans.Standing, scope: Scope, receive: Receive, send: Send
) -> int:
    """402 with why (`atlas/api/contracts/plan.py`): a socket's refusal carries it too. It never
    clears the website's cookie and never counts toward the throttle: the key is good."""
    refusal = JSONResponse(plans.view(standing), status_code=402)
    if scope["type"] == "websocket":
        await WebSocket(scope, receive, send).send_denial_response(refusal)
    else:
        await refusal(scope, receive, send)
    return 402


async def _page(page: sign_in_return.Page, scope: Scope, receive: Receive, send: Send) -> int:
    await HTMLResponse(page.html(), status_code=page.status)(scope, receive, send)
    return page.status


async def _too_many(scope: Scope, receive: Receive, send: Send, wait: int) -> int:
    """429 for an address with too many wrong keys: a browser's page says so in words, anything
    else gets no body."""
    retry = {"Retry-After": str(wait)}
    if scope["type"] == "http" and "text/html" in Headers(scope=scope).get("accept", ""):
        body = (
            "<h1>Too many tries</h1><p>Atlas turned away too many keys that didn't work from"
            f" this network. Try again in {wait} seconds.</p>"
        )
        page = pages.page("Too many tries", body, 429)
        page.headers.update(retry)
        await page(scope, receive, send)
    else:
        await refuse(scope, receive, send, 429, retry)
    return 429


async def _client_description(scope: Scope, receive: Receive, send: Send) -> int:
    """Esoteria's client description for the host Caddy saw; not found without one, as nothing
    but Caddy, which names it on every request, reaches the gateway."""
    public_url = sign_in_return.public_url(Headers(scope=scope))
    if public_url is None:
        await PlainTextResponse("Not found", status_code=404)(scope, receive, send)
        return 404
    # Sign-in servers keep a description as long as its headers say (the MCP spec).
    cached = {"Cache-Control": "public, max-age=3600"}
    answer = JSONResponse(client_description.description(public_url), headers=cached)
    await answer(scope, receive, send)
    return 200


async def _key_directory(scope: Scope, receive: Receive, send: Send, now: int) -> int:
    """Atlas's Web Bot Auth key directory for the host Caddy saw, signed at `now`; not found
    while the server has no key, or without a host to sign for."""
    public_url = sign_in_return.public_url(Headers(scope=scope))
    key = web_bot_auth.signing_key(os.environ)
    if public_url is None or key is None:
        await PlainTextResponse("Not found", status_code=404)(scope, receive, send)
        return 404
    body, headers = web_bot_auth.directory(key, urlsplit(public_url).netloc, now)
    await Response(body, headers=headers)(scope, receive, send)
    return 200


async def _sent_on_as_a_get(scope: Scope, receive: Receive, send: Send) -> int:
    """A sign-in return posted back (Copper posts its form, the code and state in it) sent on as
    the GET every other provider's is: a 303 to the same path with the form's code, state and
    error in its query, which the gateway then forwards by its state. A form too long, or a body
    that isn't a form, gets the expired-link page."""
    kind = Headers(scope=scope).get("content-type", "")
    form = await _form(receive)
    if form is None or not kind.startswith("application/x-www-form-urlencoded"):
        return await _page(sign_in_return.EXPIRED, scope, receive, send)
    fields = parse_qs(form.decode("utf-8", "replace"))
    query = urlencode([(name, fields[name][0]) for name in _RETURNED if name in fields])
    await RedirectResponse(f"{sign_in_return.PATH}?{query}", status_code=303)(scope, receive, send)
    return 303


async def _form(receive: Receive) -> bytes | None:
    """The request's body, or None once it runs past `_FORM_BYTES`."""
    body = b""
    while True:
        message = await receive()
        body += message.get("body", b"")
        if len(body) > _FORM_BYTES:
            return None
        if not message.get("more_body"):
            return body


def _is_posted(scope: Scope, path: str) -> bool:
    return scope["type"] == "http" and scope["method"] == "POST" and scope["path"] == path


def _is_sign_in_return(scope: Scope) -> bool:
    return _is_get(scope, sign_in_return.PATH)


def _is_get(scope: Scope, path: str) -> bool:
    return scope["type"] == "http" and scope["method"] == "GET" and scope["path"] == path


def _is_admin_link(scope: Scope) -> bool:
    return (
        scope["type"] == "http"
        and scope["method"] == "GET"
        and scope["path"].startswith(sign_in_return.ADMIN_LINK_PREFIX)
    )


def _logged_path(path: str) -> str:
    """The path as the log line shows it: an admin link or a share without the link."""
    for prefix in (sign_in_return.ADMIN_LINK_PREFIX, sign_in_return.SHARE_PREFIX):
        if path.startswith(prefix):
            return prefix + "<link>"
    return path


def _client_address(scope: Scope) -> str:
    for name, value in scope.get("headers", []):
        if name == b"x-forwarded-for":
            hops = [hop.strip() for hop in value.decode("latin-1").split(",") if hop.strip()]
            if hops:
                return hops[-1]
    client = scope.get("client")
    return str(client[0]) if client else "unknown"
