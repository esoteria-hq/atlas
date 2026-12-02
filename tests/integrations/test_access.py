"""A connection's token is refreshed once even when `atlas serve` and `atlas worker`, two processes
each with its own refresh locks, need a fresh one at the same moment: Microsoft replaces the
refresh token on every use, so a second refresh with the old one would lose the rep's sign-in.
Each process here is its own Providers and database connection on the one profile's files. A call
that fails after the user connected the account again leaves the new connection alone."""

import asyncio
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime

import httpx
import pytest

from atlas.connections.reach import Using, reach_by_id
from atlas.integrations import outlook
from atlas.integrations.access import Access
from atlas.integrations.errors import ProviderError
from atlas.integrations.mail_types import SearchFields, ThreadSummary
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import Tokens, load_tokens, save_tokens
from atlas.store.connections import list_connections, save_connection
from atlas.store.db import connect
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import Hold
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)
OUTLOOK = "maya.chen@northwind.io"


async def search_outlook(
    providers: Providers, database: sqlite3.Connection, connection_id: str
) -> list[ThreadSummary]:
    """One Outlook search through the connection, as a tool or a reading run makes its calls."""
    reach = reach_by_id(Using(database, providers, lambda: NOW), connection_id)
    assert reach is not None
    http = reach.http
    return await reach.call(
        lambda token: outlook.search(http, token, SearchFields(), zone=UTC, limit=1)
    )


async def test_serve_and_the_worker_needing_a_fresh_token_at_once_refresh_it_once() -> None:
    fake_microsoft = FakeMicrosoft()
    tokens = fake_microsoft.signed_in(OUTLOOK)
    serve_database, worker_database = connect(), connect()
    connection = save_connection(
        serve_database, provider="microsoft", address=OUTLOOK, name="", scopes=tokens.scopes, now=0
    )
    save_tokens(connection.id, replace(tokens, expires_at=NOW.timestamp() - 1))
    refreshing = fake_microsoft.refresh_hold = Hold()

    async def worker_waits(seconds: float) -> None:
        # The worker waits while serve refreshes; serve's refresh answers and its call ends.
        refreshing.release()
        await serving

    serve = Providers(fake_microsoft.provider())
    worker = Providers(fake_microsoft.provider(), wait=worker_waits)
    serving = asyncio.create_task(search_outlook(serve, serve_database, connection.id))
    working = asyncio.create_task(search_outlook(worker, worker_database, connection.id))
    async with asyncio.timeout(HANG_GUARD):
        await asyncio.gather(serving, working)
    await serve.aclose()
    await worker.aclose()

    assert [r.form["refresh_token"] for r in fake_microsoft.refreshes] == ["ms-refresh-1"]
    assert [r.headers["authorization"] for r in fake_microsoft.calls("/me/messages")] == [
        "Bearer ms-access-2",
        "Bearer ms-access-2",
    ]
    stored = load_tokens(connection.id)
    assert stored is not None and stored.refresh_token == "ms-refresh-2"
    assert [c.state for c in list_connections(serve_database)] == ["connected"]


async def test_a_reconnect_while_a_refresh_is_out_keeps_the_reconnects_tokens() -> None:
    connection_id = "reconnected"
    save_tokens(connection_id, Tokens("access-1", "refresh-1", NOW.timestamp() - 1, ("mail",)))
    reconnected = Tokens("access-new", "refresh-new", NOW.timestamp() + 3600, ("mail",))

    async def refresh(
        app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float
    ) -> Tokens:
        # The user connects the account again while the provider answers the refresh.
        save_tokens(connection_id, reconnected)
        return Tokens("access-2", "refresh-2", now + 3600, tokens.scopes)

    app = OAuthApp("slack", "Slack", "id", "secret", "https://p.test/a", "https://p.test/t", ())
    async with httpx.AsyncClient() as http:
        token = await Access().token(
            app, http, connection_id, refresh=refresh, now=NOW.timestamp(), in_logs="slack"
        )

    assert token == "access-new"
    assert load_tokens(connection_id) == reconnected


async def test_a_call_that_fails_after_the_user_reconnected_leaves_the_new_connection_alone() -> (
    None
):
    fake_microsoft = FakeMicrosoft()
    database = connect()
    tokens = fake_microsoft.signed_in(OUTLOOK)
    connection = save_connection(
        database, provider="microsoft", address=OUTLOOK, name="", scopes=tokens.scopes, now=0
    )
    save_tokens(connection.id, tokens)

    async def signed_out_meanwhile(token: str) -> None:
        # The user connects the account again while this call, begun on the old sign-in, is out;
        # then Microsoft answers it that the old sign-in is gone.
        save_connection(
            database, provider="microsoft", address=OUTLOOK, name="", scopes=tokens.scopes, now=1
        )
        raise ProviderError("needs_reconnect", "Microsoft signed this account out.")

    providers = Providers(fake_microsoft.provider())
    reach = reach_by_id(Using(database, providers, lambda: NOW), connection.id)
    assert reach is not None
    with pytest.raises(ProviderError):
        await reach.call(signed_out_meanwhile)
    await providers.aclose()

    [now] = list_connections(database)
    assert (now.state, now.problem) == ("connected", None)
