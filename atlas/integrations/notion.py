"""Notion public OAuth: selected pages, workspace identity and rotating server-side tokens."""

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlencode

import httpx

from atlas.integrations.json_shapes import json_object
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.integrations.oauth import Account, OAuthApp, OAuthError, SignedOut
from atlas.integrations.tokens import Tokens
from atlas.workspace import Workspace

API = "https://api.notion.com/v1/"
VERSION = "2026-03-11"


def notion_app(client_id: str, client_secret: str) -> OAuthApp:
    return OAuthApp(
        "notion",
        "Notion",
        client_id,
        client_secret,
        API + "oauth/authorize",
        API + "oauth/token",
        ("Notion",),
    )


def consent_url(app: OAuthApp, *, redirect_uri: str, state: str, challenge: str) -> str:
    return (
        app.authorize_url
        + "?"
        + urlencode(
            {
                "client_id": app.client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "owner": "user",
                "state": state,
            }
        )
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
    answer = await _grant(
        app, http, {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}
    )
    owner = json_object(answer.get("owner"))
    user = json_object(owner.get("user")) or owner
    member = user.get("id")
    workspace_id = answer.get("workspace_id")
    if (
        not isinstance(member, str)
        or not member
        or not isinstance(workspace_id, str)
        or not workspace_id
    ):
        raise OAuthError("no_account", "Notion sent no person or workspace identity.")
    address = str(json_object(user.get("person")).get("email") or member).lower()
    identity = Account(
        address,
        str(user.get("name") or ""),
        Workspace(workspace_id, str(answer.get("workspace_name") or "Notion"), ""),
        member,
    )
    return _tokens(answer, now, identity)


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    try:
        answer = await _grant(
            app, http, {"grant_type": "refresh_token", "refresh_token": tokens.refresh_token}
        )
    except OAuthError as error:
        if error.error == "invalid_grant":
            raise SignedOut(error.error, error.description) from error
        raise
    return _tokens(answer, now, tokens.account)


async def check_key(http: httpx.AsyncClient, auth: Mapping[str, str]) -> KeyAccount:
    """Which workspace an internal integration's secret carried in `auth` is in, as the
    integration it is: it reads only the pages shared with it. Raises KeyRefused in the user's
    words."""
    try:
        response = await http.get(API + "users/me", headers={**auth, "Notion-Version": VERSION})
    except httpx.HTTPError as error:
        raise KeyRefused("Notion didn't answer. Nothing was saved; try again.") from error
    if response.status_code == 401:
        raise KeyRefused(
            "Notion didn't take that secret. Copy your integration's secret again and paste it"
            " here."
        )
    me = json_object(response.json()) if response.is_success else {}
    bot = json_object(me.get("bot"))
    member = me.get("id")
    if not isinstance(member, str) or not member or me.get("type") != "bot":
        raise KeyRefused("Notion didn't say which integration that secret is. Try again.")
    name = str(me.get("name") or "Notion integration")
    workspace = Workspace(
        str(bot.get("workspace_id") or member), str(bot.get("workspace_name") or "Notion"), ""
    )
    # An integration has a name and no email, so no address.
    found = Account("", name, workspace, member)
    return KeyAccount(key=found.key, name=name, workspace=workspace, scopes=("Notion",))


async def revoke(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    """Revoke this authorization at Notion; errors leave local removal to its caller."""
    response = await http.post(
        API + "oauth/revoke",
        auth=httpx.BasicAuth(app.client_id, app.client_secret),
        headers={"Notion-Version": VERSION},
        json={"token": tokens.access_token},
    )
    if response.is_error:
        raise OAuthError("revoke_failed", "Notion refused to revoke Atlas's authorization.")


def products(scopes: tuple[str, ...]) -> list[str]:
    return ["Notion"] if "Notion" in scopes else []


async def _grant(app: OAuthApp, http: httpx.AsyncClient, body: dict[str, str]) -> dict[str, Any]:
    try:
        response = await http.post(
            app.token_url, auth=httpx.BasicAuth(app.client_id, app.client_secret), json=body
        )
    except httpx.HTTPError as error:
        raise OAuthError("unreachable", "Notion didn't answer.") from error
    try:
        answer = json_object(response.json())
    except ValueError as error:
        raise OAuthError("invalid_response", "Notion sent an unreadable answer.") from error
    if response.is_error or answer.get("error"):
        raise OAuthError(str(answer.get("error") or response.status_code))
    return answer


def _tokens(answer: dict[str, Any], now: float, identity: Account | None) -> Tokens:
    access, refresh_token = answer.get("access_token"), answer.get("refresh_token")
    if (
        not isinstance(access, str)
        or not access
        or not isinstance(refresh_token, str)
        or not refresh_token
    ):
        raise OAuthError("no_tokens", "Notion sent no usable token pair.")
    expires = answer.get("expires_in")
    # Notion omits expiry for tokens that remain valid until revoked; refresh on a 401.
    until = now + float(expires) if isinstance(expires, int | float) else None
    return Tokens(access, refresh_token, until, ("Notion",), account=identity)
