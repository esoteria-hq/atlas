"""The rep's connections in use: which accounts, through which provider's clients (chosen once,
as each connection is reached), and a call made with a fresh token, retried once after a refresh
when the provider refuses the token, marked for reconnecting when the provider says the rep's
sign-in is gone, and tried again after a wait when the provider is busy, the run's step told of
each wait while it lasts; a provider with published limits (HubSpot's, Pipedrive's, and the pace
Atlas keeps under a Salesforce org's daily allowance) is kept within them by waiting before a
request. Reached for a kind of work ("mail"), only the connections whose provider does it are:
Slack's, a CRM's, Apollo's, Instantly's, Clay's, an app of the apps table's and a finance app's
never are for email, calendars, files or people. A key connection (Instantly, Clay,
ScrapeCreators, YouTube, X, Xquik and the apps of the apps table connected with a key) is called
with its key, which never refreshes: a key the provider refuses marks it for reconnecting at once.
A connection to an app switched off is never reached, though the rep made it before the app was
switched off. Atlas's own connection, the Atlas-supplied Instantly workspace, is never one of the
rep's to reach: only Atlas mailboxes reach it (`atlas_supplied`), and what a campaign Atlas runs
from them bound to it (`reach_bound`)."""

import asyncio
import logging
import math
import sqlite3
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

import httpx

from atlas import supplier_words
from atlas.apps import APPS, switched_off
from atlas.authority import also_guarded
from atlas.connections import (
    apollo,
    apps,
    clay,
    figma,
    finance,
    github_mcp,
    google,
    hubspot,
    instantly,
    linear,
    microsoft,
    notion,
    pipedrive,
    public_x,
    reddit,
    sales_actions,
    salesforce,
    scrapecreators,
    slack,
    xquik,
    youtube,
)
from atlas.connections.clients import (
    Apollo,
    AppActions,
    Clay,
    Clients,
    Figma,
    Finance,
    Instantly,
    Linear,
    Notion,
    PublicX,
    Reddit,
    ScrapeCreators,
    Slack,
    YouTube,
    needed,
)
from atlas.connections.computer_recovery import bind_recovery
from atlas.crm_account import CrmAccount
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.errors import (
    AuthorityChanged,
    ProviderError,
    observe_problem,
    still_allowed,
)
from atlas.integrations.finance_apps import FINANCE_APPS
from atlas.integrations.limits import Limit
from atlas.integrations.oauth import bearer
from atlas.integrations.providers import Provider, Providers, products
from atlas.integrations.tokens import load_key
from atlas.native_connectors import NATIVE_CONNECTORS, NativeConnector, native_connector
from atlas.sales_apps import NATIVE_APPS
from atlas.store.connections import (
    PROVIDER_NAMES,
    Connection,
    find_connection,
    list_connections,
    mark_needs_reconnect,
)
from atlas.store.connections import atlas_supplied as atlas_supplied_connection

logger = logging.getLogger(__name__)

# Each provider's clients for each kind of work, by provider: every native connector's
# (`check_against`), every app's of the apps table and every finance app's.
_CLIENTS: dict[str, Clients] = {
    "github": Clients(
        products={"repositories": "Repositories", "apps": "GitHub"},
        apps=github_mcp.GitHubActions(),
    ),
    "google": google.CLIENTS,
    "microsoft": microsoft.CLIENTS,
    "slack": slack.CLIENTS,
    "hubspot": hubspot.CLIENTS,
    "salesforce": salesforce.CLIENTS,
    "pipedrive": pipedrive.CLIENTS,
    "notion": notion.CLIENTS,
    "linear": linear.CLIENTS,
    "figma": figma.CLIENTS,
    "apollo": apollo.CLIENTS,
    "instantly": instantly.CLIENTS,
    "clay": clay.CLIENTS,
    "scrapecreators": scrapecreators.CLIENTS,
    "youtube": youtube.CLIENTS,
    "x_official": public_x.CLIENTS,
    "xquik": xquik.CLIENTS,
    "reddit": reddit.CLIENTS,
    # An app of the apps table does its own ("apps") and none of the others.
    **{app.id: apps.clients(app) for app in APPS},
    # A finance app does finance work and none of the others.
    **{provider: finance.clients(provider) for provider in FINANCE_APPS},
}

for _sales_app in NATIVE_APPS:
    _native_clients = _CLIENTS[_sales_app.id]
    _CLIENTS[_sales_app.id] = replace(
        _native_clients,
        products={**_native_clients.products, "apps": _sales_app.name},
        apps=sales_actions.SalesActions(_sales_app.id),
    )


def check_against(connectors: Sequence[NativeConnector]) -> None:
    """Each native connector with a tile has its clients here. Raises ValueError naming those
    that don't; run on the entries as the engine starts."""
    missing = sorted(c.id for c in connectors if c.tile is not None and c.id not in _CLIENTS)
    if missing:
        raise ValueError(f"native connectors with no clients: {missing}")


check_against(NATIVE_CONNECTORS)

NO_EMAIL = (
    "No email account is connected. Ask the user to connect Google or Microsoft on the Connectors"
    " page."
)
NO_SLACK = "No Slack workspace is connected. Ask the user to connect Slack on the Connectors page."
NO_APOLLO = (
    "Apollo isn't connected. Ask the user to connect Apollo on the Connectors page, signing in"
    " with the user's own Apollo account."
)
NO_INSTANTLY = (
    "Instantly isn't connected. Ask the user to connect Instantly on the Connectors page with a key"
    " from Instantly's settings."
)
NO_CLAY = (
    "Clay isn't connected. Ask the user to connect Clay on the Connectors page with a key from"
    " Clay's settings and the id of the Atlas research function the user built in Clay."
)
NO_FINANCE = (
    "No finance app is connected. Ask the user to connect one on the Connectors page, under"
    " Finance, signing in with the user's own account."
)
_RECONNECT = "Ask the user to press Reconnect on the Connectors page."
# How long Atlas waits before each try again when a provider is busy and doesn't say, in seconds.
_WAITS = (2.0, 10.0, 30.0, 65.0)
# A provider asking for a longer wait than this is given up on at once.
_LONGEST_WAIT = 120.0


# Told of each wait before a busy provider is tried again, for as long as it lasts: the provider
# as the rep knows it ("Slack"), why in the rep's words ("it's busy") and the seconds.
type WaitListener = Callable[[str, str, float], AbstractContextManager[object]]


class NotConnected(LookupError):
    """The account a tool was asked to use isn't one the rep connected; says which ones are."""


@dataclass(frozen=True)
class Using:
    """What reaching a connection takes: the profile's database, the providers, the time, and,
    in a run, the run's Stop and who shows the rep each wait on a busy provider; and the rep's
    cloud computer, where an email's attachment may be."""

    database: sqlite3.Connection
    providers: Providers
    clock: Callable[[], datetime]
    # Set when the rep presses Stop; None outside a run (an approved card is never stopped).
    stopped: asyncio.Event | None = None
    # The tool step's, in a run; None outside one (an approved card has no step to show it on).
    waiting: WaitListener | None = None
    # The rep's cloud computer (None when the profile has none).
    cloud_computer: CloudComputer | None = None
    before_request: Callable[[], None] | None = None
    connection_ids: frozenset[str] | None = None
    # The user's own words directing the work, when they asked for it (their request,
    # corrections and answers); none in work Atlas or a routine started, or outside a run.
    user_said: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        bind_recovery(self.cloud_computer, self.database, self.clock)


@dataclass(frozen=True)
class Reach:
    """One connection Atlas can use, through its provider's clients."""

    connection: Connection
    provider: Provider
    using: Using
    clients: Clients
    # Each wait, in seconds, Atlas made through this Reach for its provider to stop being busy.
    _waits: list[float] = field(default_factory=list[float], init=False, repr=False, compare=False)

    @property
    def account(self) -> str:
        return self.connection.address

    @property
    def crm(self) -> CrmAccount | None:
        return self.connection.crm

    @property
    def settings(self) -> Mapping[str, str]:
        return self.connection.settings

    @property
    def scopes(self) -> tuple[str, ...]:
        return self.connection.scopes

    @property
    def http(self) -> httpx.AsyncClient:
        return self.provider.http

    @property
    def named(self) -> str:
        """The provider as the user knows it ("Google", "Slack"), or Atlas's mailbox partner for
        a mailbox Atlas supplies."""
        if self.connection.atlas_supplied:
            return supplier_words.MAILBOX_PARTNER
        return PROVIDER_NAMES[self.connection.provider]

    def now(self) -> float:
        return self.using.clock().timestamp()

    @property
    def waited(self) -> float:
        """How long, in seconds, calls through this Reach waited for a busy provider."""
        return sum(self._waits)

    def slack(self) -> Slack:
        """Slack's clients, for a connection reached for Slack's own work ("slack"). Raises
        ProviderError for one whose provider doesn't do it."""
        return needed(self.clients.slack, self)

    def figma(self) -> Figma:
        return needed(self.clients.figma, self)

    def linear(self) -> Linear:
        return needed(self.clients.linear, self)

    def notion(self) -> Notion:
        return needed(self.clients.notion, self)

    def apollo(self) -> Apollo:
        """Apollo's clients, for a connection reached for Apollo's own work ("apollo"). Raises
        ProviderError for one whose provider doesn't do it."""
        return needed(self.clients.apollo, self)

    def instantly(self) -> Instantly:
        """Instantly's clients, for a connection reached for Instantly's own work ("instantly").
        Raises ProviderError for one whose provider doesn't do it."""
        return needed(self.clients.instantly, self)

    def clay(self) -> Clay:
        """Clay's clients, for a connection reached for Clay's own work ("clay"). Raises
        ProviderError for one whose provider doesn't do it."""
        return needed(self.clients.clay, self)

    def finance(self) -> Finance:
        """A finance provider's clients, for a connection reached for finance work ("finance").
        Raises ProviderError for one whose provider doesn't do it."""
        return needed(self.clients.finance, self)

    def apps(self) -> AppActions:
        """An app of the apps table's clients, for a connection reached for its own work
        ("apps"). Raises ProviderError for one whose provider doesn't do it."""
        return needed(self.clients.apps, self)

    async def quota_call(
        self, bucket: str, request: Callable[[], Awaitable[dict[str, Any]]]
    ) -> dict[str, Any]:
        from atlas.store import youtube_quota
        from atlas.store.connections import set_notice

        usage = youtube_quota.reserve(
            self.using.database,
            self.connection.account_key,
            bucket,
            self.using.clock().timestamp(),
        )
        result = await request()
        result["quota"] = usage
        set_notice(self.using.database, self.connection.id, None)
        return result

    def reddit(self) -> Reddit:
        return needed(self.clients.reddit, self)

    def public_x(self) -> PublicX:
        return needed(self.clients.public_x, self)

    def youtube(self) -> YouTube:
        return needed(self.clients.youtube, self)

    def scrapecreators(self) -> ScrapeCreators:
        return needed(self.clients.scrapecreators, self)

    async def research_call(
        self,
        operation: str,
        request: Callable[[], Awaitable[dict[str, Any]]],
        *,
        minimum_units: int = 1,
    ) -> dict[str, Any]:
        """Admit each paid attempt; absent receipt evidence retains its reservation."""
        from atlas.store import research_charges
        from atlas.store.connections import set_notice

        reservation, rate, bound = research_charges.reserve(
            self.using.database,
            self.connection.provider,
            self.connection.id,
            operation,
            minimum_units,
        )
        try:
            result = await request()
        except BaseException:
            research_charges.settle(reservation, None, rate, bound)
            raise
        result["usage"] = research_charges.settle(
            reservation, result.pop("credits_charged", None), rate, bound
        )
        set_notice(self.using.database, self.connection.id, None)
        return result

    def does(self, kind: str) -> bool:
        """Whether the provider does a kind of work ("mail") at all."""
        return does(self.connection, kind)

    def product(self, kind: str) -> str:
        """The provider's product for a kind of work ("mail" is Gmail or Outlook)."""
        return self.clients.products.get(kind, kind)

    def allows(self, kind: str) -> bool:
        """Whether the rep let Atlas use the product for `kind` ("mail") or the product named
        ("Tasks") in this account."""
        return self.product(kind) in products(
            self.connection.provider, self.connection.scopes, self.connection.settings
        )

    async def call[T](self, request: Callable[[str], Awaitable[T]]) -> T:
        """`request(access_token)` with a fresh token; when the provider refuses the token
        (`token_refused`), once more with a refreshed one. A sign-in the provider says is gone
        (`needs_reconnect`), one that can't be refreshed and a token still refused after a
        refresh mark the connection for reconnecting, unless the user connected it again while
        the call was out. Raises ProviderError, whose message names the account."""
        from atlas.source_refs import record_source

        record_source(
            connection_id=self.connection.id,
            provider=self.connection.provider,
            account=self.account,
        )
        if self.connection.state == "needs_reconnect":
            error = ProviderError("needs_reconnect", self._needs_reconnect(self.connection.problem))
            observe_problem(error, self.connection.described)
            raise error
        patient = self._patiently(request)
        try:
            token = await self._token(refused=None)
            try:
                return await patient(token)
            except ProviderError as error:
                if error.kind != "token_refused":
                    raise
            return await patient(await self._token(refused=token))
        except ProviderError as error:
            if error.kind not in ("token_refused", "needs_reconnect"):
                observe_problem(error, self.connection.described)
                raise
            logger.warning("%s needs reconnecting: %s", self.connection.in_logs, error)
            problem = f"{error} Press Reconnect."
            mark_needs_reconnect(self.using.database, self.connection, problem)
            terminal = ProviderError("needs_reconnect", self._needs_reconnect(str(error)))
            observe_problem(terminal, self.connection.described)
            raise terminal from error

    def presents(self, token: str) -> dict[str, str]:
        connector = native_connector(self.connection.provider)
        pasted = connector.pasted_key if connector else None
        if pasted is not None and load_key(self.connection.id) is not None:
            return pasted.headers(token)
        return bearer(token)

    async def keep_within(self, limits: tuple[Limit, ...], kind: str, *, units: int = 1) -> None:
        """Wait, if need be, so that a request of `kind` ("search") made now, costing `units` of
        the provider's quota, keeps within its published `limits`, counting the requests made to
        this connection by any run in this process (`Providers.sent`); the wait goes through
        `Providers.wait`, which tests record. After a wait the call is checked again
        (`still_allowed`): raises ProviderError `not_allowed` when it was taken back meanwhile."""
        sent = self.using.providers.sent(self.connection.id)
        now = self.using.clock().timestamp()
        wait = sent.wait_before(limits, kind, now, units=units)
        if wait > 0:
            await self.using.providers.wait(wait)
            still_allowed()
            now = self.using.clock().timestamp()
        sent.note(kind, now, max(limit.seconds for limit in limits), units=units)

    def at_once(self, most: int) -> asyncio.Semaphore:
        """A hold on one of `most` places for this connection's requests in flight at once, across
        every run in this process (`Providers.at_once`)."""
        return self.using.providers.at_once(self.connection.id, most)

    def _patiently[T](
        self, request: Callable[[str], Awaitable[T]]
    ) -> Callable[[str], Awaitable[T]]:
        """`request`, tried again when the provider says it is busy: after as long as it asks,
        or on a ladder that crosses a minute (Gmail counts its quota per minute; old Atlas
        ADR-890). A provider still busy after that, or asking for longer than Atlas waits, is
        given up on, and so is one Atlas is waiting on when the rep presses Stop."""

        async def attempt(token: str) -> T:
            waited = False
            for delay in (*_WAITS, None):
                try:
                    if self.using.before_request:
                        try:
                            self.using.before_request()
                        except AuthorityChanged as error:
                            raise ProviderError("not_allowed", str(error)) from error
                    with also_guarded(self._check_connection):
                        return await request(token)
                except ProviderError as error:
                    if error.kind != "rate_limited":
                        raise
                    wait = error.retry_after if error.retry_after is not None else delay
                    if delay is None or wait is None or wait > _LONGEST_WAIT:
                        raise ProviderError(
                            "rate_limited", f"{error} {_try_again(wait, waited=waited)}"
                        ) from error
                    await self._wait(wait, error)
                    waited = True
            raise AssertionError("the last attempt always returns or raises")

        return attempt

    def _check_connection(self) -> None:
        """Fence nested requests when the selected account is removed, replaced or disabled."""
        current = find_connection(self.using.database, self.connection.id)
        if (
            current is None
            or current.state != "connected"
            or current.provider != self.connection.provider
            or current.connected_at != self.connection.connected_at
            or current.scopes != self.connection.scopes
            or current.settings != self.connection.settings
            or switched_off(self.connection.provider) is not None
            or (self.using.stopped is not None and self.using.stopped.is_set())
        ):
            raise AuthorityChanged("The selected connection changed or this work was stopped.")
        if self.using.before_request:
            self.using.before_request()

    async def _wait(self, seconds: float, busy: ProviderError) -> None:
        """Wait `seconds` before trying again, or until the rep presses Stop: then give up at
        once, which is safe, as the provider did nothing with the try it refused. The run's
        step is told of the wait while it lasts."""
        waiting = self.using.waiting
        told = waiting(self.named, busy.wait_reason, seconds) if waiting else nullcontext()
        with told:
            await self._wait_or_stop(seconds, busy)
        self._waits.append(seconds)

    async def _wait_or_stop(self, seconds: float, busy: ProviderError) -> None:
        stopped = self.using.stopped
        if stopped is None:
            await self.using.providers.wait(seconds)
            return
        waiting = asyncio.ensure_future(self.using.providers.wait(seconds))
        stopping = asyncio.ensure_future(stopped.wait())
        try:
            await asyncio.wait({waiting, stopping}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            waiting.cancel()
            stopping.cancel()
        if stopped.is_set():
            raise ProviderError(
                "rate_limited", f"{busy} Atlas stopped waiting: the user pressed Stop."
            )

    async def _token(self, *, refused: str | None) -> str:
        return await self.using.providers.token(
            self.provider,
            self.connection.id,
            now=self.using.clock().timestamp(),
            in_logs=self.connection.in_logs,
            refused=refused,
        )

    def _needs_reconnect(self, why: str | None) -> str:
        because = (why or "").removesuffix(" Press Reconnect.")
        return f"{self.connection.described} needs reconnecting: {because} {_RECONNECT}"


def _try_again(wait: float | None, *, waited: bool) -> str:
    """When the rep may try a provider Atlas gave up waiting on again: as long as it asked, when
    that is longer than Atlas waits."""
    if wait is not None and wait > _LONGEST_WAIT:
        return f"Try again in about {math.ceil(wait / 60)} minutes."
    if waited:
        return "Atlas waited and tried again; try again in a minute."
    return "Try again in a few minutes."


def does(connection: Connection, kind: str) -> bool:
    """Whether the connection's provider does a kind of work ("mail") at all, from the code's own
    table of each provider's products: what a Reach of it says, with no server providers needed
    (a prompt asks it of the stored connections)."""
    clients = _CLIENTS.get(connection.provider)
    return (
        clients is not None
        and kind in clients.products
        and (connection.provider != "scrapecreators" or connection.settings.get(kind) == "yes")
    )


def reachable(using: Using, kind: str | None = None) -> list[Reach]:
    """Every connection whose provider this server has and offers (never an app switched off), in
    the order the rep made them; with `kind` ("mail"), only those whose provider does that
    work."""
    reaches: list[Reach] = []
    for connection in list_connections(using.database):
        if using.connection_ids is not None and connection.id not in using.connection_ids:
            continue
        if switched_off(connection.provider) is not None:
            continue
        provider = using.providers.get(connection.provider)
        if provider is not None:
            reaches.append(Reach(connection, provider, using, _CLIENTS[connection.provider]))
    return [reach for reach in reaches if kind is None or reach.does(kind)]


def atlas_supplied(using: Using) -> Reach | None:
    """The Profile's Atlas-supplied Instantly workspace, while it is connected and the server has
    Instantly; None otherwise. The run's choice of the rep's connections never narrows it."""
    connection = atlas_supplied_connection(using.database, "instantly")
    provider = using.providers.get("instantly")
    if connection is None or connection.state != "connected" or provider is None:
        return None
    return Reach(connection, provider, using, _CLIENTS["instantly"])


def reach_by_id(using: Using, connection_id: str) -> Reach | None:
    """The connection with this id, while it is still connected and its provider set up."""
    return next((r for r in reachable(using) if r.connection.id == connection_id), None)


def reach_bound(using: Using, connection_id: str) -> Reach | None:
    """The connection a server record bound work to (a card, a campaign's provider queue), as
    `reach_by_id` finds it, or the Atlas-supplied workspace, to which only a campaign Atlas runs
    from Atlas mailboxes is ever bound. Never for an id a tool's caller gave."""
    atlas = atlas_supplied(using)
    if atlas is not None and atlas.connection.id == connection_id:
        return atlas
    return reach_by_id(using, connection_id)


def reach_for(using: Using, account: str | None, kind: str) -> Reach:
    """The connection for `account` that does `kind` of work ("mail"), or the only one when none
    is named. Raises NotConnected, saying what to connect when nothing does that work."""
    reaches = reachable(using, kind)
    if not reaches:
        raise NotConnected(nothing_does(kind))
    if account is None:
        if len(reaches) == 1:
            return reaches[0]
        raise NotConnected(f"Say which account. Connected: {described(reaches)}.")
    for reach in reaches:
        if named_by(reach, account):
            return reach
    raise NotConnected(f"{account} isn't connected. Connected: {described(reaches)}.")


def nothing_does(kind: str) -> str:
    """What to tell the model when no connection does `kind` of work ("mail")."""
    if kind == "mail":
        return NO_EMAIL
    if kind == "slack":
        return NO_SLACK
    if kind == "apollo":
        return NO_APOLLO
    if kind == "instantly":
        return NO_INSTANTLY
    if kind == "clay":
        return NO_CLAY
    if kind == "finance":
        return NO_FINANCE
    return (
        f"No Google or Microsoft account is connected for {kind}. Ask the user to connect one on"
        " the Connectors page."
    )


def providers_doing(kind: str) -> list[str]:
    """The providers whose connection does `kind` of work ("mail": google, microsoft), in the
    order the code's table lists them."""
    return [provider for provider, clients in _CLIENTS.items() if kind in clients.products]


def products_of(provider: str) -> dict[str, str]:
    """Each kind of work the provider's connection does, with its product for it ("mail":
    "Gmail"); empty for a provider Atlas reaches for nothing."""
    clients = _CLIENTS.get(provider)
    return dict(clients.products) if clients else {}


def product_names(kind: str) -> str:
    """The products that do `kind` of work, as the rep sees them ("Drive or OneDrive"); `kind`
    itself when no provider does it."""
    names = dict.fromkeys(
        clients.products[kind] for clients in _CLIENTS.values() if kind in clients.products
    )
    return " or ".join(names) or kind


def not_allowed(reaches: Sequence[Reach], kind: str) -> str:
    """What to tell the model when these accounts didn't let Atlas use the product for `kind`
    (or the product named)."""
    accounts = ", ".join(reach.account for reach in reaches)
    product = reaches[0].product(kind) if reaches else kind
    provider = PROVIDER_NAMES.get(reaches[0].connection.provider, "") if reaches else ""
    return (
        f"{accounts} didn't allow Atlas to use {product}. Ask the user to press Connect {provider}"
        f" in Settings again and tick {product}."
    )


def named_by(reach: Reach, text: str, *listed_as: str) -> bool:
    """Whether `text`, as the model gave it, names this connection in a form Atlas lists it in:
    its address (its name when it has none), its line as `described` lists it ("user@acme.com
    (Google)"), or any of `listed_as`, the forms the caller's own listing or refusal writes it in
    (a connection id, a workspace's line). Case and spacing aside."""
    forms = (reach.account or reach.connection.name, described([reach]), *listed_as)
    return _even(text) in {_even(form) for form in forms if form}


def _even(text: str) -> str:
    return " ".join(text.casefold().split())


def described(reaches: Sequence[Reach]) -> str:
    """The accounts as the model reads them: `address (Provider)`, comma-separated; an account
    with no address (Instantly's workspace) by its name."""
    return ", ".join(
        f"{reach.account or reach.connection.name} ({PROVIDER_NAMES[reach.connection.provider]})"
        for reach in reaches
    )
