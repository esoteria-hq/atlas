"""Dataverse authorization binds an Entra tenant and commercial environment to private tokens."""

import json
import re
from collections.abc import Mapping
from dataclasses import replace
from typing import Any, cast
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from atlas.integrations import oauth
from atlas.integrations.oauth import Account, OAuthApp, OAuthError, SignedOut
from atlas.integrations.tokens import Tokens

_REGIONS = "(?:crm|crm[2-8]|crm11|crm12|crm1[4-7]|crm19|crm2[0-2])"
_HOST = re.compile(rf"[a-z0-9](?:[a-z0-9-]{{0,61}}[a-z0-9])?(?:\.api)?\.{_REGIONS}\.dynamics\.com")


def environment(value: str) -> str:
    """Normalize a commercial Web API endpoint; reject other origins before carrying a token."""
    parts = urlsplit(value.strip())
    try:
        valid = (
            parts.scheme == "https"
            and parts.hostname is not None
            and _HOST.fullmatch(parts.hostname) is not None
            and parts.port is None
            and not parts.username
            and not parts.password
            and not parts.query
            and not parts.fragment
            and parts.path.rstrip("/") in {"", "/api/data/v9.2"}
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValueError(
            "Enter a commercial Dataverse HTTPS Web API endpoint from Developer resources."
        )
    return f"https://{parts.hostname}"


def setup(settings: Mapping[str, str]) -> tuple[str, dict[str, str]]:
    """Validate immutable setup and encode only those settings for the sign-in's private flow."""
    if set(settings) != {"environment", "tenant"}:
        raise ValueError("Enter the Dataverse environment and Microsoft Entra tenant ID.")
    try:
        tenant = str(UUID(settings["tenant"].strip()))
    except ValueError as error:
        raise ValueError("Enter your Microsoft Entra tenant UUID.") from error
    kept = {"environment": environment(settings["environment"]), "tenant": tenant}
    return json.dumps(kept), kept


def oauth_app(client_id: str, client_secret: str) -> OAuthApp:
    return OAuthApp("dataverse", "Microsoft Dataverse", client_id, client_secret, "", "", ())


def _bound(app: OAuthApp, at: str | None) -> OAuthApp:
    try:
        settings = cast(dict[str, str], json.loads(at or "{}"))
        _, checked = setup(settings)
    except (ValueError, TypeError, KeyError) as error:
        raise OAuthError(
            "invalid_environment", "Choose the environment and tenant again."
        ) from error
    authority = f"https://login.microsoftonline.com/{checked['tenant']}/oauth2/v2.0"
    return replace(
        app,
        authorize_url=authority + "/authorize",
        token_url=authority + "/token",
        scopes=(checked["environment"] + "/.default", "offline_access"),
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
    return oauth.consent_url(
        _bound(app, at), redirect_uri=redirect_uri, state=state, challenge=challenge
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
    """Exchange the code only at the selected tenant, keeping resource binding for refresh."""
    bound = _bound(app, at)
    answer = _answer(
        await http.post(
            bound.token_url,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": verifier,
                "redirect_uri": redirect_uri,
                "client_id": app.client_id,
                "client_secret": app.client_secret,
                "scope": " ".join(bound.scopes),
            },
            follow_redirects=False,
        )
    )
    settings = cast(dict[str, str], json.loads(at or "{}"))
    return replace(
        _tokens(
            answer, now=now, domain=environment(settings["environment"]), tenant=settings["tenant"]
        ),
        client_id=app.client_id,
    )


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    """Retain the verified environment, tenant and rotating refresh credential."""
    if not tokens.refresh_token:
        raise SignedOut("no_refresh_token")
    at = json.dumps({"environment": tokens.api_domain, "tenant": tokens.company})
    bound = _bound(app, at)
    try:
        answer = _answer(
            await http.post(
                bound.token_url,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": tokens.refresh_token,
                    "client_id": app.client_id,
                    "client_secret": app.client_secret,
                    "scope": " ".join(bound.scopes),
                },
                follow_redirects=False,
            )
        )
    except OAuthError as error:
        if error.error in {
            "invalid_grant",
            "interaction_required",
            "consent_required",
            "unauthorized_client",
        }:
            raise SignedOut(error.error, error.description) from error
        raise
    return replace(
        _tokens(answer, now=now, domain=tokens.api_domain, tenant=tokens.company, before=tokens),
        client_id=app.client_id,
    )


def _tokens(
    answer: dict[str, Any], *, now: float, domain: str, tenant: str, before: Tokens | None = None
) -> Tokens:
    access, lasts = answer.get("access_token"), answer.get("expires_in")
    refresh = answer.get("refresh_token", before.refresh_token if before else "")
    if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh:
        raise OAuthError("invalid_tokens", "Dataverse sent incomplete credentials.")
    if not isinstance(lasts, int | float) or isinstance(lasts, bool) or not 0 < lasts <= 86400:
        raise OAuthError("invalid_expiry", "Dataverse sent an invalid token expiry.")
    return Tokens(
        access,
        refresh,
        now + lasts,
        tuple(str(answer.get("scope", "")).split())
        or (before.scopes if before else (domain + "/.default",)),
        api_domain=domain,
        company=tenant,
    )


def _answer(response: httpx.Response) -> dict[str, Any]:
    try:
        body: object = response.json()
    except ValueError as error:
        raise OAuthError("invalid_response") from error
    if not isinstance(body, dict):
        raise OAuthError("invalid_response")
    data = cast(dict[str, Any], body)
    if response.is_error or data.get("error"):
        raise OAuthError(str(data.get("error", response.status_code)))
    return data


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """Verify the server's organization and user; display names never establish account identity."""
    try:
        return await _account(http, tokens)
    except httpx.HTTPError as error:
        raise OAuthError(
            "profile_failed", "Dataverse did not answer its identity lookup."
        ) from error


async def _account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    origin = environment(tokens.api_domain)
    headers = {"Authorization": "Bearer " + tokens.access_token, "Accept": "application/json"}
    response = await http.get(
        origin + "/api/data/v9.2/WhoAmI", headers=headers, follow_redirects=False
    )
    data = _answer(response)
    try:
        organization, user = str(UUID(data["OrganizationId"])), str(UUID(data["UserId"]))
    except (ValueError, TypeError, KeyError) as error:
        raise OAuthError(
            "no_account", "Dataverse did not verify an organization and user."
        ) from error
    profile = await http.get(
        origin + f"/api/data/v9.2/systemusers({user})",
        params={"$select": "fullname,internalemailaddress"},
        headers=headers,
        follow_redirects=False,
    )
    person = _answer(profile)
    return Account(
        str(person.get("internalemailaddress") or user),
        str(person.get("fullname") or "Dataverse user"),
        team=origin + ":" + organization,
        member=user,
    )
