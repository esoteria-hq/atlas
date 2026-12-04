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
missing isn't set up, and Atlas doesn't offer it (Copper's among them), unless it is a native
connector the user saved their own app with (`own_apps`), set up with that app instead as
`Providers` is made and at once when the user saves one, or else one whose desktop app of
Esoteria's the key file holds (Google's and Microsoft's in the Mac download,
`NativeConnector.built_in`), set up with that (`ClientSource`). A provider that takes no
client of Esoteria's (Apollo, the apps signing in through their MCP servers and Tomba, where each
profile registers itself at its first sign-in, and every key provider) is always set up. Stripe is
both: a sign-in through Esoteria's Stripe App when the key file holds it, and a key provider always
(`Providers.signs_in` tells them apart). Tests build them on fakes instead.
"""

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import partial
from typing import Literal

import httpx

from atlas import apps, config
from atlas.apps import (
    address_asked,
    app_named,
    connects_with_key,
    signs_in,
    signs_in_through_api,
    signs_in_through_mcp,
)
from atlas.integrations import (
    api_keys,
    apollo,
    figma,
    github,
    google,
    hubspot,
    linear,
    link,
    microsoft,
    notion,
    oauth,
    own_apps,
    pipedrive,
    quickbooks,
    reddit_auth,
    salesforce,
    scrapecreators,
    slack,
    stripe,
    xero,
)
from atlas.integrations.access import Access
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
from atlas.integrations.own_apps import OwnApp
from atlas.integrations.perplexity_monitors import WebMonitors, web_monitors_from_config
from atlas.integrations.pipedrive import pipedrive_app
from atlas.integrations.public_address import PublicOnly
from atlas.integrations.salesforce import salesforce_app
from atlas.integrations.sign_in_definitions import (
    Definition,
    OwnToken,
    api_sign_in,
    at_once,
    finance_mcp,
    mcp_sign_in,
    no_client,
)
from atlas.integrations.slack import slack_app
from atlas.integrations.tokens import Tokens, load_key, load_tokens
from atlas.native_connectors import (
    NATIVE_CONNECTORS,
    BuiltInApp,
    NativeConnector,
    Shelf,
    in_page_order,
    native_connector,
)
from atlas.own_app_steps import OwnAppSteps

# A provider that hasn't answered within these is reported as not answering.
_TIMEOUT = httpx.Timeout(30.0, connect=10.0)


@dataclass(frozen=True)
class Provider:
    app: OAuthApp
    http: httpx.AsyncClient


# Where a native connector's client comes from, by precedence: Esoteria's hosted app in the key
# file, whose sign-in returns through the server's public address; the user's own app saved in the
# profile; or Esoteria's desktop app the Mac download carries (`NativeConnector.built_in`). Its
# sign-in's return address follows from it (`api.sign_ins.return_address`).
type ClientSource = Literal["esoterias", "own_app", "built_in"]


def _secrets(provider: str) -> tuple[str, ...] | None:
    """The key file's names for Esoteria's client with the native connector `provider`
    (`atlas.native_connectors`)."""
    connector = native_connector(provider)
    if connector is None:
        raise KeyError(f"{provider} isn't a native connector")
    return connector.secrets


# Every native connector's sign-in, each the user signs in to (`check_against`).
_DEFINITIONS: dict[str, Definition] = {
    "reddit": Definition(
        app=reddit_auth.reddit_app,
        secrets=_secrets("reddit"),
        consent=at_once(reddit_auth.consent_url),
        exchange=reddit_auth.exchange_code,
        refresh=reddit_auth.refresh,
        products=reddit_auth.products,
        account=reddit_auth.account,
        revoke=None,
    ),
    "github": Definition(
        app=github.github_app,
        secrets=_secrets("github"),
        consent=at_once(github.consent_url),
        exchange=github.exchange_code,
        refresh=github.refresh,
        products=github.products,
        account=github.account,
        revoke=github.revoke,
    ),
    "google": Definition(
        app=google_app,
        secrets=_secrets("google"),
        consent=at_once(oauth.consent_url),
        exchange=oauth.exchange_code,
        refresh=oauth.refresh,
        products=google.products,
        account=google.account,
        revoke=google.revoke,
    ),
    "microsoft": Definition(
        app=microsoft_app,
        secrets=_secrets("microsoft"),
        consent=at_once(oauth.consent_url),
        exchange=oauth.exchange_code,
        refresh=oauth.refresh,
        products=microsoft.products,
        account=microsoft.account,
        # Microsoft has no revoke a user's token can call: only Atlas's copy goes.
        revoke=None,
    ),
    "slack": Definition(
        app=slack_app,
        secrets=_secrets("slack"),
        consent=at_once(slack.consent_url),
        exchange=slack.exchange_code,
        refresh=slack.refresh,
        products=slack.products,
        account=slack.account,
        revoke=slack.revoke,
        revoke_takes_access_token=True,
        own_token=OwnToken(manifest=slack.manifest, check=slack.own_token),
    ),
    "linear": Definition(
        app=linear.linear_app,
        secrets=_secrets("linear"),
        consent=at_once(linear.consent_url),
        exchange=linear.exchange_code,
        refresh=linear.refresh,
        products=linear.products,
        account=linear.account,
        revoke=linear.revoke,
        revoke_takes_access_token=True,
    ),
    "figma": Definition(
        app=figma.figma_app,
        secrets=_secrets("figma"),
        consent=at_once(figma.consent_url),
        exchange=figma.exchange_code,
        refresh=figma.refresh,
        products=figma.products,
        account=figma.account,
        revoke=None,
    ),
    "notion": Definition(
        app=notion.notion_app,
        secrets=_secrets("notion"),
        consent=at_once(notion.consent_url),
        exchange=notion.exchange_code,
        refresh=notion.refresh,
        products=notion.products,
        account=None,
        revoke=notion.revoke,
        revoke_takes_access_token=True,
    ),
    "hubspot": Definition(
        app=hubspot_app,
        secrets=_secrets("hubspot"),
        consent=at_once(hubspot.consent_url),
        exchange=hubspot.exchange_code,
        refresh=hubspot.refresh,
        products=hubspot.products,
        account=hubspot.account,
        revoke=hubspot.revoke,
    ),
    "salesforce": Definition(
        app=salesforce_app,
        secrets=_secrets("salesforce"),
        consent=at_once(oauth.consent_url),
        exchange=salesforce.exchange_code,
        refresh=salesforce.refresh,
        products=salesforce.products,
        account=salesforce.account,
        revoke=salesforce.revoke,
    ),
    "pipedrive": Definition(
        app=pipedrive_app,
        secrets=_secrets("pipedrive"),
        consent=at_once(pipedrive.consent_url),
        exchange=pipedrive.exchange_code,
        refresh=pipedrive.refresh,
        products=pipedrive.products,
        account=pipedrive.account,
        revoke=pipedrive.revoke,
    ),
    "apollo": Definition(
        app=no_client(apollo_app),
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
        provider: finance_mcp(finance)
        for provider, finance in FINANCE_APPS.items()
        if isinstance(finance, FinanceMcp)
    },
    # Esoteria's Stripe App; Stripe is a key provider too (`KEY_DEFINITIONS`), so without the app
    # in the key file a rep still connects it by pasting a restricted key.
    "stripe": Definition(
        app=stripe.stripe_app,
        secrets=_secrets("stripe"),
        consent=at_once(stripe.consent_url),
        exchange=stripe.exchange_code,
        refresh=stripe.refresh,
        products=lambda _scopes: [],
        account=stripe.account,
        # Stripe Apps has no revoke Atlas can call: an admin uninstalls the app in Stripe.
        revoke=None,
    ),
    # Esoteria's Intuit app; only a QuickBooks admin can connect it.
    "quickbooks": Definition(
        app=quickbooks.quickbooks_app,
        secrets=_secrets("quickbooks"),
        consent=at_once(quickbooks.consent_url),
        exchange=quickbooks.exchange_code,
        refresh=quickbooks.refresh,
        products=lambda _scopes: [],
        account=quickbooks.account,
        revoke=quickbooks.revoke,
    ),
    # Esoteria's Link client, with Esoteria's Stripe publishable key; the rep's own wallet.
    "link": Definition(
        app=link.link_app,
        secrets=_secrets("link"),
        consent=at_once(oauth.consent_url),
        exchange=link.exchange_code,
        refresh=link.refresh,
        products=lambda _scopes: [],
        account=link.account,
        revoke=link.revoke,
    ),
    # Esoteria's Xero app; anyone with access to an organisation connects it, one at a time.
    "xero": Definition(
        app=xero.xero_app,
        secrets=_secrets("xero"),
        consent=at_once(oauth.consent_url),
        exchange=xero.exchange_code,
        refresh=xero.refresh,
        products=lambda _scopes: [],
        account=xero.account,
        revoke=xero.revoke,
    ),
}


def _definition(provider: str, at: str | None = None) -> Definition | None:
    """What Atlas does with a provider the rep signs in to: its own entry, or one made from its
    app's entry in the apps table as it is now (signing in at `at`, for an app at the rep's own
    address); None for any other provider."""
    if provider in _DEFINITIONS:
        return _DEFINITIONS[provider]
    if provider == "dataverse":
        from atlas.integrations import dataverse_oauth

        return Definition(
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

        return replace(api_sign_in(app, at), app=zoho_books.books_app, account=zoho_books.account)
    if app is not None and signs_in_through_api(app):
        return api_sign_in(app, at)
    return mcp_sign_in(app, at) if app is not None and signs_in_through_mcp(app) else None


def _signing_in(provider: str, at: str | None = None) -> Definition:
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
    pasted = {c.id for c in connectors if c.own_app is not None and c.own_app.token is not None}
    checked = {name for name, definition in _DEFINITIONS.items() if definition.own_token}
    if pasted != checked:
        raise ValueError(
            f"native connectors taking a pasted token and sign-ins checking one differ:"
            f" {sorted(pasted ^ checked)}"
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
        own_app_http: Callable[[], httpx.AsyncClient] | None = None,
    ) -> None:
        self._set_up = {provider.app.provider: provider for provider in set_up}
        self._sources: dict[str, ClientSource] = {
            name: "esoterias"
            for name, provider in self._set_up.items()
            if name in _DEFINITIONS and _DEFINITIONS[name].secrets and provider.app.client_id
        }
        # What a provider set up with the user's own app or Esoteria's desktop app reaches its
        # vendor with; tests reach their fakes.
        self._own_app_http = own_app_http or _http
        self._own_apps: dict[str, OwnApp] = {}
        # The client ID and secret ("" for a public client) of each of Esoteria's desktop apps
        # the key file holds, for a connector its hosted app isn't set up for.
        self._built_ins = {
            connector.id: client
            for connector in NATIVE_CONNECTORS
            if connector.id not in self._sources
            and (client := _built_in_client(connector)) is not None
        }
        for connector in NATIVE_CONNECTORS:
            steps = self.own_app_steps(connector.id)
            kept = own_apps.load(connector.id) if steps and steps.token is None else None
            if kept is not None:
                self._use(kept)
            elif connector.id in self._built_ins:
                self._use_built_in(connector.id)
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
        """The provider `name`, where it is set up; one the user's own app gives a token for
        (Slack, `PastedToken`) is set up with no client the first time it is asked for, so the
        token can be checked and its connections reached."""
        provider = self._set_up.get(name)
        steps = self.own_app_steps(name) if provider is None else None
        if steps is not None and steps.token is not None:
            app = _signing_in(name).app("", "")
            provider = self._set_up[name] = Provider(app, self._own_app_http())
        return provider

    def own_app_steps(self, name: str) -> OwnAppSteps | None:
        """How the user registers their own app with `name`, where this server offers one: a
        native connector with steps that isn't set up with Esoteria's hosted client."""
        connector = native_connector(name)
        if connector is None or self._sources.get(name) == "esoterias":
            return None
        return connector.own_app

    def client_source(self, name: str) -> ClientSource | None:
        """Where the client `name` signs in through comes from; None for a provider that isn't a
        native connector set up with a client."""
        return self._sources.get(name)

    def built_in(self, name: str) -> BuiltInApp | None:
        """Esoteria's desktop app with `name`, where the key file holds it and Esoteria's hosted
        client isn't set up: what `name` signs in through while the user saved no own app."""
        connector = native_connector(name)
        return connector.built_in if connector and name in self._built_ins else None

    def own_app(self, name: str) -> OwnApp | None:
        """The user's own app `name` is set up with; None where it is set up with none."""
        return self._own_apps.get(name)

    async def save_own_app(self, own: OwnApp) -> None:
        """Keep `own` and set its provider up with it at once, in place of an own app or Esoteria's
        desktop app it had, so Connect works straight after. Raises KeyError where this server
        offers no own app for its provider, or one whose token is pasted instead (Slack)."""
        steps = self.own_app_steps(own.provider)
        if steps is None or steps.token is not None:
            raise KeyError(f"{own.provider} takes no own app's client here")
        own_apps.save(own)
        await self._drop(own.provider)
        self._use(own)

    async def remove_own_app(self, name: str) -> None:
        """Forget the user's own app with `name`, which then signs in through Esoteria's desktop
        app where the key file holds it, and is set up no more where it doesn't."""
        own_apps.remove(name)
        await self._drop(name)
        if name in self._built_ins:
            self._use_built_in(name)

    def _use(self, own: OwnApp) -> None:
        app = _DEFINITIONS[own.provider].app(own.client_id, own.client_secret)
        self._set_up[own.provider] = Provider(app, self._own_app_http())
        self._sources[own.provider] = "own_app"
        self._own_apps[own.provider] = own

    def _use_built_in(self, name: str) -> None:
        app = _DEFINITIONS[name].app(*self._built_ins[name])
        self._set_up[name] = Provider(app, self._own_app_http())
        self._sources[name] = "built_in"

    async def _drop(self, name: str) -> None:
        self._own_apps.pop(name, None)
        if self._sources.get(name) in ("own_app", "built_in"):
            del self._sources[name]
            await self._set_up.pop(name).http.aclose()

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


def _built_in_client(connector: NativeConnector) -> tuple[str, str] | None:
    """The client ID and secret ("" for a public client) of Esoteria's desktop app with
    `connector`, where the key file holds every name its entry gives."""
    built_in = connector.built_in
    if built_in is None:
        return None
    client_id = config.secret(built_in.client_id)
    secret = config.secret(built_in.client_secret) if built_in.client_secret else ""
    return (client_id, secret) if client_id and secret is not None else None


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
            definition = mcp_sign_in(app) if signs_in_through_mcp(app) else api_sign_in(app)
            at_own_address = address_asked(app) is not None
            if definition.secrets is None:
                set_up.append(Provider(definition.app("", ""), _http(public_only=at_own_address)))
                continue
            client_id, client_secret = (config.secret(name) for name in definition.secrets)
            if client_id and client_secret:
                set_up.append(Provider(definition.app(client_id, client_secret), _http()))
    return Providers(*set_up, web_monitors=web_monitors_from_config())


def scopes_asked(provider: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The scopes Atlas's sign-in with the native connector `provider` asks for, and those it
    asks for as optional (HubSpot's), whichever client it signs in through."""
    app = _signing_in(provider).app("", "")
    return app.scopes, tuple(app.consent_params.get("optional_scope", "").split())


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


def own_app_manifest(provider: str) -> str:
    """The manifest the user makes their own app with `provider` from, where its token is
    pasted in place of a sign-in (Slack's). Raises KeyError for any other provider."""
    made = _signing_in(provider).own_token
    if made is None:
        raise KeyError(f"{provider} takes no token of the user's own app")
    return made.manifest()


async def own_token(provider: Provider, token: str) -> tuple[Account, Tokens]:
    """Whose the token the user's own app with `provider` showed is, and the tokens to keep,
    which never expire or refresh. Raises KeyError for a provider taking no such token,
    KeyRefused in the user's words, httpx errors when the provider can't be reached."""
    checks = _signing_in(provider.app.provider).own_token
    if checks is None:
        raise KeyError(f"{provider.app.provider} takes no token of the user's own app")
    return await checks.check(provider.http, token)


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
