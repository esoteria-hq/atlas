"""Figma REST OAuth with Basic client authentication and stable user identity."""

from collections.abc import Mapping
from typing import Any, cast

import httpx

from atlas.integrations import bounded_http
from atlas.integrations.errors import ProviderError, retry_after
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.integrations.oauth import (
    Account,
    OAuthApp,
    OAuthError,
    SignedOut,
    bearer,
)
from atlas.integrations.oauth import (
    consent_url as consent_url,
)
from atlas.integrations.tokens import Tokens

API = "https://api.figma.com/v1/"
SCOPES = (
    "current_user:read",
    "file_content:read",
    "file_metadata:read",
    "file_versions:read",
    "file_comments:read",
    "file_comments:write",
    "library_content:read",
)
# Where Figma's API answers put exports and image fills. Its REST docs fix no host; their examples
# name these, and no other host is trusted with a download.
_ASSET_HOSTS = frozenset(
    {
        "figma-alpha-api.s3.us-west-2.amazonaws.com",
        "figma-alpha.s3-us-west-2.amazonaws.com",
        "figma-alpha.s3.us-west-2.amazonaws.com",
        "figma-downloads.s3.amazonaws.com",
        "s3-alpha-sig.figma.com",
    }
)
AUTHORING_NOTICE = (
    "Native editing is unavailable until Atlas has its own approved Figma "
    "MCP access. REST access covers reads, exports and comments."
)


def figma_app(client_id: str, client_secret: str) -> OAuthApp:
    return OAuthApp(
        "figma",
        "Figma",
        client_id,
        client_secret,
        "https://www.figma.com/oauth",
        API + "oauth/token",
        SCOPES,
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
        app,
        http,
        "token",
        {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": verifier,
            "redirect_uri": redirect_uri,
        },
    )
    return _tokens(answer, now, app.scopes)


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    try:
        answer = await _grant(app, http, "refresh", {"refresh_token": tokens.refresh_token})
    except OAuthError as error:
        if error.error in ("invalid_grant", "invalid_token", "401", "403"):
            raise SignedOut(error.error, error.description) from error
        raise
    return _tokens(answer, now, tokens.scopes, tokens.refresh_token)


async def _grant(
    app: OAuthApp, http: httpx.AsyncClient, path: str, form: dict[str, str]
) -> dict[str, Any]:
    try:
        response = await http.post(
            API + "oauth/" + path, auth=httpx.BasicAuth(app.client_id, app.client_secret), data=form
        )
        raw: object = response.json()
        answer = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
    except (httpx.HTTPError, ValueError) as error:
        raise OAuthError("unreachable", "Figma didn't return usable tokens.") from error
    if response.is_error or not answer or answer.get("error"):
        raise OAuthError(
            str(answer.get("error", response.status_code)) if answer else "invalid_response"
        )
    return answer


def _tokens(
    answer: dict[str, Any], now: float, scopes: tuple[str, ...], old_refresh: str = ""
) -> Tokens:
    access, refresh_token, expires = (
        answer.get("access_token"),
        answer.get("refresh_token") or old_refresh,
        answer.get("expires_in"),
    )
    if (
        not isinstance(access, str)
        or not access
        or not isinstance(refresh_token, str)
        or not refresh_token
        or not isinstance(expires, int | float)
        or expires <= 0
    ):
        raise OAuthError("no_tokens", "Figma sent no usable token pair or expiry.")
    granted = answer.get("scope")
    return Tokens(
        access,
        refresh_token,
        now + expires,
        tuple(granted.replace(",", " ").split()) if isinstance(granted, str) else scopes,
    )


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    try:
        return await _whose(http, bearer(tokens.access_token))
    except ProviderError as error:
        raise OAuthError("account_lookup_failed", str(error)) from error


async def check_key(http: httpx.AsyncClient, auth: Mapping[str, str]) -> KeyAccount:
    """Whose Figma a personal access token carried in `auth` is, once the read a sign-in makes
    works with it. Raises KeyRefused in the user's words."""
    try:
        found = await _whose(http, auth)
    except ProviderError as error:
        if error.kind in ("token_refused", "not_allowed"):
            raise KeyRefused(
                "Figma didn't take that token. Make a new personal access token and paste it here."
            ) from error
        raise KeyRefused("Figma didn't answer. Nothing was saved; try again.") from error
    except OAuthError as error:
        raise KeyRefused("Figma didn't say whose that token is. Try again.") from error
    return KeyAccount(key=found.key, name=found.name, address=found.address, scopes=SCOPES)


async def _whose(http: httpx.AsyncClient, auth: Mapping[str, str]) -> Account:
    answer = await request(http, auth, "GET", "me")
    member = answer.get("id")
    if not isinstance(member, str) or not member:
        raise OAuthError("no_account", "Figma sent no stable user identity.")
    return Account(
        str(answer.get("email") or member).lower(), str(answer.get("handle") or ""), member=member
    )


def products(scopes: tuple[str, ...]) -> list[str]:
    return ["Figma"] if "file_content:read" in scopes else []


async def request(
    http: httpx.AsyncClient,
    auth: Mapping[str, str],
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    writing = method != "GET"
    uncertain = "Couldn't confirm the comment. Check Figma before retrying."
    try:
        response = await bounded_http.response(
            http,
            http.build_request(
                method,
                API + path,
                headers=dict(auth),
                params=params,
                json=body,
            ),
        )
    except httpx.HTTPError as error:
        raise ProviderError(
            "failed", uncertain if writing else "Figma didn't answer.", uncertain=writing
        ) from error
    except ProviderError as error:
        if not writing:
            raise
        raise ProviderError("failed", uncertain, uncertain=True) from error
    if response.status_code == 401:
        raise ProviderError("token_refused", "Figma no longer accepts Atlas's sign-in.")
    if response.status_code == 429:
        raise ProviderError(
            "rate_limited",
            "Figma is busy or this plan's quota is exhausted.",
            retry_after=retry_after(response),
        )
    if response.status_code in (403, 404):
        raise ProviderError(
            "not_allowed",
            (
                "Figma hasn't allowed access to this file or operation. Check file "
                "permissions and granted scopes."
            ),
        )
    try:
        raw: object = response.json()
        answer = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
    except ValueError as error:
        raise ProviderError(
            "failed",
            uncertain if writing else "Figma sent an unreadable answer.",
            uncertain=writing,
        ) from error
    if response.is_error or not answer or answer.get("err"):
        raise ProviderError(
            "failed", uncertain if writing else "Figma refused the request.", uncertain=writing
        )
    return answer


async def download(http: httpx.AsyncClient, url: str, most_bytes: int) -> tuple[bytes, str]:
    """Fetch an API-returned asset without credentials, redirects or arbitrary destinations."""
    from urllib.parse import urlsplit

    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in _ASSET_HOSTS
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
    ):
        raise ProviderError("not_allowed", "Figma returned an unsupported asset destination.")
    request = http.build_request("GET", url)
    for name in ("authorization", "cookie"):
        if name in request.headers:
            del request.headers[name]
    try:
        response = await http.send(request, stream=True, auth=None, follow_redirects=False)
        try:
            if response.status_code != 200:
                raise ProviderError(
                    "failed",
                    "The Figma asset expired or could not be fetched. Request a fresh export.",
                )
            content = bytearray()
            async for chunk in response.aiter_bytes():
                if len(content) + len(chunk) > most_bytes:
                    raise ProviderError("failed", "The Figma export exceeds Atlas's file limit.")
                content.extend(chunk)
            return bytes(content), response.headers.get("content-type", "").split(";")[0]
        finally:
            await response.aclose()
    except httpx.HTTPError as error:
        raise ProviderError(
            "failed", "The Figma asset download failed. Request a fresh export."
        ) from error
