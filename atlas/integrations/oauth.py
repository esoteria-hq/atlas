"""Standard OAuth, as Google and Microsoft sign in: the consent URL (PKCE), exchanging the code,
and refreshing; and who a sign-in belongs to.

A provider's OAuth client is an `OAuthApp`; the HTTP client it talks through is passed in, so
tests serve it from a fake. Tokens are kept by `atlas.integrations.tokens`. Slack signs in its
own way (`atlas.integrations.slack`).
"""

import base64
import hashlib
import secrets
from dataclasses import dataclass, field
from typing import Any, cast
from urllib.parse import urlencode

import httpx

from atlas.credential_values import remember
from atlas.integrations.oauth_account import Account as Account
from atlas.integrations.tokens import Tokens


@dataclass(frozen=True)
class OAuthApp:
    """One provider's OAuth client and the endpoints and scopes Atlas uses with it."""

    provider: str
    # The provider as the user knows it, for messages: "Google", "Microsoft".
    name: str
    client_id: str
    client_secret: str
    authorize_url: str
    token_url: str
    scopes: tuple[str, ...]
    # Sent with every consent request beside the standard parameters.
    consent_params: dict[str, str] = field(default_factory=dict[str, str])

    def __post_init__(self) -> None:
        remember(self.client_secret)


class OAuthError(Exception):
    """The provider refused: `error` is its OAuth error code (`invalid_grant`, …)."""

    def __init__(self, error: str, description: str = "") -> None:
        super().__init__(f"{error}: {description}" if description else error)
        self.error = error
        self.description = description


class AccountRefused(OAuthError):
    """The provider won't let this account connect at all (a Salesforce org whose plan has no API
    access): `words` tell the user so, and what to do instead."""

    def __init__(self, error: str, words: str) -> None:
        super().__init__(error, words)
        self.words = words


class SignedOut(OAuthError):
    """A refresh refused because the user's sign-in is gone: only connecting again brings it
    back. Any other refusal (the provider failing, Atlas's own client) may pass."""


# The refusals of a refresh that mean the user's sign-in is gone. `unauthorized_client` is
# what Google returns when a refresh token was minted by an older OAuth client; `invalid_client`
# stays out so a transient bad client secret doesn't sign users out.
_SIGNED_OUT = frozenset(
    {"invalid_grant", "interaction_required", "consent_required", "unauthorized_client"}
)


@dataclass(frozen=True)
class Pkce:
    verifier: str
    challenge: str


def bearer(access_token: str) -> dict[str, str]:
    """The headers carrying a sign-in's access token on a request."""
    return {"Authorization": f"Bearer {access_token}"}


def lasting(expires_in: object, *, now: float) -> float | None:
    """When an access token a token answer gave expires, `now` being Unix seconds: None, good
    until refused, when the answer doesn't say (a refused call refreshes it then)."""
    return now + float(expires_in) if isinstance(expires_in, int | float | str) else None


def pkce() -> Pkce:
    """A fresh PKCE verifier and its S256 challenge."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    return Pkce(verifier, base64.urlsafe_b64encode(digest).decode().rstrip("="))


def consent_url(app: OAuthApp, *, redirect_uri: str, state: str, challenge: str) -> str:
    """The provider's consent page, asking for every scope Atlas uses."""
    query = {
        "client_id": app.client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(app.scopes),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        **app.consent_params,
    }
    return f"{app.authorize_url}?{urlencode(query)}"


async def exchange_code(
    app: OAuthApp,
    http: httpx.AsyncClient,
    *,
    code: str,
    verifier: str,
    redirect_uri: str,
    now: float,
) -> Tokens:
    """The tokens the consent page's one-time code stands for, `now` being Unix seconds.
    Raises OAuthError."""
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": verifier,
        "redirect_uri": redirect_uri,
        **_client(app),
    }
    answer = _json(await http.post(app.token_url, data=form))
    access = _access_token(answer)
    refresh = answer.get("refresh_token")
    if not isinstance(refresh, str):
        raise OAuthError("no_refresh_token", "The provider sent no refresh token.")
    return Tokens(
        access_token=access,
        refresh_token=refresh,
        expires_at=lasting(answer.get("expires_in"), now=now),
        scopes=tuple(str(answer.get("scope", "")).split()),
        client_id=app.client_id,
    )


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    """Fresh tokens for `tokens`, `now` being Unix seconds. A provider that sends no new refresh
    token (Google) or scopes keeps the old ones; one that rotates it (Microsoft) replaces it.
    Raises SignedOut (`invalid_grant`: the user took Atlas's access away), OAuthError for any
    other refusal."""
    form = {
        "grant_type": "refresh_token",
        "refresh_token": tokens.refresh_token,
        **_client(app),
    }
    try:
        answer = _json(await http.post(app.token_url, data=form))
    except OAuthError as refused:
        if refused.error in _SIGNED_OUT:
            raise SignedOut(refused.error, refused.description) from refused
        raise
    access = _access_token(answer)
    refreshed = answer.get("refresh_token")
    scopes = str(answer.get("scope", "")).split()
    return Tokens(
        access_token=access,
        refresh_token=refreshed if isinstance(refreshed, str) else tokens.refresh_token,
        expires_at=lasting(answer.get("expires_in"), now=now),
        scopes=tuple(scopes) if scopes else tokens.scopes,
        client_id=app.client_id,
    )


def _access_token(answer: dict[str, Any]) -> str:
    access = answer.get("access_token")
    if not isinstance(access, str) or not access:
        raise OAuthError("no_access_token", "The provider sent no access token.")
    return access


def _client(app: OAuthApp) -> dict[str, str]:
    """How a token request names the client: its ID, and its secret where it has one. A public
    client (Microsoft's desktop app) has none, and Microsoft refuses one sent from it."""
    if not app.client_secret:
        return {"client_id": app.client_id}
    return {"client_id": app.client_id, "client_secret": app.client_secret}


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        body: object = response.json()
    except ValueError:
        body = {}
    answer = cast(dict[str, Any], body) if isinstance(body, dict) else {}
    if response.is_error:
        raise OAuthError(
            str(answer.get("error", response.status_code)), str(answer.get("error_description", ""))
        )
    return answer
