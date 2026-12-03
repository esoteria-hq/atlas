"""What Atlas does with each provider the user signs in to (`Definition`: its client, consent
page, code exchange, refresh, products, whose account it is, signing out), and the definitions made
from an entry rather than code of its own: a finance app reached through its MCP server, and each
app of the apps table that signs in through its MCP server or its API. `integrations.providers`
holds every provider's definition by name."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import Protocol, cast

import httpx

from atlas.apps import ApiRoute, App, EsoteriasApp, McpRoute
from atlas.integrations import api_apps, api_sign_ins, mcp_apps
from atlas.integrations.access import Refresh
from atlas.integrations.finance_mcp import FinanceMcp
from atlas.integrations.oauth import Account, OAuthApp
from atlas.integrations.tokens import Tokens


class ConsentPage(Protocol):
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


class ConsentLink(Protocol):
    def __call__(self, app: OAuthApp, *, redirect_uri: str, state: str, challenge: str) -> str: ...


def at_once(link: ConsentLink) -> ConsentPage:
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


class CodeExchange(Protocol):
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
class OwnToken:
    """The user's own app with a provider whose sign-in can't return to a Self-hosted Atlas
    (Slack's returns only to https): the manifest the user makes it from, as the provider's page
    takes it, and the check of the token it shows once installed, pasted in place of a sign-in
    (`native_connectors.PastedToken`): whose account it is and the tokens to keep, with no
    refresh token and no expiry. The check raises KeyRefused in the user's words, httpx errors
    when the provider can't be reached."""

    manifest: Callable[[], str]
    check: Callable[[httpx.AsyncClient, str], Awaitable[tuple[Account, Tokens]]]


@dataclass(frozen=True)
class Definition:
    """What Atlas does with one provider, on any server."""

    app: Callable[..., OAuthApp]
    # The key file's names for the client ID and secret `app` is made from (old Atlas's names),
    # and any more of Esoteria's its sign-in needs (Link's publishable key), each given to `app`
    # in order; None for a provider that takes no client of Esoteria's, always set up.
    secrets: tuple[str, ...] | None
    # Its sign-in: the consent page, and exchanging the code the page gives for tokens.
    consent: ConsentPage
    exchange: CodeExchange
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
    # Where the user's own app gives a token to paste rather than a client to sign in through.
    own_token: OwnToken | None = None


def no_client(app: Callable[[], OAuthApp]) -> Callable[..., OAuthApp]:
    """The app of a provider that takes no client of Esoteria's, whatever the key file holds."""

    def made(*_secrets: str) -> OAuthApp:
        return app()

    return made


def finance_mcp(finance: FinanceMcp) -> Definition:
    """A finance provider reached through its MCP server: it takes no client of Esoteria's."""
    return Definition(
        app=no_client(finance.app),
        secrets=None,
        consent=finance.consent_url,
        exchange=finance.exchange_code,
        refresh=finance.refresh,
        products=lambda _scopes: [],
        account=finance.account,
        revoke=finance.revoke,
    )


def mcp_sign_in(entry: App, at: str | None = None) -> Definition:
    """What Atlas does with an app of the apps table that signs in through its MCP server; for one
    at the user's own address, a sign-in there starts and comes back at `at`."""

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
    return Definition(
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


def api_sign_in(entry: App, at: str | None = None) -> Definition:
    """What Atlas does with an app of the apps table that signs in through its API: through
    Esoteria's registered app (its client from the key file) or one the profile registers."""
    sign_in = cast(ApiRoute, entry.route).sign_in

    def app(client_id: str, client_secret: str) -> OAuthApp:
        return api_sign_ins.oauth_app(entry, client_id, client_secret)

    return Definition(
        app=app,
        secrets=sign_in.secrets if isinstance(sign_in, EsoteriasApp) else None,
        consent=partial(api_sign_ins.consent_url, at=at),
        exchange=partial(api_sign_ins.exchange_code, at=at),
        refresh=api_sign_ins.refresh,
        products=lambda _scopes: [],
        account=lambda http, tokens: api_apps.account(entry, http, tokens),
        revoke=api_sign_ins.revoke,
    )
