"""Google and Microsoft as an OpenID Connect sign-in sees them, signing real ID tokens.

`FakeIssuers.transport` answers discovery, the key set and the token endpoint for both, as an
`httpx` transport the gateway's sign-in is given. `authorize(url)` plays the user at the provider:
it reads the state, nonce and PKCE challenge the gateway sent and returns the code the browser
brings back; `who` says whose ID token that code gets (`google(...)`, `microsoft(...)`, or any
claims). The token endpoint checks the code's PKCE verifier and client secret as the real ones do.
"""

import base64
import hashlib
import json
import secrets
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from joserfc import jwt
from joserfc.jwk import RSAKey

GOOGLE_DISCOVERY = "https://accounts.google.com/.well-known/openid-configuration"
MICROSOFT_DISCOVERY = (
    "https://login.microsoftonline.com/common/v2.0/.well-known/openid-configuration"
)
PERSONAL_TENANT = "9188040d-6c67-4c5b-b112-36a304b66dad"
ACME_TENANT = "3f0c6a51-7b7e-4bfa-9a3e-0a6b1c2d3e4f"


def google(email: str, *, sub: str = "g-1001", email_verified: bool = True) -> dict[str, Any]:
    return {
        "iss": "https://accounts.google.com",
        "sub": sub,
        "email": email,
        "email_verified": email_verified,
        "name": "Priya Shah",
    }


def microsoft(
    email: str,
    *,
    tid: str = ACME_TENANT,
    oid: str = "m-2002",
    verified: bool | None = True,
    iss: str | None = None,
) -> dict[str, Any]:
    claims: dict[str, Any] = {
        "iss": iss or f"https://login.microsoftonline.com/{tid}/v2.0",
        "sub": f"pairwise-{oid}",
        "tid": tid,
        "oid": oid,
        "email": email,
        "name": "Priya Shah",
    }
    if verified is not None:
        claims["xms_edov"] = verified
    return claims


@dataclass
class _Pending:
    provider: str
    nonce: str
    challenge: str
    client_id: str
    claims: dict[str, Any]


@dataclass
class FakeIssuers:
    client_secret: str = "fake-secret"
    who: dict[str, Any] = field(default_factory=lambda: google("priya@acme.com"))
    exchanged: list[str] = field(default_factory=list[str])
    _key: RSAKey = field(default_factory=lambda: RSAKey.generate_key(2048, {"kid": "k1"}))
    _codes: dict[str, _Pending] = field(default_factory=dict[str, _Pending])

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def authorize(self, url: str, *, nonce: str | None = None) -> tuple[str, str]:
        """The code and state the provider sends the browser back with, for `who`."""
        query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        assert query["response_type"] == "code"
        assert query["code_challenge_method"] == "S256"
        assert set(query["scope"].split()) == {"openid", "email", "profile"}
        provider = "google" if url.startswith("https://accounts.google.com") else "microsoft"
        code = secrets.token_hex(8)
        self._codes[code] = _Pending(
            provider, nonce or query["nonce"], query["code_challenge"], query["client_id"], self.who
        )
        return code, query["state"]

    def _handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == GOOGLE_DISCOVERY:
            return httpx.Response(200, json=self._metadata("google"))
        if url == MICROSOFT_DISCOVERY:
            return httpx.Response(200, json=self._metadata("microsoft"))
        if url.endswith("/keys"):
            return httpx.Response(200, json={"keys": [self._key.as_dict(private=False)]})
        if url.endswith("/token"):
            return self._token(request)
        return httpx.Response(404)

    def _metadata(self, provider: str) -> dict[str, Any]:
        base = (
            "https://accounts.google.com"
            if provider == "google"
            else "https://login.microsoftonline.com/common"
        )
        issuer = (
            "https://accounts.google.com"
            if provider == "google"
            else "https://login.microsoftonline.com/{tenantid}/v2.0"
        )
        return {
            "issuer": issuer,
            "authorization_endpoint": f"{base}/authorize",
            "token_endpoint": f"{base}/token",
            "jwks_uri": f"{base}/keys",
        }

    def _token(self, request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        pending = self._codes.pop(form.get("code", ""), None)
        if pending is None or form.get("grant_type") != "authorization_code":
            return httpx.Response(400, json={"error": "invalid_grant"})
        verifier = form.get("code_verifier", "")
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        if challenge.rstrip(b"=").decode() != pending.challenge:
            return httpx.Response(400, json={"error": "invalid_grant", "why": "pkce"})
        if not self._client_authenticated(request, form, pending.client_id):
            return httpx.Response(401, json={"error": "invalid_client"})
        self.exchanged.append(pending.provider)
        now = int(time.time())
        claims = {
            "aud": pending.client_id,
            "iat": now,
            "exp": now + 3600,
            "nonce": pending.nonce,
            **pending.claims,
        }
        id_token = jwt.encode({"alg": "RS256", "kid": "k1"}, claims, self._key)
        return httpx.Response(
            200,
            json={
                "access_token": "at",
                "token_type": "Bearer",
                "expires_in": 3600,
                "id_token": id_token,
            },
        )

    def _client_authenticated(
        self, request: httpx.Request, form: dict[str, str], client_id: str
    ) -> bool:
        if form.get("client_secret") == self.client_secret and form.get("client_id") == client_id:
            return True
        basic = request.headers.get("authorization", "")
        if basic.startswith("Basic "):
            pair = base64.b64decode(basic.removeprefix("Basic ")).decode()
            return pair == f"{client_id}:{self.client_secret}"
        return False


def decoded(token: str) -> dict[str, Any]:
    """An ID token's claims, unverified: for asserting what a fake issued."""
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
