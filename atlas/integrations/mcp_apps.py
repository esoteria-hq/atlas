"""An app of the apps table (`atlas.apps`) reached through its MCP server, with no code of the
app's own: its sign-in the MCP way (`mcp_sign_in`), who signed in, its actions (the server's tool
list) and running one of them. An app at the user's own address (n8n, ActiveCampaign) is reached
at the address the user gave (`at`), each address a connection of its own.
"""

from dataclasses import replace
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas import config
from atlas.apps import App, McpRoute, address_asked, app_named
from atlas.credential_privacy import without_secrets
from atlas.integrations import api_request_identity, app_actions, mcp, mcp_sign_in, treg_mcp
from atlas.integrations.app_actions import AppAction, cut_short
from atlas.integrations.errors import ProviderError
from atlas.integrations.mcp_sign_in import McpServer
from atlas.integrations.oauth import Account, OAuthApp, OAuthError
from atlas.integrations.public_address import address_refusal, local_or_public_address_refusal
from atlas.integrations.tokens import Tokens
from atlas.sales_arguments import check_arguments
from atlas.sales_policy import DENIED, SALES_SHELVES, app_runs


class AddressRefused(ValueError):
    """The address the user typed for an app at their own address won't do; says why, in their
    words."""


class NoAddress(LookupError):
    """An app at the user's own address was reached with no address: the user gives it before its
    sign-in, and the connection keeps it."""


def mcp_server(app: App, at: str | None = None) -> McpServer:
    """The app's MCP server, as its sign-in asks for it; for an app at the user's own address, the
    one at `at`, the address the user gave, its registration kept for that address alone. Its
    issuer, should the server's metadata name none, is the server's own origin. Raises NoAddress
    for an app at the user's own address without `at`."""
    route = cast(McpRoute, app.route)
    at_own_address = address_asked(app) is not None
    if at_own_address and not at:
        raise NoAddress(f"Atlas doesn't know where your {app.name} is: connect it again.")
    address = f"{at}{route.address}" if at_own_address else route.address
    origin = urlsplit(address)
    return McpServer(
        provider=app.id,
        name=app.name,
        resource=address,
        issuer=f"{origin.scheme}://{origin.netloc}",
        scopes=route.scopes,
        issuer_named=route.issuer_named,
        refreshes=route.refreshes,
        at=at if at_own_address else None,
        consent_asks=route.consent_asks,
        revokes_by_bearer=route.revokes_by_bearer,
    )


def own_address(app: App, typed: str) -> str:
    """The address the user `typed` for `app`, an app at their own address, as Atlas keeps it:
    https when they gave no scheme, without the path its MCP server is at there when they pasted
    the server's whole address, and without a closing slash. Self-hosted Atlas allows http or
    https on localhost, LAN, or public hosts (still blocking link-local metadata); hosted Atlas
    requires https on a public host."""
    given = typed.strip()
    address = given if "://" in given else f"https://{given}"
    allow_loopback = config.capabilities().allow_loopback_endpoints
    refusal = (
        local_or_public_address_refusal(address) if allow_loopback else address_refusal(address)
    )
    if refusal is not None:
        raise AddressRefused(f"Atlas can't sign in to {app.name} at {given}: {refusal}")
    path = cast(McpRoute, app.route).address
    kept = address.rstrip("/")
    if path and kept.endswith(path):
        kept = kept.removesuffix(path).rstrip("/")
    parts = urlsplit(kept)
    scheme = parts.scheme.lower() if allow_loopback and parts.scheme.lower() == "http" else "https"
    return f"{scheme}://{parts.netloc.lower()}{parts.path}"


def oauth_app(app: App, client_id: str = "", client_secret: str = "") -> OAuthApp:
    """The app's sign-in as the providers list holds it: with the client Esoteria registered with
    the vendor, from the key file, where its entry names one (Asana's); else with none, as each
    profile registers its own at its first sign-in. An app at the user's own address names no
    sign-in server either, as each user's is theirs."""
    route = cast(McpRoute, app.route)
    origin = urlsplit(route.address)
    return OAuthApp(
        provider=app.id,
        name=app.name,
        client_id=client_id,
        client_secret=client_secret,
        authorize_url=f"{origin.scheme}://{origin.netloc}" if origin.scheme else "",
        token_url="",
        scopes=route.scopes,
    )


async def consent_url(
    app: OAuthApp,
    http: httpx.AsyncClient,
    *,
    redirect_uri: str,
    state: str,
    challenge: str,
    at: str | None = None,
) -> str:
    """The app's page, the profile registered with its sign-in server first when it isn't yet
    for this return address (and, for an app at the user's own address, at `at`). Raises
    OAuthError, httpx errors when the app can't be reached (`public_address.NotPublic` for a
    host that isn't public)."""
    return await mcp_sign_in.consent_url(
        _server(app, at), http, redirect_uri=redirect_uri, state=state, challenge=challenge
    )


async def exchange_code(
    app: OAuthApp,
    http: httpx.AsyncClient,
    *,
    code: str,
    verifier: str,
    redirect_uri: str,
    now: float,
    at: str | None = None,
) -> Tokens:
    """The tokens the app's page's code stands for, carrying `at`, the user's own address, for an
    app at it. Raises OAuthError."""
    tokens = await mcp_sign_in.exchange_code(
        _server(app, at), http, code=code, verifier=verifier, redirect_uri=redirect_uri, now=now
    )
    return replace(tokens, api_domain=at) if at else tokens


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    """Fresh tokens for `tokens` from the app's sign-in server (for an app at the user's own
    address, at the address they carry, which the fresh ones carry too). Raises SignedOut when the
    server refuses the refresh (`mcp_sign_in.refresh`), OAuthError for any other refusal or when
    the table no longer has the app, or such an app no address."""
    fresh = await mcp_sign_in.refresh(_server(app, tokens.api_domain), http, tokens, now=now)
    return replace(fresh, api_domain=tokens.api_domain)


async def revoke(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    """Sign Atlas out at the app's sign-in server (for an app at the user's own address, at the
    address the tokens carry), where it has a revocation endpoint; nothing happens where it has
    none. Raises httpx errors when it can't be reached or refuses, OAuthError when the table no
    longer has the app, or such an app no address."""
    await mcp_sign_in.revoke(_server(app, tokens.api_domain), http, tokens)


async def account(app: App, http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """Who signed in, read through the tool the app's entry names: their email there and the
    account key its fields make. An app with no such read is one account, whoever signs in, so
    signing in again replaces its connection. For an app at the user's own address, the address
    (in the tokens) joins the account key, so each address is a connection of its own, shown as
    its host where the read gives no email. Raises OAuthError."""
    at = tokens.api_domain or None
    try:
        server = mcp_server(app, at)
    except NoAddress as error:
        raise OAuthError("no_address", str(error)) from error
    read = app.who_signed_in
    signed_in = Account("", "")
    if read is not None:
        try:
            answer = await mcp.call_tool(
                http,
                server.resource,
                tokens.access_token,
                read.action,
                dict(read.arguments),
                server=app.name,
            )
            if app.id == "treg":
                treg_mcp.validate_answer(read.action, answer)
        except (ProviderError, httpx.HTTPError) as error:
            raise OAuthError("profile_failed", str(error)) from error
        signed_in = app_actions.signed_in(app, read, answer)
    if server.at is None:
        return signed_in
    return replace(
        signed_in,
        address=signed_in.address or urlsplit(server.at).netloc,
        member=":".join(part for part in (server.at, signed_in.member) if part),
    )


async def actions(
    app: App, http: httpx.AsyncClient, access_token: str, *, at: str | None = None
) -> list[AppAction]:
    """Every tool the app's MCP server lists (at `at`, for an app at the user's own address), as
    app actions: the tool's own input schema and annotations, its description cut short. Raises
    ProviderError, httpx errors when the server doesn't answer."""
    tools = await mcp.list_tools(http, _at(app, at), access_token, server=app.name)
    return [
        AppAction(
            tool.name, cut_short(tool.description), tool.input_schema, annotations=tool.annotations
        )
        for tool in tools
        if app.shelf not in SALES_SHELVES or app_runs(app, tool.name) != "never"
    ]


async def run(
    app: App,
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: dict[str, Any],
    *,
    at: str | None = None,
) -> dict[str, Any]:
    """The app's tool `action` called with `arguments` (at `at`, for an app at the user's own
    address): what it answered. Sales-only exclusions are enforced before dispatch. Raises
    ProviderError, httpx errors when the server doesn't answer."""
    sales = app.shelf in SALES_SHELVES
    if sales:
        if app_runs(app, action) == "never":
            raise ProviderError("not_allowed", DENIED)
        try:
            check_arguments(app.id, action, arguments)
        except ValueError as error:
            raise ProviderError("not_allowed", str(error)) from error
    if app.id == "treg":
        arguments = treg_mcp.prepare_arguments(action, arguments)
        if action in treg_mcp.PAID_ACTIONS:
            arguments = treg_mcp.with_idempotency(
                action, arguments, api_request_identity.idempotency_key()
            )
    answer = await mcp.call_tool(
        http, _at(app, at), access_token, action, arguments, server=app.name
    )
    if app.id == "treg":
        treg_mcp.validate_answer(action, answer)
    return without_secrets(answer, credentials=False) if sales else answer


def _at(app: App, at: str | None) -> str:
    try:
        return mcp_server(app, at).resource
    except NoAddress as error:
        raise ProviderError("needs_reconnect", str(error)) from error


def _server(app: OAuthApp, at: str | None) -> McpServer:
    entry = app_named(app.provider)
    if entry is None:
        raise OAuthError("no_app", f"Atlas doesn't know {app.name}.")
    try:
        server = mcp_server(entry, at or None)
    except NoAddress as error:
        raise OAuthError("no_address", str(error)) from error
    given = (app.client_id, app.client_secret) if app.client_id else None
    return replace(server, client=given)
