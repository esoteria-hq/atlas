"""GitHub App user authorization; expiring credentials stay in the Server key store."""

from typing import Any, cast

import httpx

from atlas.integrations.oauth import Account, OAuthApp, OAuthError, SignedOut
from atlas.integrations.oauth import consent_url as consent_url
from atlas.integrations.tokens import Tokens

# The key file's name for the GitHub App's webhook secret, which signs every delivery.
WEBHOOK_SECRET = "GITHUB_APP_WEBHOOK_SECRET"


def github_app(client_id: str, client_secret: str) -> OAuthApp:
    return OAuthApp(
        "github",
        "GitHub",
        client_id,
        client_secret,
        "https://github.com/login/oauth/authorize",
        "https://github.com/login/oauth/access_token",
        ("offline_access",),
    )


def products(_scopes: tuple[str, ...]) -> list[str]:
    return ["Repositories"]


def _tokens(response: httpx.Response, now: float) -> Tokens:
    response.raise_for_status()
    answer = cast(dict[str, Any], response.json())
    if answer.get("error"):
        raise OAuthError(str(answer["error"]))
    if not answer.get("access_token") or not answer.get("refresh_token"):
        raise OAuthError("no_expiring_token", "Enable expiring GitHub App user tokens.")
    return Tokens(
        str(answer["access_token"]),
        str(answer["refresh_token"]),
        now + float(answer["expires_in"]),
        (),
    )


async def exchange_code(
    app: OAuthApp,
    http: httpx.AsyncClient,
    *,
    code: str,
    verifier: str,
    redirect_uri: str,
    now: float,
) -> Tokens:
    response = await http.post(
        app.token_url,
        headers={"Accept": "application/json"},
        data={
            "client_id": app.client_id,
            "client_secret": app.client_secret,
            "code": code,
            "code_verifier": verifier,
            "redirect_uri": redirect_uri,
        },
    )
    return _tokens(response, now)


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    response = await http.post(
        app.token_url,
        headers={"Accept": "application/json"},
        data={
            "grant_type": "refresh_token",
            "refresh_token": tokens.refresh_token,
            "client_id": app.client_id,
            "client_secret": app.client_secret,
        },
    )
    try:
        return _tokens(response, now)
    except OAuthError as error:
        if error.error in {"bad_refresh_token", "invalid_grant", "expired_token"}:
            raise SignedOut(error.error) from error
        raise


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    response = await http.get(
        "https://api.github.com/user",
        headers={
            "Authorization": "Bearer " + tokens.access_token,
            "Accept": "application/vnd.github+json",
        },
    )
    response.raise_for_status()
    body = cast(dict[str, Any], response.json())
    return Account(str(body["login"]).lower(), str(body.get("name") or ""), member=str(body["id"]))


async def revoke(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    response = await http.request(
        "DELETE",
        f"https://api.github.com/applications/{app.client_id}/grant",
        auth=httpx.BasicAuth(app.client_id, app.client_secret),
        json={"access_token": tokens.access_token},
        headers={"Accept": "application/vnd.github+json"},
    )
    if response.status_code != 404:
        response.raise_for_status()
