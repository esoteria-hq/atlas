"""Google callback tests sign real RSA tokens and serve public certificate evidence over HTTP."""

import time
from typing import Any

import httpx
from google.auth import crypt, jwt

from tests.fakes.fake_google import FakeGoogle

_private: tuple[bytes, bytes] | None = None


def certificates_time_out(fake: FakeGoogle) -> list[httpx.Request]:
    """From now on every download of Google's signing certificates times out; returns the
    downloads tried, as they are."""
    answer = fake.handle_async_request
    tried: list[httpx.Request] = []

    async def timing_out(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/v1/certs":
            tried.append(request)
            raise httpx.ConnectTimeout("Google's certificates never came", request=request)
        return await answer(request)

    fake.handle_async_request = timing_out
    return tried


def token(fake: FakeGoogle, audience: str, email: str, *, issued_ahead: int = 0) -> str:
    """A Pub/Sub push token; `issued_ahead` seconds models Google's clock running ahead of ours."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    global _private
    if _private is None:
        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _private = (
            private.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ),
            private.public_key().public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            ),
        )
    key, certificate = _private
    fake.answer(
        "GET", "www.googleapis.com", "/oauth2/v1/certs", {"fixture-key": certificate.decode()}
    )
    signing: Any = crypt.RSASigner
    signer = signing.from_string(key, key_id="fixture-key")
    encoder: Any = jwt
    now = int(time.time()) + issued_ahead
    return encoder.encode(
        signer,
        {
            "iss": "https://accounts.google.com",
            "aud": audience,
            "email": email,
            "email_verified": True,
            "iat": now,
            "exp": now + 3600,
        },
    ).decode()
