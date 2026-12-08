"""Linear user OAuth and GraphQL transport, preserving refusals and uncertain writes."""

import re
from collections.abc import Mapping
from typing import Any, cast
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from atlas.integrations import bounded_http, oauth
from atlas.integrations.errors import ProviderError, retry_after
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.integrations.oauth import Account, OAuthApp, OAuthError, bearer
from atlas.integrations.tokens import Tokens
from atlas.workspace import Workspace

API = "https://api.linear.app/graphql"


def linear_app(client_id: str, client_secret: str) -> OAuthApp:
    return OAuthApp(
        "linear",
        "Linear",
        client_id,
        client_secret,
        "https://linear.app/oauth/authorize",
        "https://api.linear.app/oauth/token",
        ("read", "write"),
        {"actor": "user", "prompt": "consent"},
    )


def consent_url(app: OAuthApp, *, redirect_uri: str, state: str, challenge: str) -> str:
    from dataclasses import replace

    return oauth.consent_url(
        replace(
            app,
            consent_params={
                **app.consent_params,
                "scope": ",".join(app.scopes),
                "actor": "user",
                "prompt": "consent",
            },
        ),
        redirect_uri=redirect_uri,
        state=state,
        challenge=challenge,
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
    from dataclasses import replace

    tokens = await oauth.exchange_code(
        app, http, code=code, verifier=verifier, redirect_uri=redirect_uri, now=now
    )
    return replace(
        tokens, scopes=tuple(scope for part in tokens.scopes for scope in part.split(","))
    )


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    from dataclasses import replace

    result = await oauth.refresh(app, http, tokens, now=now)
    return replace(
        result, scopes=tuple(scope for part in result.scopes for scope in part.split(","))
    )


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    try:
        return await _whose(http, bearer(tokens.access_token))
    except ProviderError as error:
        raise OAuthError("account_lookup_failed", str(error)) from error


async def check_key(http: httpx.AsyncClient, auth: Mapping[str, str]) -> KeyAccount:
    """Whose Linear a personal API key carried in `auth` is, in its organization, once the read a
    sign-in makes works with it. Raises KeyRefused in the user's words."""
    try:
        found = await _whose(http, auth)
    except ProviderError as error:
        if error.kind == "token_refused":
            raise KeyRefused(
                "Linear didn't take that key. Make a new personal API key and paste it here."
            ) from error
        raise KeyRefused("Linear didn't answer. Nothing was saved; try again.") from error
    except OAuthError as error:
        raise KeyRefused("Linear didn't say whose that key is. Try again.") from error
    return KeyAccount(
        key=found.key,
        name=found.name,
        address=found.address,
        workspace=found.workspace,
        scopes=linear_app("", "").scopes,
    )


async def _whose(http: httpx.AsyncClient, auth: Mapping[str, str]) -> Account:
    result = await request(
        http,
        auth,
        "query AtlasIdentity { viewer { id email name } organization { id name urlKey } }",
        {},
    )
    viewer, organization = result.get("viewer", {}), result.get("organization", {})
    if not viewer.get("id") or not organization.get("id"):
        raise OAuthError("no_account", "Linear sent no person or organization identity.")
    return Account(
        str(viewer.get("email") or viewer["id"]).lower(),
        str(viewer.get("name") or ""),
        Workspace(
            str(organization["id"]),
            str(organization.get("name") or "Linear"),
            str(organization.get("urlKey") or ""),
        ),
        str(viewer["id"]),
    )


async def revoke(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    """Sign Atlas out of the connection at Linear: by the client's ID and secret, or, through a
    public client with no secret (Esoteria's desktop app), by the access token itself."""
    if app.client_secret:
        client = httpx.BasicAuth(app.client_id, app.client_secret)
        response = await http.post(
            "https://api.linear.app/oauth/revoke", data={"token": tokens.access_token}, auth=client
        )
    else:
        response = await http.post(
            "https://api.linear.app/oauth/revoke",
            data={"token": tokens.access_token},
            headers=bearer(tokens.access_token),
        )
    if response.is_error:
        raise OAuthError("revoke_failed", "Linear refused to revoke Atlas's authorization.")


def products(scopes: tuple[str, ...]) -> list[str]:
    return ["Linear"] if "read" in scopes else []


def issue_id(value: str) -> str:
    if value.startswith("https://"):
        url = urlsplit(value)
        parts = url.path.split("/")
        if (
            url.hostname != "linear.app"
            or url.username
            or url.password
            or url.port not in (None, 443)
            or len(parts) < 4
            or parts[2] != "issue"
        ):
            raise ProviderError("failed", "Give a Linear issue link, identifier or UUID.")
        value = parts[3]
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9]*-[1-9][0-9]*", value):
        return value.upper()
    try:
        return str(UUID(value))
    except ValueError as error:
        raise ProviderError("failed", "Give a Linear issue link, identifier or UUID.") from error


async def request(
    http: httpx.AsyncClient,
    auth: Mapping[str, str],
    query: str,
    variables: dict[str, Any],
    *,
    writing: bool = False,
) -> dict[str, Any]:
    uncertain = "Couldn't confirm the change. Check Linear before retrying."
    try:
        response = await bounded_http.response(
            http,
            http.build_request(
                "POST",
                API,
                headers=dict(auth),
                json={"query": query, "variables": variables},
            ),
        )
    except httpx.HTTPError as error:
        raise ProviderError(
            "failed", uncertain if writing else "Linear didn't answer.", uncertain=writing
        ) from error
    if response.status_code == 401:
        raise ProviderError("token_refused", "Linear no longer accepts Atlas's sign-in.")
    if response.status_code == 429:
        raise ProviderError("rate_limited", "Linear is busy.", retry_after=retry_after(response))
    if response.status_code == 403:
        raise ProviderError("not_allowed", "Linear hasn't allowed Atlas this operation.")
    try:
        raw: object = response.json()
        body = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
    except ValueError as error:
        raise ProviderError(
            "failed",
            uncertain if writing else "Linear sent an unreadable answer.",
            uncertain=writing,
        ) from error
    errors = body.get("errors")
    if (
        not body.get("data")
        and isinstance(errors, list)
        and errors
        and all(
            isinstance(error, dict)
            and isinstance(cast(dict[str, Any], error).get("extensions"), dict)
            and cast(dict[str, Any], error)["extensions"].get("code") == "RATELIMITED"
            for error in cast(list[object], errors)
        )
    ):
        raise ProviderError("rate_limited", "Linear is busy.", retry_after=quota_delay(response))
    if response.is_error or not body or errors:
        raise ProviderError(
            "failed",
            uncertain if writing else f"Linear refused it: {_reasons(cast(object, errors))}",
            uncertain=writing,
        )
    data = body.get("data")
    if not isinstance(data, dict):
        raise ProviderError(
            "failed", uncertain if writing else "Linear sent no data.", uncertain=writing
        )
    return cast(dict[str, Any], data)


def _reasons(errors: object) -> str:
    """Linear's own words for a refusal, each with its code ("Entity not found: Issue
    (INVALID_INPUT)"), so a workspace that lacks the issue reads apart from a malformed request."""
    said: list[str] = []
    for error in cast(list[object], errors)[:3] if isinstance(errors, list) else []:
        if not isinstance(error, dict):
            continue
        fields = cast(dict[str, Any], error)
        extensions = fields.get("extensions")
        details = cast(dict[str, Any], extensions) if isinstance(extensions, dict) else {}
        words = details.get("userPresentableMessage") or fields.get("message") or ""
        code = details.get("code")
        text = " ".join(str(words).split())[:200]
        said.append(f"{text} ({code})" if code and text else text or str(code or ""))
    return "; ".join(each for each in said if each) or "it gave no reason."


def quota_delay(response: httpx.Response) -> float | None:
    """Use published reset headers only for exhausted buckets, otherwise the common wait ladder."""
    import time

    delay = retry_after(response)
    if delay is not None:
        return delay
    waits: list[float] = []
    for bucket in ("Requests", "Endpoint-Requests", "Complexity"):
        prefix = "X-RateLimit-" + bucket
        if response.headers.get(prefix + "-Remaining") != "0":
            continue
        try:
            waits.append(max(0, float(response.headers[prefix + "-Reset"]) / 1000 - time.time()))  # noqa: TID251 - an outside server's time, read against real time
        except (ValueError, KeyError):
            continue
    return max(waits) if waits else None
