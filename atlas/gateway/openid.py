"""Google and Microsoft as OpenID Connect providers: who signed in, asking only that.

The code is traded with PKCE (S256) at the provider's token endpoint, and the ID token checked
with joserfc (Authlib's JOSE library) against the provider's published keys: signature,
audience, expiry, nonce and issuer. Two of Microsoft's rules need code of our own: its
multi-tenant issuer names `{tenantid}`, so the issuer is checked as the token's own tenant's; and
its `email` can be any address a tenant admin typed, so it is trusted only when Microsoft marks it
verified (`xms_edov`) or the account is a personal one.
"""

import base64
import hashlib
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast
from urllib.parse import urlencode

import httpx
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet

type ProviderName = Literal["google", "microsoft"]

SCOPES = "openid email profile"
GOOGLE_DISCOVERY = "https://accounts.google.com/.well-known/openid-configuration"
MICROSOFT_DISCOVERY = (
    "https://login.microsoftonline.com/common/v2.0/.well-known/openid-configuration"
)
_GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
# Microsoft's own tenant for personal accounts (outlook.com, hotmail.com), whose emails it owns.
_PERSONAL_TENANT = "9188040d-6c67-4c5b-b112-36a304b66dad"
# Discovery and keys change rarely; read again after this long.
_METADATA_FOR = 3600.0
# The clock difference an ID token's times may have.
_LEEWAY = 120


@dataclass(frozen=True)
class Provider:
    name: ProviderName
    client_id: str
    client_secret: str
    discovery: str


@dataclass(frozen=True)
class Identity:
    """Who signed in: `subject` names them for good at `issuer` (Microsoft's: tenant and object
    id); `email` is one the provider vouches for, or None."""

    issuer: ProviderName
    subject: str
    email: str | None
    name: str | None


class SignInRefused(Exception):
    """The provider's answer can't be trusted; the reason is for the log, never the page."""


def providers_from(environ: Mapping[str, str]) -> dict[str, Provider]:
    """The providers whose client keys the gateway's environment has (`gateway-secrets.env`)."""
    found: dict[str, Provider] = {}
    for name, prefix, discovery in (
        ("google", "GOOGLE_OAUTH", GOOGLE_DISCOVERY),
        ("microsoft", "MS_OAUTH", MICROSOFT_DISCOVERY),
    ):
        client_id, secret = (
            environ.get(f"{prefix}_CLIENT_ID"),
            environ.get(f"{prefix}_CLIENT_SECRET"),
        )
        if client_id and secret:
            found[name] = Provider(cast(ProviderName, name), client_id, secret, discovery)
    return found


class OpenId:
    """The providers' discovery and keys, cached; one `httpx` transport for all their calls."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport
        self._metadata: dict[str, tuple[float, dict[str, Any], KeySet]] = {}

    async def authorize_url(
        self, provider: Provider, *, redirect_uri: str, state: str, nonce: str, verifier: str
    ) -> str:
        metadata, _ = await self._discovered(provider)
        query = urlencode(
            {
                "response_type": "code",
                "client_id": provider.client_id,
                "redirect_uri": redirect_uri,
                "scope": SCOPES,
                "state": state,
                "nonce": nonce,
                "code_challenge": challenge(verifier),
                "code_challenge_method": "S256",
                # The code comes back in the query, so the sign-in's SameSite=Lax cookie with it.
                "response_mode": "query",
                "prompt": "select_account",
            }
        )
        return f"{metadata['authorization_endpoint']}?{query}"

    async def identity(
        self, provider: Provider, *, code: str, redirect_uri: str, verifier: str, nonce: str
    ) -> Identity:
        """Who the code's sign-in was; `SignInRefused` when the answer can't be trusted."""
        metadata, keys = await self._discovered(provider)
        token_endpoint = metadata.get("token_endpoint")
        if not isinstance(token_endpoint, str):
            raise SignInRefused("discovery metadata has no token_endpoint")
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=10.0) as http:
                answer = await http.post(
                    token_endpoint,
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": redirect_uri,
                        "client_id": provider.client_id,
                        "client_secret": provider.client_secret,
                        "code_verifier": verifier,
                    },
                    headers={"Accept": "application/json"},
                )
            token: object = answer.raise_for_status().json()
        except (httpx.HTTPError, ValueError) as failed:
            raise SignInRefused(f"code exchange failed: {failed}") from failed
        id_token = cast(dict[str, Any], token).get("id_token") if isinstance(token, dict) else None
        if not isinstance(id_token, str):
            raise SignInRefused("no ID token")
        claims = _verified_claims(id_token, keys, provider.client_id, nonce)
        if provider.name == "google":
            return _google(claims)
        return _microsoft(claims)

    async def _discovered(self, provider: Provider) -> tuple[dict[str, Any], KeySet]:
        cached = self._metadata.get(provider.discovery)
        # real clock: a cache's freshness: the provider's keys
        if cached and time.monotonic() - cached[0] < _METADATA_FOR:
            return cached[1], cached[2]
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=10.0) as http:
                raw_metadata: object = (
                    (await http.get(provider.discovery)).raise_for_status().json()
                )
                if not isinstance(raw_metadata, dict):
                    raise SignInRefused("discovery metadata isn't an object")
                metadata = cast(dict[str, Any], raw_metadata)
                jwks_uri = metadata.get("jwks_uri")
                if not isinstance(jwks_uri, str):
                    raise SignInRefused("discovery metadata has no jwks_uri")
                jwks: object = (await http.get(jwks_uri)).raise_for_status().json()
            if not isinstance(jwks, dict):
                raise SignInRefused("JWKS isn't an object")
            keys = KeySet.import_key_set(cast(Any, jwks))
        except (httpx.HTTPError, ValueError, KeyError, TypeError, JoseError) as failed:
            raise SignInRefused(f"discovery failed: {failed}") from failed
        # real clock: a cache's freshness: the provider's keys
        self._metadata[provider.discovery] = (time.monotonic(), metadata, keys)
        return metadata, keys


def challenge(verifier: str) -> str:
    """PKCE's S256 challenge for `verifier` (RFC 7636)."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _verified_claims(id_token: str, keys: KeySet, audience: str, nonce: str) -> dict[str, Any]:
    try:
        token = jwt.decode(id_token, keys, algorithms=["RS256"])
        jwt.JWTClaimsRegistry(
            leeway=_LEEWAY,
            iss={"essential": True},
            sub={"essential": True},
            aud={"essential": True, "value": audience},
            exp={"essential": True},
            nonce={"essential": True, "value": nonce},
        ).validate(token.claims)
    except (JoseError, ValueError) as wrong:
        raise SignInRefused(f"ID token refused: {wrong}") from wrong
    return dict(token.claims)


def _google(claims: dict[str, Any]) -> Identity:
    if claims.get("iss") not in _GOOGLE_ISSUERS:
        raise SignInRefused("not Google's issuer")
    email = claims.get("email") if claims.get("email_verified") is True else None
    return Identity("google", str(claims["sub"]), _text(email), _text(claims.get("name")))


def _microsoft(claims: dict[str, Any]) -> Identity:
    tenant, user = _text(claims.get("tid")), _text(claims.get("oid"))
    if not tenant or not user:
        raise SignInRefused("no tenant or object id")
    if claims.get("iss") != f"https://login.microsoftonline.com/{tenant}/v2.0":
        raise SignInRefused("issuer isn't the token's own tenant")
    # Microsoft documents it as a boolean; some tenants' tokens carry it as 1 or "1".
    vouched = claims.get("xms_edov") in (True, 1, "1", "true") or tenant == _PERSONAL_TENANT
    email = _text(claims.get("email")) if vouched else None
    return Identity("microsoft", f"{tenant}:{user}", email, _text(claims.get("name")))


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None
