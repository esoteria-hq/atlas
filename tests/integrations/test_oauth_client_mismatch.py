"""OAuth client rotation and `unauthorized_client` refresh refusals mark a connection for
reconnect instead of leaving it stuck in transient failures."""

from dataclasses import replace
from datetime import UTC, datetime

import httpx
import pytest

from atlas.connections.reach import Using, reach_by_id
from atlas.integrations import dataverse_oauth, gmail, oauth
from atlas.integrations.access import Access
from atlas.integrations.errors import ProviderError
from atlas.integrations.google import google_app
from atlas.integrations.mail_types import SearchFields
from atlas.integrations.oauth import OAuthApp, OAuthError, SignedOut
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.sign_out_reasons import user_summary
from atlas.integrations.tokens import Tokens, save_tokens
from atlas.store.connections import list_connections, save_connection
from atlas.store.db import connect
from tests.fakes.fake_google import CLIENT_SECRET, FakeGoogle

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 13, 8, 0, tzinfo=UTC)
GOOGLE_APP = OAuthApp(
    "google",
    "Google",
    "new-google-client.apps.googleusercontent.com",
    "secret",
    "https://accounts.google.com/o/oauth2/v2/auth",
    "https://oauth2.googleapis.com/token",
    ("openid",),
)
DATAVERSE_APP = OAuthApp(
    "dataverse",
    "Dynamics 365",
    "dataverse-client-id",
    "dataverse-secret",
    "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
    "https://login.microsoftonline.com/common/oauth2/v2.0/token",
    (),
)


def _mock_http(status: int, payload: dict[str, object]) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(status, json=payload))
    )


async def test_oauth_exchange_and_refresh_record_client_id() -> None:
    async with _mock_http(
        200,
        {
            "access_token": "access-1",
            "refresh_token": "refresh-1",
            "expires_in": 3600,
            "scope": "openid email",
        },
    ) as http:
        exchanged = await oauth.exchange_code(
            GOOGLE_APP,
            http,
            code="code-1",
            verifier="verifier-1",
            redirect_uri="http://127.0.0.1:8700/oauth/callback",
            now=NOW.timestamp(),
        )
    assert exchanged.client_id == GOOGLE_APP.client_id

    async with _mock_http(
        200, {"access_token": "access-2", "expires_in": 3600, "scope": "openid email"}
    ) as http:
        refreshed = await oauth.refresh(GOOGLE_APP, http, exchanged, now=NOW.timestamp())
    assert refreshed.client_id == GOOGLE_APP.client_id


async def test_oauth_refresh_treats_unauthorized_client_as_signed_out_not_invalid_client() -> None:
    stale = Tokens("access-1", "refresh-1", NOW.timestamp() - 1, ("openid",))

    async with _mock_http(
        401, {"error": "unauthorized_client", "error_description": "Unauthorized"}
    ) as http:
        with pytest.raises(SignedOut) as caught:
            await oauth.refresh(GOOGLE_APP, http, stale, now=NOW.timestamp())
    assert caught.value.error == "unauthorized_client"

    async with _mock_http(
        401, {"error": "invalid_client", "error_description": "The OAuth client was not found."}
    ) as http:
        with pytest.raises(OAuthError) as transient:
            await oauth.refresh(GOOGLE_APP, http, stale, now=NOW.timestamp())
    assert not isinstance(transient.value, SignedOut)
    assert transient.value.error == "invalid_client"


async def test_access_token_flags_mismatched_client_id_without_calling_provider() -> None:
    connection_id = "google-client-rotated"
    save_tokens(
        connection_id,
        Tokens(
            "still-valid-access",
            "refresh-from-old-client",
            NOW.timestamp() + 3600,
            ("openid",),
            client_id="old-google-client.apps.googleusercontent.com",
        ),
    )
    refresh_calls = 0

    async def refresh(
        app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float
    ) -> Tokens:
        nonlocal refresh_calls
        refresh_calls += 1
        return tokens

    async with httpx.AsyncClient() as http:
        with pytest.raises(ProviderError) as caught:
            await Access().token(
                GOOGLE_APP,
                http,
                connection_id,
                refresh=refresh,
                now=NOW.timestamp(),
                in_logs="a google connection",
            )
    assert caught.value.kind == "needs_reconnect"
    assert caught.value.sign_out_reason == "client_invalid"
    assert refresh_calls == 0

    dynamic_app = replace(GOOGLE_APP, client_id="")
    async with httpx.AsyncClient() as http:
        token = await Access().token(
            dynamic_app,
            http,
            connection_id,
            refresh=refresh,
            now=NOW.timestamp(),
            in_logs="a dynamic connection",
        )
    assert token == "still-valid-access"


async def test_google_unauthorized_client_marks_connection_needs_reconnect_end_to_end() -> None:
    fake_google = FakeGoogle()
    address = "user@example.com"
    tokens = fake_google.signed_in(address)
    database = connect()
    connection = save_connection(
        database, provider="google", address=address, name="", scopes=tokens.scopes, now=0
    )
    save_tokens(connection.id, replace(tokens, expires_at=NOW.timestamp() - 1, client_id=""))
    rotated_provider = Provider(
        google_app("new-google-client.apps.googleusercontent.com", CLIENT_SECRET),
        httpx.AsyncClient(transport=fake_google),
    )

    providers = Providers(rotated_provider)
    reach = reach_by_id(Using(database, providers, lambda: NOW), connection.id)
    assert reach is not None
    http = reach.http
    with pytest.raises(ProviderError) as caught:
        await reach.call(lambda token: gmail.search(http, token, SearchFields(), zone=UTC, limit=1))
    await providers.aclose()

    assert caught.value.kind == "needs_reconnect"
    assert caught.value.sign_out_reason == "client_invalid"
    [updated] = list_connections(database)
    assert updated.state == "needs_reconnect"
    assert updated.sign_out_reason == "client_invalid"
    assert updated.problem == user_summary("Google", "client_invalid", provider="google")


async def test_dataverse_refresh_handles_unauthorized_client_and_client_id() -> None:
    at = (
        '{"environment": "https://org.crm.dynamics.com",'
        ' "tenant": "11111111-1111-1111-1111-111111111111"}'
    )
    async with _mock_http(
        200,
        {
            "access_token": "dv-access-1",
            "refresh_token": "dv-refresh-1",
            "expires_in": 3600,
            "scope": "https://org.crm.dynamics.com/.default",
        },
    ) as http:
        exchanged = await dataverse_oauth.exchange_code(
            DATAVERSE_APP,
            http,
            code="dv-code",
            verifier="dv-verifier",
            redirect_uri="http://127.0.0.1:8700/oauth/callback",
            now=NOW.timestamp(),
            at=at,
        )
    assert exchanged.client_id == DATAVERSE_APP.client_id

    async with _mock_http(
        401, {"error": "unauthorized_client", "error_description": "Unauthorized"}
    ) as http:
        with pytest.raises(SignedOut) as caught:
            await dataverse_oauth.refresh(DATAVERSE_APP, http, exchanged, now=NOW.timestamp())
    assert caught.value.error == "unauthorized_client"


def test_client_invalid_user_summary_uses_plain_language() -> None:
    copy = user_summary("Google", "client_invalid", provider="google")
    assert copy == (
        "Google needs a fresh sign-in because Atlas's app connection changed. "
        "Reconnect to restore access."
    )
