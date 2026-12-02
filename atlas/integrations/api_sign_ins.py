"""Signing in to an app of the apps table through its own API (`ApiRoute.sign_in`), with no code of
the app's own, either of two ways. Through the app Esoteria registers with the vendor
(`EsoteriasApp`, Copper's): its client id and secret come from the key file, the consent page
asks the entry's scopes with no PKCE (as Copper's docs give it), the code is exchanged with the
client's secret in the form, and a token that comes with no refresh token lasts until it is
refused, when the rep reconnects. Or by registering the profile itself at the vendor's own
authorization server (`RegistersItself`, Tomba's), the MCP way (`mcp_sign_in`): PKCE, dynamic
registration kept in the credentials folder, and no `resource` unless the API's metadata names
one. Registered regional apps use fixed authorities, comma-separated scopes and offline consent
where declared; API domains must match the selected region, refresh retains account binding,
and declared regional revocation keeps tokens out of URLs. The app is looked up by provider id
at each step."""

from dataclasses import replace
from typing import Any, cast
from urllib.parse import urlencode, urljoin

import httpx

from atlas.apps import ApiRoute, App, EsoteriasApp, RegistersItself, app_named
from atlas.integrations import api_regions, mcp_sign_in
from atlas.integrations.mcp_sign_in import McpServer
from atlas.integrations.oauth import OAuthApp, OAuthError, SignedOut
from atlas.integrations.tokens import Tokens

# The refusals of a refresh that mean the rep's sign-in is gone.
_SIGNED_OUT = frozenset({"invalid_grant"})


def oauth_app(app: App, client_id: str = "", client_secret: str = "") -> OAuthApp:
    """The app's sign-in as the providers list holds it: Esoteria's client, from the key file,
    and the vendor's pages; or, for an app the profile registers itself with, no client (each
    profile's is its own) and the authorization server as its address."""
    sign_in = _sign_in(app)
    if isinstance(sign_in, EsoteriasApp):
        return OAuthApp(
            provider=app.id,
            name=app.name,
            client_id=client_id,
            client_secret=client_secret,
            authorize_url=sign_in.authorize_url,
            token_url=sign_in.token_url,
            scopes=sign_in.scopes,
        )
    return OAuthApp(
        provider=app.id,
        name=app.name,
        client_id="",
        client_secret="",
        authorize_url=sign_in.issuer,
        token_url="",
        scopes=sign_in.scopes,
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
    """The vendor's consent page. For an app the profile registers itself with, the profile
    registers first when it isn't yet for this return address. Raises OAuthError, httpx errors
    when the vendor can't be reached."""
    app = api_regions.regional_app(app, at)
    sign_in = _sign_in(_entry(app))
    if isinstance(sign_in, RegistersItself):
        return await mcp_sign_in.consent_url(
            _server(app), http, redirect_uri=redirect_uri, state=state, challenge=challenge
        )
    query = {
        "response_type": "code",
        "client_id": app.client_id,
        "redirect_uri": redirect_uri,
        "scope": sign_in.scope_separator.join(sign_in.scopes),
        "state": state,
    }
    query.update(sign_in.consent_asks)
    return f"{app.authorize_url}?{urlencode(query)}"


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
    """The tokens the consent page's one-time code stands for, `now` being Unix seconds. Raises
    OAuthError."""
    app = api_regions.regional_app(app, at)
    if isinstance(_sign_in(_entry(app)), RegistersItself):
        return await mcp_sign_in.exchange_code(
            _server(app), http, code=code, verifier=verifier, redirect_uri=redirect_uri, now=now
        )
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": app.client_id,
        "client_secret": app.client_secret,
    }
    answer = _answer(await http.post(app.token_url, data=form))
    domain = api_regions.checked_domain(app, answer.get("api_domain"))
    tokens = _tokens(answer, now=now)
    return replace(
        tokens,
        api_domain=domain,
        scopes=tokens.scopes or app.scopes or _sign_in(_entry(app)).scopes,
    )


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    """Fresh tokens for `tokens`. A sign-in that gave no refresh token (Copper's, whose token
    never runs out) can't be refreshed: once its token is refused, the rep reconnects. Raises
    SignedOut when the vendor refuses the refresh token, OAuthError for any other refusal."""
    if isinstance(_sign_in(_entry(app)), RegistersItself):
        return await mcp_sign_in.refresh(_server(app), http, tokens, now=now)
    if not tokens.refresh_token:
        raise SignedOut("no_refresh_token")
    app = api_regions.regional_app(app, tokens.api_domain or None)
    form = {
        "grant_type": "refresh_token",
        "refresh_token": tokens.refresh_token,
        "client_id": app.client_id,
        "client_secret": app.client_secret,
    }
    try:
        answer = _answer(await http.post(app.token_url, data=form))
    except OAuthError as refused:
        if refused.error in _SIGNED_OUT:
            raise SignedOut(refused.error) from refused
        raise
    domain = api_regions.checked_domain(app, answer.get("api_domain", tokens.api_domain))
    return replace(
        _tokens(answer, now=now, before=tokens), api_domain=domain, organization=tokens.organization
    )


async def revoke(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    """Sign Atlas out at the vendor where it has a way: an app the profile registers itself
    with, at its revocation endpoint; Copper publishes none, so only Atlas's copy goes. Raises
    httpx errors when the vendor can't be reached or refuses."""
    sign_in = _sign_in(_entry(app))
    if isinstance(sign_in, RegistersItself):
        await mcp_sign_in.revoke(_server(app), http, tokens)
    elif sign_in.revocation_path:
        app = api_regions.regional_app(app, tokens.api_domain or None)
        _answer(
            await http.post(
                urljoin(app.token_url, sign_in.revocation_path),
                data={"token": tokens.refresh_token or tokens.access_token},
            )
        )


def _entry(app: OAuthApp) -> App:
    entry = app_named(app.provider)
    if entry is None:
        raise OAuthError("no_app", f"Atlas doesn't know {app.name}.")
    return entry


def _sign_in(app: App) -> EsoteriasApp | RegistersItself:
    sign_in = cast(ApiRoute, app.route).sign_in
    if sign_in is None:
        raise OAuthError("no_sign_in", f"{app.name} connects with a key, not a sign-in.")
    return sign_in


def _server(app: OAuthApp) -> McpServer:
    """The vendor's authorization server, as MCP sign-in asks for it: its issuer and scopes, the
    API's address standing for the server, and no resource unless its metadata names one."""
    entry = _entry(app)
    sign_in = cast(RegistersItself, _sign_in(entry))
    return McpServer(
        provider=entry.id,
        name=entry.name,
        resource=cast(ApiRoute, entry.route).base,
        issuer=sign_in.issuer,
        scopes=sign_in.scopes,
        resource_by_default=False,
    )


def _tokens(answer: dict[str, Any], *, now: float, before: Tokens | None = None) -> Tokens:
    """The tokens a token answer gives: without an expiry, good until refused; without a
    refresh token, the one before, if any. Raises OAuthError."""
    access, refreshed = answer.get("access_token"), answer.get("refresh_token")
    if not isinstance(access, str) or not access:
        raise OAuthError("no_access_token", "The provider sent no access token.")
    lasts = answer.get("expires_in")
    scopes = tuple(str(answer.get("scope", "")).replace(",", " ").split())
    return Tokens(
        access_token=access,
        refresh_token=refreshed
        if isinstance(refreshed, str)
        else (before.refresh_token if before else ""),
        expires_at=now + float(lasts) if isinstance(lasts, int | float) else None,
        scopes=scopes or (before.scopes if before else ()),
    )


def _answer(response: httpx.Response) -> dict[str, Any]:
    """A token endpoint's JSON answer; raises OAuthError with its error code when it refused."""
    try:
        body: object = response.json()
    except ValueError:
        body = {}
    answer = cast(dict[str, Any], body) if isinstance(body, dict) else {}
    if response.is_error or answer.get("error"):
        raise OAuthError(
            str(answer.get("error", response.status_code)), str(answer.get("error_description", ""))
        )
    return answer
