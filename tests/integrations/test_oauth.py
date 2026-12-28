"""OAuth token exchange and refresh reject missing or non-string access tokens with OAuthError."""

import httpx
import pytest

from atlas.integrations import oauth
from atlas.integrations.oauth import OAuthApp, OAuthError
from atlas.integrations.tokens import Tokens

pytestmark = pytest.mark.anyio

APP = OAuthApp(
    "google",
    "Google",
    "client-id",
    "client-secret",
    "https://accounts.google.com/o/oauth2/v2/auth",
    "https://oauth2.googleapis.com/token",
    ("openid",),
)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json={"refresh_token": "refresh-1"}),
        httpx.Response(200, json={"access_token": None, "refresh_token": "refresh-1"}),
        httpx.Response(200, json={"access_token": 123, "refresh_token": "refresh-1"}),
    ],
)
async def test_exchange_code_rejects_missing_or_non_string_access_token(
    response: httpx.Response,
) -> None:
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response)) as http:
        with pytest.raises(OAuthError) as caught:
            await oauth.exchange_code(
                APP,
                http,
                code="code-1",
                verifier="verifier-1",
                redirect_uri="http://127.0.0.1:8700/oauth/callback",
                now=1000.0,
            )
    assert caught.value.error == "no_access_token"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json={}),
        httpx.Response(200, content=b"<html>proxy error</html>"),
        httpx.Response(200, json={"access_token": None}),
        httpx.Response(200, json={"access_token": 123}),
    ],
)
async def test_refresh_rejects_missing_or_non_string_access_token(
    response: httpx.Response,
) -> None:
    stale = Tokens("old-access", "refresh-1", 500.0, ("openid",))
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response)) as http:
        with pytest.raises(OAuthError) as caught:
            await oauth.refresh(APP, http, stale, now=1000.0)
    assert caught.value.error == "no_access_token"
