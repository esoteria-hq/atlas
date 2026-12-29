"""The user's connections in use: which accounts, through which provider's clients, and each
call made with a fresh token."""

import asyncio
import logging
import math
import sqlite3
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, cast

import httpx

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
from atlas.integrations import google as google_sign_in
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
from atlas.integrations.sign_out_reasons import (
    SignOutReason,
    model_guidance,
    repeat_google_revocation_note,
    stop_retrying,
)
from atlas.integrations.tokens import load_key, load_key_secrets
from atlas.native_connectors import NATIVE_CONNECTORS, NativeConnector, native_connector
from atlas.sales_apps import NATIVE_APPS
from atlas.store.connections import (
    PROVIDER_NAMES,
    Connection,
    find_connection,
    list_connections,
    mark_needs_reconnect,
    record_blocked_scopes,
    repeat_google_revocation_mode,
)

logger = logging.getLogger(__name__)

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
    **{app.id: apps.clients(app) for app in APPS},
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
    """Raises ValueError naming each native connector with a tile but no clients here."""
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
UNVERIFIED_AFTER_SIGN_OUT = (
    "This call read nothing from this connection. Tell the user you couldn't check it, and if you"
    " mention anything about it that didn't come from a successful call this turn, mark it"
    " unverified."
)
_WAITS = (2.0, 10.0, 30.0, 65.0)
_LONGEST_WAIT = 120.0


# Called with the provider as the user knows it ("Slack"), why ("it's busy") and the seconds.
type WaitListener = Callable[[str, str, float], AbstractContextManager[object]]


class NotConnected(LookupError): ...


@dataclass(frozen=True)
class Using:
    database: sqlite3.Connection
    providers: Providers
    clock: Callable[[], datetime]
    stopped: asyncio.Event | None = None
    waiting: WaitListener | None = None
    cloud_computer: CloudComputer | None = None
    before_request: Callable[[], None] | None = None
    connection_ids: frozenset[str] | None = None
    user_said: tuple[str, ...] = ()
    # Carried out at once by the run that proposed the card, in its own step.
    in_its_run: bool = False

    def __post_init__(self) -> None:
        bind_recovery(self.cloud_computer, self.database, self.clock)


@dataclass(frozen=True)
class Reach:
    connection: Connection
    provider: Provider
    using: Using
    clients: Clients
    # Returns once the calls before this one in its step have ended, when they run side by side.
    turn: Callable[[], Awaitable[object]] | None = None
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
    def secrets(self) -> Mapping[str, str]:
        return load_key_secrets(self.connection.id)

    @property
    def scopes(self) -> tuple[str, ...]:
        return self.connection.scopes

    @property
    def http(self) -> httpx.AsyncClient:
        return self.provider.http

    @property
    def named(self) -> str:
        return PROVIDER_NAMES[self.connection.provider]

    def now(self) -> float:
        return self.using.clock().timestamp()

    @property
    def waited(self) -> float:
        return sum(self._waits)

    @property
    def busy_lately(self) -> bool:
        """Whether a request on this connection had to wait on a busy provider in the last two
        minutes, in any run of this process."""
        busy_at = self.using.providers.sent(self.connection.id).busy_at
        return busy_at is not None and self.now() - busy_at < _LONGEST_WAIT

    def slack(self) -> Slack:
        return needed(self.clients.slack, self)

    def figma(self) -> Figma:
        return needed(self.clients.figma, self)

    def linear(self) -> Linear:
        return needed(self.clients.linear, self)

    def notion(self) -> Notion:
        return needed(self.clients.notion, self)

    def apollo(self) -> Apollo:
        return needed(self.clients.apollo, self)

    def instantly(self) -> Instantly:
        return needed(self.clients.instantly, self)

    def clay(self) -> Clay:
        return needed(self.clients.clay, self)

    def finance(self) -> Finance:
        return needed(self.clients.finance, self)

    def apps(self) -> AppActions:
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
            clock=self.using.clock,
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
        return does(self.connection, kind)

    def product(self, kind: str) -> str:
        return self.clients.products.get(kind, kind)

    def allows(self, kind: str) -> bool:
        return self.product(kind) in products(
            self.connection.provider, self.connection.scopes, self.connection.settings
        )

    async def call[T](self, request: Callable[[str], Awaitable[T]]) -> T:
        """Retried once with a refreshed token when the provider refuses it; a sign-in gone or
        unrefreshable marks the connection for reconnecting. Raises ProviderError naming the
        account."""
        from atlas.source_refs import record_source

        record_source(
            connection_id=self.connection.id,
            provider=self.connection.provider,
            account=self.account,
        )
        if self.connection.state == "needs_reconnect":
            error = ProviderError(
                "needs_reconnect",
                self._needs_reconnect(self.connection.problem),
                sign_out_reason=cast(SignOutReason | None, self.connection.sign_out_reason),
            )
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
            if error.kind == "not_allowed" and error.status == 403:
                denied = self._record_scope_denial(error)
                observe_problem(denied, self.connection.described)
                raise denied from error
            if error.kind not in ("token_refused", "needs_reconnect"):
                observe_problem(error, self.connection.described)
                raise
            logger.warning("%s needs reconnecting: %s", self.connection.in_logs, error)
            reason = error.sign_out_reason
            problem = (
                str(error)
                if "Reconnect" in str(error) or "reconnect" in str(error)
                else f"{error} Press Reconnect."
            )
            mark_needs_reconnect(
                self.using.database,
                self.connection,
                problem,
                reason=reason,
                now=self.now(),
            )
            updated = find_connection(self.using.database, self.connection.id) or self.connection
            terminal = ProviderError(
                "needs_reconnect",
                self._needs_reconnect(str(error), connection=updated, reason=reason),
                sign_out_reason=reason,
            )
            observe_problem(terminal, self.connection.described)
            raise terminal from error

    def presents(self, token: str) -> dict[str, str]:
        connector = native_connector(self.connection.provider)
        pasted = connector.pasted_key if connector else None
        if pasted is not None and load_key(self.connection.id) is not None:
            return pasted.headers(token)
        return bearer(token)

    async def keep_within(self, limits: tuple[Limit, ...], kind: str, *, units: int = 1) -> None:
        """Waits until a request of `kind` costing `units` keeps within `limits` across this
        process. Raises ProviderError `not_allowed` when the call was taken back meanwhile."""
        sent = self.using.providers.sent(self.connection.id)
        now = self.using.clock().timestamp()
        wait = sent.wait_before(limits, kind, now, units=units)
        if wait > 0:
            await self.using.providers.wait(wait)
            still_allowed()
            now = self.using.clock().timestamp()
        sent.note(kind, now, max(limit.seconds for limit in limits), units=units)

    async def beside_others(self, *, a_minute: int) -> None:
        """Past `a_minute` large reads on this connection in a minute, a call running beside others
        waits for its turn."""
        large = self.using.providers.sent(self.connection.id).note_large(self.now())
        if large > a_minute and self.turn:
            await self.turn()

    def at_once(self, most: int) -> asyncio.Semaphore:
        """A hold on one of `most` places in flight for this connection, across this process."""
        return self.using.providers.at_once(self.connection.id, most)

    def _patiently[T](
        self, request: Callable[[str], Awaitable[T]]
    ) -> Callable[[str], Awaitable[T]]:
        """Gmail counts its quota per minute, so the ladder of waits crosses a minute."""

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
        """Of calls running side by side, only the earliest asks a busy provider again; each later
        one waits for its turn, and then only for what is left of `seconds`."""
        refused_at = self.now()
        self.using.providers.sent(self.connection.id).busy_at = refused_at
        if self.turn:
            await self.turn()
            seconds = max(0.0, seconds - (self.now() - refused_at))
            if not seconds and not (self.using.stopped and self.using.stopped.is_set()):
                return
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

    def _record_scope_denial(self, error: ProviderError) -> ProviderError:
        missing = _ungranted_app_scopes(self.connection, self.provider.app.scopes)
        if missing:
            record_blocked_scopes(self.using.database, self.connection.id, missing)
        blocked_scopes = (*self.connection.blocked_scopes, *missing)
        blocked_products = (
            products(self.connection.provider, blocked_scopes, self.connection.settings)
            if blocked_scopes
            else []
        )
        if blocked_products:
            missing_words = ", ".join(blocked_products)
            return ProviderError(
                "not_allowed",
                f"{error} The last sign-in for {self.connection.described} did not grant "
                f"{missing_words} (an admin or consent is blocking it). Ask the user to reconnect "
                f"{self.named} from Connectors settings to request those permissions again.",
                status=error.status,
                said=error.said,
            )
        return error

    def _needs_reconnect(
        self,
        why: str | None,
        *,
        connection: Connection | None = None,
        reason: SignOutReason | None = None,
    ) -> str:
        conn = connection or self.connection
        effective_reason = reason or cast(SignOutReason | None, conn.sign_out_reason)
        because = (why or "").removesuffix(" Press Reconnect.")
        parts = [f"{conn.described} needs reconnecting: {because}"]
        if guidance := model_guidance(conn.app_name, effective_reason, provider=conn.provider):
            parts.append(guidance)
        if not stop_retrying(effective_reason):
            parts.append(_RECONNECT)
        if repeat_note := repeat_google_revocation_note(repeat_google_revocation_mode(conn)):
            parts.append(repeat_note)
        return " ".join(parts)


def _try_again(wait: float | None, *, waited: bool) -> str:
    if wait is not None and wait > _LONGEST_WAIT:
        return f"Try again in about {math.ceil(wait / 60)} minutes."
    if waited:
        return "Atlas waited and tried again; try again in a minute."
    return "Try again in a few minutes."


def does(connection: Connection, kind: str) -> bool:
    clients = _CLIENTS.get(connection.provider)
    return (
        clients is not None
        and kind in clients.products
        and (connection.provider != "scrapecreators" or connection.settings.get(kind) == "yes")
        and not held_back(connection, clients.products[kind])
    )


def held_back(connection: Connection, product: str) -> bool:
    """Whether Atlas leaves `product` out on `connection`: its sign-in no longer asks for it and
    the account didn't grant it earlier, so reconnecting can't give it."""
    return _held_back(connection.provider, connection.scopes, product)


def _held_back(provider: str, scopes: tuple[str, ...], product: str) -> bool:
    return provider == "google" and google_sign_in.held_back(product, scopes)


def reachable(using: Using, kind: str | None = None) -> list[Reach]:
    """In the order the user made them, never an app switched off."""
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


def reach_by_id(using: Using, connection_id: str) -> Reach | None:
    """None once it's no longer connected or its provider isn't set up."""
    return next((r for r in reachable(using) if r.connection.id == connection_id), None)


def reach_bound(using: Using, connection_id: str) -> Reach | None:
    """Reach a bound connection by id, or None once disconnected."""
    return reach_by_id(using, connection_id)


def reach_for(using: Using, account: str | None, kind: str) -> Reach:
    """The only one when no account is named. Raises NotConnected when nothing does `kind`."""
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
    return [provider for provider, clients in _CLIENTS.items() if kind in clients.products]


def products_of(provider: str) -> dict[str, str]:
    clients = _CLIENTS.get(provider)
    return dict(clients.products) if clients else {}


def products_on_connecting(provider: str) -> dict[str, str]:
    """`products_of(provider)` less those a new connection can't get: its sign-in holds them back
    and a new account granted nothing earlier."""
    return {
        kind: product
        for kind, product in products_of(provider).items()
        if not _held_back(provider, (), product)
    }


def product_names(kind: str) -> str:
    """`kind` itself when no provider does it."""
    names = dict.fromkeys(
        clients.products[kind] for clients in _CLIENTS.values() if kind in clients.products
    )
    return " or ".join(names) or kind


def _ungranted_app_scopes(connection: Connection, asked: tuple[str, ...]) -> tuple[str, ...]:
    if not asked or not connection.scopes:
        return ()
    if connection.provider == "microsoft":
        granted = {
            scope.removeprefix("https://graph.microsoft.com/").lower()
            for scope in connection.scopes
        }
        return tuple(
            scope
            for scope in asked
            if scope.removeprefix("https://graph.microsoft.com/").lower() not in granted
        )
    granted = set(connection.scopes)
    if connection.provider == "google":
        return tuple(
            scope
            for scope in asked
            if scope not in google_sign_in.HELD_BACK
            and scope not in granted
            and not (
                scope == "https://www.googleapis.com/auth/drive.file"
                and google_sign_in.all_of_drive(connection.scopes)
            )
        )
    return tuple(scope for scope in asked if scope not in granted)


def not_allowed(reaches: Sequence[Reach], kind: str) -> str:
    accounts = ", ".join(reach.account for reach in reaches)
    product = reaches[0].product(kind) if reaches else kind
    provider = PROVIDER_NAMES.get(reaches[0].connection.provider, "") if reaches else ""
    if any(
        product
        in products(
            reach.connection.provider, reach.connection.blocked_scopes, reach.connection.settings
        )
        for reach in reaches
    ):
        return (
            f"{accounts} didn't allow Atlas to use {product}. The last sign-in did not grant "
            f"{product} (an admin or consent is blocking it). Ask the user to reconnect "
            f"{provider} from Connectors settings to ask again."
        )
    return (
        f"{accounts} didn't allow Atlas to use {product}. Ask the user to press Connect {provider}"
        f" in Settings again and tick {product}."
    )


def named_by(reach: Reach, text: str, *listed_as: str) -> bool:
    """Whether `text` names this connection as Atlas lists it: its address or name, its connection
    id (as Open items' Sources line prints it), its `described` line, or any of `listed_as`; case
    and spacing aside."""
    forms = (
        reach.account or reach.connection.name,
        reach.connection.id,
        described([reach]),
        *listed_as,
    )
    return _even(text) in {_even(form) for form in forms if form}


def _even(text: str) -> str:
    return " ".join(text.casefold().split())


def described(reaches: Sequence[Reach]) -> str:
    return ", ".join(
        f"{reach.account or reach.connection.name} ({PROVIDER_NAMES[reach.connection.provider]})"
        for reach in reaches
    )
