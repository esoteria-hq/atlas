"""A token answer that says nothing of how long its access lasts gives an access token good until
it is refused, never one already expired: every call would refresh it first."""

from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest

from atlas.integrations import hubspot, oauth, pipedrive, slack
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.tokens import Tokens

pytestmark = pytest.mark.anyio

NOW = 1_800_000_000.0
BEFORE = Tokens(
    "old-access", "old-refresh", NOW - 1, ("read",), api_domain="https://acme.pipedrive.com"
)
APP = OAuthApp("google", "Google", "id", "secret", "https://p.test/auth", "https://p.test/t", ())

type Refresh = Callable[..., Awaitable[Tokens]]


def _answering(answer: dict[str, Any]) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=answer))
    )


@pytest.mark.parametrize(
    ("refresh", "answer"),
    [
        (oauth.refresh, {"access_token": "new-access", "refresh_token": "new-refresh"}),
        (slack.refresh, {"ok": True, "access_token": "new-access", "refresh_token": "new-refresh"}),
        (pipedrive.refresh, {"access_token": "new-access", "refresh_token": "new-refresh"}),
        (hubspot.refresh, {"access_token": "new-access", "refresh_token": "new-refresh"}),
    ],
    ids=["oauth", "slack", "pipedrive", "hubspot"],
)
async def test_a_refresh_with_no_lifetime_lasts_until_refused(
    refresh: Refresh, answer: dict[str, Any]
) -> None:
    async with _answering(answer) as http:
        fresh = await refresh(APP, http, BEFORE, now=NOW)

    assert fresh.access_token == "new-access"
    assert fresh.expires_at is None


async def test_a_refresh_that_says_how_long_still_expires_then() -> None:
    answer = {"access_token": "new-access", "refresh_token": "r", "expires_in": 3600}
    async with _answering(answer) as http:
        fresh = await oauth.refresh(APP, http, BEFORE, now=NOW)

    assert fresh.expires_at == NOW + 3600
