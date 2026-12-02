"""Reddit web-app OAuth uses confidential Basic authentication and identity/read scopes only."""

import math
from typing import Any, cast
from urllib.parse import urlencode

import httpx

from atlas import config
from atlas.integrations.oauth import Account, OAuthApp, OAuthError, SignedOut
from atlas.integrations.research_http import read_json
from atlas.integrations.tokens import Tokens


def reddit_app(client_id: str, client_secret: str) -> OAuthApp:
    return OAuthApp(
        "reddit",
        "Reddit",
        client_id,
        client_secret,
        "https://www.reddit.com/api/v1/authorize",
        "https://www.reddit.com/api/v1/access_token",
        ("identity", "read"),
    )


def consent_url(app: OAuthApp, *, redirect_uri: str, state: str, challenge: str) -> str:
    config.reddit_access(app.client_id)
    return (
        app.authorize_url
        + "?"
        + urlencode(
            {
                "client_id": app.client_id,
                "response_type": "code",
                "redirect_uri": redirect_uri,
                "state": state,
                "duration": "permanent",
                "scope": "identity read",
            }
        )
    )


async def token(
    app: OAuthApp,
    http: httpx.AsyncClient,
    form: dict[str, str],
    now: float,
    previous: Tokens | None = None,
) -> Tokens:
    access = config.reddit_access(app.client_id)
    response = await http.post(
        app.token_url,
        data=form,
        auth=httpx.BasicAuth(app.client_id, app.client_secret),
        headers={"User-Agent": access.user_agent},
        follow_redirects=False,
        timeout=15,
    )
    if response.is_error:
        if previous and response.status_code in {400, 401, 403}:
            raise SignedOut("invalid_grant")
        raise OAuthError("reddit_refused")
    raw: Any = response.json()
    if not isinstance(raw, dict):
        raise OAuthError("invalid_tokens")
    value = cast(dict[str, Any], raw)
    bearer, refresh = value.get("access_token"), value.get("refresh_token")
    if not isinstance(bearer, str) or not bearer:
        raise OAuthError("no_access_token")
    if not isinstance(refresh, str) or not refresh:
        refresh = previous.refresh_token if previous else None
    if not refresh:
        raise OAuthError("no_refresh_token")
    scopes = tuple(str(value.get("scope") or "").split()) or (previous.scopes if previous else ())
    if not {"identity", "read"} <= set(scopes) or set(scopes) - {"identity", "read"}:
        raise OAuthError("unsupported_scopes")
    expires = float(value.get("expires_in", 3600))
    if not math.isfinite(expires) or not 0 < expires <= 86400:
        raise OAuthError("invalid_expiry")
    return Tokens(bearer, refresh, now + expires, scopes)


async def exchange_code(
    app: OAuthApp,
    http: httpx.AsyncClient,
    *,
    code: str,
    verifier: str,
    redirect_uri: str,
    now: float,
) -> Tokens:
    return await token(
        app,
        http,
        {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri},
        now,
    )


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    return await token(
        app,
        http,
        {"grant_type": "refresh_token", "refresh_token": tokens.refresh_token},
        now,
        tokens,
    )


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    access = config.reddit_access()
    raw = await read_json(
        http,
        "https://oauth.reddit.com/api/v1/me",
        headers={"Authorization": "Bearer " + tokens.access_token, "User-Agent": access.user_agent},
    )
    if not isinstance(raw, dict):
        raise OAuthError("no_account")
    raw = cast(dict[str, Any], raw)
    if not isinstance(raw.get("id"), str) or not isinstance(raw.get("name"), str):
        raise OAuthError("no_account")
    return Account("", str(raw["name"]), member=str(raw["id"]))


def products(scopes: tuple[str, ...]) -> list[str]:
    return ["Public discussions"] if "read" in scopes else []
