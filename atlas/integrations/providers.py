"""Every provider Atlas can connect, one definition each: a native connector the user signs in to
(its OAuth client, how its sign-in goes and its tokens are refreshed, the products its scopes give,
whose account a sign-in is, signing out; the key file's names for its client and its shelf, whose
place on the Connectors page orders the sign-ins Settings offers, are its entry's,
`atlas.native_connectors`), or one the user connects with a
key they paste (`key_definitions`), each checked against the entries as
this loads (`check_against`); and the providers this server has set up, by name. Each app of the
apps table that signs in through its MCP server is such an entry too, made from the table
(`mcp_apps`), with no code of its own; one at the user's own address (n8n) signs in at the address
the user gave (`at`), and its HTTP client reaches only public https hosts
(`public_address.PublicOnly`), as the user, and that server's metadata, name the hosts. So is
each app that signs in through its API (`api_sign_ins`: Copper through the app Esoteria registers
with Copper, Tomba registering itself), who signed in read through its API (`api_apps`), and each
app connected with a key (`api_keys`), to its API (such as Nutshell) or as the bearer on its MCP
server (such as SignalHire), its key tested by the read its entry names.

Custom MCP is a dynamic connection kind, enrolled by HostedMcp and dispatched by its selected
slot. It uses `custom_http` rather than a fixed provider definition or shared account cookies.

Built from the key file by `providers_from_config`; a provider whose client ID or secret is
missing isn't set up, and Atlas doesn't offer it (Copper's among them). A provider that takes no
client of Esoteria's (Apollo, the apps signing in through their MCP servers and Tomba, where each
profile registers itself at its first sign-in, and every key provider) is always set up. Stripe is
both: a sign-in through Esoteria's Stripe App when the key file holds it, and a key provider always
(`Providers.signs_in` tells them apart). Tests build them on fakes instead.
"""

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import partial
from typing import Protocol, cast

import httpx

from atlas import apps, config
from atlas.apps import (
    ApiRoute,
    App,
    EsoteriasApp,
    McpRoute,
    address_asked,
    app_named,
    connects_with_key,
    signs_in,
    signs_in_through_api,
    signs_in_through_mcp,
)
from atlas.integrations import (
    api_apps,
    api_keys,
    api_sign_ins,
    apollo,
    figma,
    github,
    google,
    hubspot,
    linear,
    link,
    mcp_apps,
    microsoft,
    notion,
    oauth,
    pipedrive,
    quickbooks,
    reddit_auth,
    salesforce,
    scrapecreators,
    slack,
    stripe,
    xero,
)
from atlas.integrations.access import Access, Refresh
from atlas.integrations.apollo import apollo_app
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_apps import FINANCE_APPS
from atlas.integrations.finance_mcp import FinanceMcp
from atlas.integrations.google import google_app
from atlas.integrations.hubspot import hubspot_app
from atlas.integrations.key_definitions import KEY_DEFINITIONS, key_definition
from atlas.integrations.keys import KeyAccount
from atlas.integrations.limits import Sent
from atlas.integrations.mcp_http import without_cookies
from atlas.integrations.microsoft import microsoft_app
from atlas.integrations.oauth import Account, OAuthApp
from atlas.integrations.perplexity_monitors import WebMonitors, web_monitors_from_config
from atlas.integrations.pipedrive import pipedrive_app
from atlas.integrations.public_address import PublicOnly
from atlas.integrations.salesforce import salesforce_app
from atlas.integrations.slack import slack_app
from atlas.integrations.tokens import Tokens, load_key, load_tokens
from atlas.native_connectors import (
    NATIVE_CONNECTORS,
    NativeConnector,
    Shelf,
    in_page_order,
    native_connector,
)

# A provider that hasn't answered within these is reported as not answering.
_TIMEOUT = httpx.Timeout(30.0, connect=10.0)


@dataclass(frozen=True)
class Provider:
    app: OAuthApp
    http: httpx.AsyncClient


class _ConsentPage(Protocol):
    """A provider's consent page; Apollo's registers the profile with Apollo first, so it may
    ask the provider. Raises OAuthError, httpx errors when the provider can't be reached."""

    def __call__(
        self,
        app: OAuthApp,
        http: httpx.AsyncClient,
        *,
        redirect_uri: str,
        state: str,
        challenge: str,
    ) -> Awaitable[str]: ...


class _ConsentLink(Protocol):
    def __call__(self, app: OAuthApp, *, redirect_uri: str, state: str, challenge: str) -> str: ...


def _at_once(link: _ConsentLink) -> _ConsentPage:
    """A consent page made from the app alone, asking the provider nothing."""

    async def page(
        app: OAuthApp,
        http: httpx.AsyncClient,
        *,
        redirect_uri: str,
        state: str,
        challenge: str,
    ) -> str:
        return link(app, redirect_uri=redirect_uri, state=state, challenge=challenge)

    return page


class _CodeExchange(Protocol):
    def __call__(
        self,
        app: OAuthApp,
        http: httpx.AsyncClient,
        *,
        code: str,
        verifier: str,
        redirect_uri: str,
        now: float,
    ) -> Awaitable[Tokens]: ...


@dataclass(frozen=True)
class _Definition:
    """What Atlas does with one provider, on any server."""

    app: Callable[..., OAuthApp]
    # The key file's names for the client ID and secret `app` is made from (old Atlas's names),
    # and any more of Esoteria's its sign-in needs (Link's publishable key), each given to `app`
    # in order; None for a provider that takes no client of Esoteria's, always set up.
    secrets: tuple[str, ...] | None
    # Its sign-in: the consent page, and exchanging the code the page gives for tokens.
    consent: _ConsentPage
    exchange: _CodeExchange
    refresh: Refresh
    products: Callable[[tuple[str, ...]], list[str]]
    # The token’s account lookup; None when the exchange supplies its identity (Notion).
    account: Callable[[httpx.AsyncClient, Tokens], Awaitable[Account]] | None
    # Signs Atlas out of an account, as Atlas's own client where the provider asks it to
    # (Pipedrive); None where the provider has no way.
    revoke: Callable[[OAuthApp, httpx.AsyncClient, Tokens], Awaitable[None]] | None
    # `revoke` signs out with the access token (Slack's `auth.revoke`), so one that has run out
    # is refreshed first; otherwise with the refresh token itself (Google's), and none is spent.
    revoke_takes_access_token: bool = False


def _no_client(app: Callable[[], OAuthApp]) -> Callable[..., OAuthApp]:
    """The app of a provider that takes no client of Esoteria's, whatever the key file holds."""

    def made(*_secrets: str) -> OAuthApp:
        return app()

    return made


def _finance_mcp(finance: FinanceMcp) -> _Definition:
    """A finance provider reached through its MCP server: it takes no client of Esoteria's."""
    return _Definition(
        app=_no_client(finance.app),
        secrets=None,
        consent=finance.consent_url,
        exchange=finance.exchange_code,
        refresh=finance.refresh,
        products=lambda _scopes: [],
        account=finance.account,
        revoke=finance.revoke,
    )


def _secrets(provider: str) -> tuple[str, ...] | None:
    """The key file's names for Esoteria's client with the native connector `provider`
    (`atlas.native_connectors`)."""
    connector = native_connector(provider)
    if connector is None:
        raise KeyError(f"{provider} isn't a native connector")
    return connector.secrets


# Every native connector's sign-in, each the user signs in to (`check_against`).
_DEFINITIONS: dict[str, _Definition] = {
    "reddit": _Definition(
        app=reddit_auth.reddit_app,
        secrets=_secrets("reddit"),
        consent=_at_once(reddit_auth.consent_url),
        exchange=reddit_auth.exchange_code,
        refresh=reddit_auth.refresh,
        products=reddit_auth.products,
        account=reddit_auth.account,
        revoke=None,
    ),
    "github": _Definition(
        app=github.github_app,
        secrets=_secrets("github"),
        consent=_at_once(github.consent_url),
        exchange=github.exchange_code,
        refresh=github.refresh,
        products=github.products,
        account=github.account,
        revoke=github.revoke,
    ),
    "google": _Definition(
        app=google_app,
        secrets=_secrets("google"),
        consent=_at_once(oauth.consent_url),
        exchange=oauth.exchange_code,
        refresh=oauth.refresh,
        products=google.products,
        account=google.account,
        revoke=google.revoke,
    ),
    "microsoft": _Definition(
        app=microsoft_app,
        secrets=_secrets("microsoft"),
        consent=_at_once(oauth.consent_url),
        exchange=oauth.exchange_code,
        refresh=oauth.refresh,
        products=microsoft.products,
        account=microsoft.account,
        # Microsoft has no revoke a user's token can call: only Atlas's copy goes.
        revoke=None,
    ),
    "slack": _Definition(
        app=slack_app,
        secrets=_secrets("slack"),
        consent=_at_once(slack.consent_url),
        exchange=slack.exchange_code,
        refresh=slack.refresh,
        products=slack.products,
        account=slack.account,
        revoke=slack.revoke,
        revoke_takes_access_token=True,
    ),
    "linear": _Definition(
        app=linear.linear_app,
        secrets=_secrets("linear"),
        consent=_at_once(linear.consent_url),
        exchange=linear.exchange_code,
        refresh=linear.refresh,
        products=linear.products,
        account=linear.account,
        revoke=linear.revoke,
        revoke_takes_access_token=True,
    ),
    "figma": _Definition(
        app=figma.figma_app,
        secrets=_secrets("figma"),
        consent=_at_once(figma.consent_url),
        exchange=figma.exchange_code,
        refresh=figma.refresh,
        products=figma.products,
        account=figma.account,
        revoke=None,
    ),
    "notion": _Definition(
        app=notion.notion_app,
        secrets=_secrets("notion"),
        consent=_at_once(notion.consent_url),
        exchange=notion.exchange_code,
        refresh=notion.refresh,
        products=notion.products,
        account=None,
        revoke=notion.revoke,
        revoke_takes_access_token=True,
    ),
    "hubspot": _Definition(
        app=hubspot_app,
        secrets=_secrets("hubspot"),
        consent=_at_once(hubspot.consent_url),
        exchange=hubspot.exchange_code,
        refresh=hubspot.refresh,
        products=hubspot.products,
        account=hubspot.account,
        revoke=hubspot.revoke,
    ),
    "salesforce": _Definition(
        app=salesforce_app,
        secrets=_secrets("salesforce"),
        consent=_at_once(oauth.consent_url),
        exchange=salesforce.exchange_code,
        refresh=salesforce.refresh,
        products=salesforce.products,
        account=salesforce.account,
        revoke=salesforce.revoke,
    ),
    "pipedrive": _Definition(
        app=pipedrive_app,
        secrets=_secrets("pipedrive"),
        consent=_at_once(pipedrive.consent_url),
        exchange=pipedrive.exchange_code,
        refresh=pipedrive.refresh,
        products=pipedrive.products,
        account=pipedrive.account,
        revoke=pipedrive.revoke,
    ),
    "apollo": _Definition(
        app=_no_client(apollo_app),
        secrets=None,
        consent=apollo.consent_url,
        exchange=apollo.exchange_code,
        refresh=apollo.refresh,
        products=apollo.products,
        account=apollo.account,
        revoke=apollo.revoke,
    ),
    # The finance apps reached through their MCP servers, each as its integration has it.
    **{
        provider: _finance_mcp(finance)
        for provider, finance in FINANCE_APPS.items()
        if isinstance(finance, FinanceMcp)
    },
    # Esoteria's Stripe App; Stripe is a key provider too (`KEY_DEFINITIONS`), so without the app
    # in the key file a rep still connects it by pasting a restricted key.
    "stripe": _Definition(
        app=stripe.stripe_app,
        secrets=_secrets("stripe"),
        consent=_at_once(stripe.consent_url),
        exchange=stripe.exchange_code,
        refresh=stripe.refresh,
        products=lambda _scopes: [],
        account=stripe.account,
        # Stripe Apps has no revoke Atlas can call: an admin uninstalls the app in Stripe.
        revoke=None,
    ),
    # Esoteria's Intuit app; only a QuickBooks admin can connect it.
    "quickbooks": _Definition(
        app=quickbooks.quickbooks_app,
        secrets=_secrets("quickbooks"),
        consent=_at_once(quickbooks.consent_url),
        exchange=quickbooks.exchange_code,
        refresh=quickbooks.refresh,
        products=lambda _scopes: [],
        account=quickbooks.account,
        revoke=quickbooks.revoke,
    ),
    # Esoteria's Link client, with Esoteria's Stripe publishable key; the rep's own wallet.
    "link": _Definition(
        app=link.link_app,
        secrets=_secrets("link"),
        consent=_at_once(oauth.consent_url),
        exchange=link.exchange_code,
        refresh=link.refresh,
        products=lambda _scopes: [],
        account=link.account,
        revoke=link.revoke,
    ),
    # Esoteria's Xero app; anyone with access to an organisation connects it, one at a time.
    "xero": _Definition(
        app=xero.xero_app,
        secrets=_secrets("xero"),
        consent=_at_once(oauth.consent_url),
        exchange=xero.exchange_code,
        refresh=xero.refresh,
        products=lambda _scopes: [],
        account=xero.account,
        revoke=xero.revoke,
    ),
}


def _mcp_sign_in(entry: App, at: str | None = None) -> _Definition:
    """What Atlas does with an app of the apps table that signs in through its MCP server; for one
    at the rep's own address, a sign-in there starts and comes back at `at`."""

    async def consent(
        app: OAuthApp, http: httpx.AsyncClient, *, redirect_uri: str, state: str, challenge: str
    ) -> str:
        return await mcp_apps.consent_url(
            app, http, redirect_uri=redirect_uri, state=state, challenge=challenge, at=at
        )

    async def exchange(
        app: OAuthApp,
        http: httpx.AsyncClient,
        *,
        code: str,
        verifier: str,
        redirect_uri: str,
        now: float,
    ) -> Tokens:
        return await mcp_apps.exchange_code(
            app, http, code=code, verifier=verifier, redirect_uri=redirect_uri, now=now, at=at
        )

    def app(client_id: str, client_secret: str) -> OAuthApp:
        return mcp_apps.oauth_app(entry, client_id, client_secret)

    route = cast(McpRoute, entry.route)
    return _Definition(
        app=app,
        secrets=route.client,
        consent=consent,
        exchange=exchange,
        refresh=mcp_apps.refresh,
        products=lambda _scopes: [],
        account=lambda http, tokens: mcp_apps.account(entry, http, tokens),
        revoke=mcp_apps.revoke,
        revoke_takes_access_token=route.revokes_by_bearer,
    )


def _api_sign_in(entry: App, at: str | None = None) -> _Definition:
    """What Atlas does with an app of the apps table that signs in through its API: through
    Esoteria's registered app (its client from the key file) or one the profile registers."""
    sign_in = cast(ApiRoute, entry.route).sign_in

    def app(client_id: str, client_secret: str) -> OAuthApp:
        return api_sign_ins.oauth_app(entry, client_id, client_secret)

    return _Definition(
        app=app,
        secrets=sign_in.secrets if isinstance(sign_in, EsoteriasApp) else None,
        consent=partial(api_sign_ins.consent_url, at=at),
        exchange=partial(api_sign_ins.exchange_code, at=at),
        refresh=api_sign_ins.refresh,
        products=lambda _scopes: [],
        account=lambda http, tokens: api_apps.account(entry, http, tokens),
        revoke=api_sign_ins.revoke,
    )


def _definition(provider: str, at: str | None = None) -> _Definition | None:
    """What Atlas does with a provider the rep signs in to: its own entry, or one made from its
    app's entry in the apps table as it is now (signing in at `at`, for an app at the rep's own
    address); None for any other provider."""
    if provider in _DEFINITIONS:
        return _DEFINITIONS[provider]
    if provider == "dataverse":
        from atlas.integrations import dataverse_oauth

        return _Definition(
            app=dataverse_oauth.oauth_app,
            secrets=("ATLAS_DATAVERSE_CLIENT_ID", "ATLAS_DATAVERSE_CLIENT_SECRET"),
            consent=partial(dataverse_oauth.consent_url, at=at),
            exchange=partial(dataverse_oauth.exchange_code, at=at),
            refresh=dataverse_oauth.refresh,
            products=lambda _scopes: [],
            account=dataverse_oauth.account,
            revoke=None,
        )
    app = app_named(provider)
    if provider == "zoho_books" and app is not None:
        from atlas.integrations import zoho_books

        return replace(_api_sign_in(app, at), app=zoho_books.books_app, account=zoho_books.account)
    if app is not None and signs_in_through_api(app):
        return _api_sign_in(app, at)
    return _mcp_sign_in(app, at) if app is not None and signs_in_through_mcp(app) else None


def _signing_in(provider: str, at: str | None = None) -> _Definition:
    definition = _definition(provider, at)
    if definition is None:
        raise KeyError(f"{provider} isn't a provider the user signs in to")
    return definition


def check_against(connectors: Sequence[NativeConnector]) -> None:
    """Each native connector with a tile that signs in has its sign-in here and each that takes
    a key its key definition, and nothing else does. Raises ValueError naming the ids; run on
    the entries as the engine starts."""
    for kind, defined, wanted in (
        ("sign-in", set(_DEFINITIONS), {c.id for c in connectors if c.tile and c.signs_in}),
        ("key", set(KEY_DEFINITIONS), {c.id for c in connectors if c.tile and c.takes_a_key}),
    ):
        if defined != wanted:
            raise ValueError(
                f"native connectors with no {kind} definition: {sorted(wanted - defined)};"
                f" {kind} definitions with no native connector: {sorted(defined - wanted)}"
            )


check_against(NATIVE_CONNECTORS)


class Providers:
    """The providers set up on this server, each under its app's name, and what every run shares
    of them."""

    def __init__(
        self,
        *set_up: Provider,
        public_http: httpx.AsyncClient | None = None,
        custom_http: httpx.AsyncClient | None = None,
        access: Access | None = None,
        wait: Callable[[float], Awaitable[None]] = asyncio.sleep,
        web_monitors: WebMonitors | None = None,
    ) -> None:
        self._set_up = {provider.app.provider: provider for provider in set_up}
        # Perplexity's monitors, which a routine's web watch reads through; None where the server
        # has no key, and then a web watch can't be saved.
        self.web_monitors = web_monitors
        self._public_http = public_http
        self._custom_http = without_cookies(custom_http) if custom_http is not None else None
        # One per process, so every run shares its refresh locks.
        self._access = access or Access(wait)
        # How Atlas waits before trying a busy provider again, and for another process to finish
        # refreshing a connection's tokens; tests record instead of sleeping.
        self.wait = wait
        self._operations: dict[str, asyncio.Lock] = {}
        self._sent: dict[str, Sent] = {}
        self._at_once: dict[str, asyncio.Semaphore] = {}

    def sent(self, connection_id: str) -> Sent:
        """When each recent request to the connection went, across every run in this process, so
        that its provider's published limits (QuickBooks' per company) hold however many tool
        calls and runs reach it."""
        return self._sent.setdefault(connection_id, Sent())

    def at_once(self, connection_id: str, most: int) -> asyncio.Semaphore:
        """The places for the connection's requests in flight at once, `most` of them, shared by
        every run in this process, so that its provider's cap (Xero's five an organisation)
        holds."""
        return self._at_once.setdefault(connection_id, asyncio.Semaphore(most))

    def operation_lock(self, key: str) -> asyncio.Lock:
        return self._operations.setdefault(key, asyncio.Lock())

    def get(self, name: str) -> Provider | None:
        return self._set_up.get(name)

    def signs_in(self, name: str) -> bool:
        """Whether the rep can sign in to `name` here: it is set up with its client, where it
        takes one of Esoteria's (Stripe, set up for its key alone, can't)."""
        provider, definition = self.get(name), _definition(name)
        if provider is None or definition is None:
            return False
        return definition.secrets is None or bool(provider.app.client_id)

    def connectable(self, name: str) -> bool:
        """Whether the rep can connect `name` from the Connectors page here: one taking a key
        always can; one the rep signs in to only once this server is set up for it (live
        2026-10-20 a chat's Connect card asked for HubSpot where it couldn't be signed in to)."""
        return name in KEY_DEFINITIONS or _definition(name) is None or self.signs_in(name)

    def names(self) -> list[str]:
        """The providers set up on this server that the user signs in to, in the Connectors
        page's order, which Settings and onboarding offer them in; never an app switched off."""
        tiles: list[tuple[str, Shelf]] = [
            *((c.id, c.tile.shelf) for c in NATIVE_CONNECTORS if c.tile is not None),
            *(
                (app.id, app.shelf)
                for app in apps.APPS
                if signs_in(app) and app.switched_off is None
            ),
        ]
        return [
            name for name, _ in in_page_order(tiles, lambda tile: tile[1]) if self.signs_in(name)
        ]

    async def token(
        self,
        provider: Provider,
        connection_id: str,
        *,
        now: float,
        in_logs: str,
        refused: str | None = None,
    ) -> str:
        """An access token for the connection good for at least another minute, refreshed the
        provider's way when it isn't, one refresh at a time per connection (`Access.token`, whose
        logs name the connection as `in_logs`); for a key provider, the key, which never
        refreshes, so one `refused` means the rep must connect again (Stripe, connected either way,
        by the secret its connection holds). Raises ProviderError."""
        name = provider.app.provider
        if connects_by_key(name) and (_definition(name) is None or load_key(connection_id)):
            return _key(provider, connection_id, refused=refused)
        return await self._access.token(
            provider.app,
            provider.http,
            connection_id,
            refresh=_signing_in(provider.app.provider).refresh,
            now=now,
            in_logs=in_logs,
            refused=refused,
        )

    async def sign_out(
        self, provider: Provider, connection_id: str, *, now: float, in_logs: str
    ) -> None:
        """Sign Atlas out of the connection at its provider, where it has a way to: by the
        refresh token (Google), or by an access token, refreshed first when it has run out
        (Slack and Notion). Raises ProviderError when they can't be refreshed,
        OAuthError or httpx's status error when the provider refuses, and httpx errors when it
        can't be reached."""
        definition = _definition(provider.app.provider)
        if definition is None or definition.revoke is None:
            return
        if definition.revoke_takes_access_token:
            await self.token(provider, connection_id, now=now, in_logs=in_logs)
        tokens = load_tokens(connection_id)
        if tokens is not None and definition.revoke is not None:
            await definition.revoke(provider.app, provider.http, tokens)

    @property
    def public_http(self) -> httpx.AsyncClient:
        """The client for public addresses, made when first wanted: making one takes milliseconds,
        and a run's tools ask what they can reach many times without reaching anything."""
        if self._public_http is None:
            self._public_http = httpx.AsyncClient(
                timeout=15, follow_redirects=False, trust_env=False
            )
        return self._public_http

    @property
    def custom_http(self) -> httpx.AsyncClient:
        """The public-IP-pinned client for user-supplied MCP and authorization endpoints."""
        if self._custom_http is None:
            self._custom_http = without_cookies(
                httpx.AsyncClient(
                    timeout=15, follow_redirects=False, trust_env=False, transport=PublicOnly()
                )
            )
        return self._custom_http

    async def aclose(self) -> None:
        if self._custom_http is not None:
            await self._custom_http.aclose()
        if self._public_http is not None:
            await self._public_http.aclose()
        for provider in self._set_up.values():
            await provider.http.aclose()
        if self.web_monitors is not None:
            await self.web_monitors.aclose()


def providers_from_config() -> Providers:
    """The providers whose client ID and secret the key file holds, and those that need none."""
    set_up: list[Provider] = [
        Provider(definition.app(), _http()) for definition in KEY_DEFINITIONS.values()
    ]
    for name, definition in _DEFINITIONS.items():
        if name == "reddit":
            try:
                config.reddit_access(config.secret("REDDIT_CLIENT_ID"))
            except ValueError:
                continue
        if definition.secrets is None:
            set_up.append(Provider(definition.app("", ""), _http()))
            continue
        values = [config.secret(name) for name in definition.secrets]
        if all(values):
            set_up.append(Provider(definition.app(*values), _http()))
    for app in apps.APPS:
        if connects_with_key(app):
            set_up.append(Provider(api_keys.key_app(app), _http()))
        elif signs_in_through_mcp(app) or signs_in_through_api(app):
            definition = _mcp_sign_in(app) if signs_in_through_mcp(app) else _api_sign_in(app)
            at_own_address = address_asked(app) is not None
            if definition.secrets is None:
                set_up.append(Provider(definition.app("", ""), _http(public_only=at_own_address)))
                continue
            client_id, client_secret = (config.secret(name) for name in definition.secrets)
            if client_id and client_secret:
                set_up.append(Provider(definition.app(client_id, client_secret), _http()))
    return Providers(*set_up, web_monitors=web_monitors_from_config())


def _key(provider: Provider, connection_id: str, *, refused: str | None) -> str:
    key = load_key(connection_id)
    if key is None:
        raise ProviderError("needs_reconnect", "Atlas has no key for it on file.")
    if refused is not None:
        raise ProviderError(
            "needs_reconnect", f"{provider.app.name} no longer accepts the key Atlas has."
        )
    return key


def _http(*, public_only: bool = False) -> httpx.AsyncClient:
    """An HTTP client for a provider; `public_only`, one that reaches public https hosts alone,
    for an app at an address the rep gives."""
    if public_only:
        return httpx.AsyncClient(timeout=_TIMEOUT, transport=PublicOnly())
    return httpx.AsyncClient(timeout=_TIMEOUT)


async def consent_url(
    provider: Provider, *, redirect_uri: str, state: str, challenge: str, at: str | None = None
) -> str:
    """The provider's consent page, asking for every scope Atlas uses; `challenge` is the
    sign-in's PKCE challenge, left out by a provider that takes none (Slack and Notion); `at`,
    the address the rep gave an app at their own address (n8n). Raises OAuthError when the
    provider refuses to register the profile (Apollo), httpx errors when it can't be reached
    (`public_address.NotPublic` when a host it would reach isn't public)."""
    definition = _signing_in(provider.app.provider, at)
    return await definition.consent(
        provider.app, provider.http, redirect_uri=redirect_uri, state=state, challenge=challenge
    )


async def exchange_code(
    provider: Provider,
    *,
    code: str,
    verifier: str,
    redirect_uri: str,
    now: float,
    at: str | None = None,
) -> Tokens:
    """The tokens the consent page's one-time code stands for, `now` being Unix seconds, from the
    sign-in at `at` for an app at the rep's own address. Raises OAuthError."""
    return await _signing_in(provider.app.provider, at).exchange(
        provider.app,
        provider.http,
        code=code,
        verifier=verifier,
        redirect_uri=redirect_uri,
        now=now,
    )


def products(
    provider: str, scopes: tuple[str, ...], settings: Mapping[str, str] | None = None
) -> list[str]:
    """The products `scopes` let Atlas use at `provider`, in the order Settings lists them."""
    if provider == "xquik":
        return ["Xquik public research"]
    if provider == "x_official":
        return ["X official public research"]
    if provider == "youtube":
        return ["YouTube Data API"]
    if provider == "scrapecreators":
        return scrapecreators.products(settings or {})
    definition = _definition(provider)
    return definition.products(scopes) if definition is not None else []


async def account(provider: Provider, tokens: Tokens) -> Account:
    """The account from the provider lookup or token exchange; raises OAuthError."""
    lookup = _signing_in(provider.app.provider).account
    if lookup is not None:
        return await lookup(provider.http, tokens)
    if tokens.account is not None:
        return tokens.account
    raise oauth.OAuthError("no_account", "The provider sent no authorization identity.")


def connects_by_key(provider: str) -> bool:
    """Whether the rep connects `provider` with a key they paste rather than a sign-in."""
    return key_definition(provider) is not None


async def check_key(
    provider: Provider, key: str, settings: Mapping[str, str] | None = None
) -> KeyAccount:
    """Whose account `key` is at a key provider, once its test read works, with what the rep
    should know of the `settings` asked beside it (`KeyAccount.notice`). Raises KeyRefused in the
    rep's words."""
    definition = key_definition(provider.app.provider)
    if definition is None:
        raise KeyError(f"{provider.app.provider} isn't a provider the user connects with a key")
    return await definition.check(provider.http, key, settings or {})
