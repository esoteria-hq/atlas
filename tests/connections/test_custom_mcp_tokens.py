"""A hosted MCP connection's token refreshed once when two calls in one process need a fresh one
at the same moment: the second waits for the first and uses what it stored, however long the
refresh takes, instead of failing as "refreshing elsewhere"."""

import asyncio
from contextlib import closing
from typing import Any

import pytest

from atlas.connections import custom_mcp as live
from atlas.integrations import mcp_sign_in
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import Tokens, load_tokens, save_tokens
from atlas.store import custom_mcp
from atlas.store.db import connect
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio

NOW = 1_800_000_000.0


async def test_two_calls_needing_a_fresh_token_at_once_refresh_it_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    refreshed: list[str] = []

    async def refresh(_server: Any, _http: Any, tokens: Tokens, *, now: float) -> Tokens:
        refreshed.append(tokens.refresh_token)
        # A slow server: longer than the two seconds the second call once waited at most.
        await asyncio.sleep(3)
        return Tokens("access-2", "refresh-2", now + 3600, ())

    monkeypatch.setattr(mcp_sign_in, "refresh", refresh)
    with closing(connect()) as database:
        saved = custom_mcp.save(
            database,
            name="Company CRM",
            url="https://tools.example/mcp",
            auth="oauth",
            tools=[],
            now=NOW,
        )
        save_tokens(saved.credential_id, Tokens("access-1", "refresh-1", NOW - 1, ()))
        providers = Providers()

        async with asyncio.timeout(HANG_GUARD):
            tokens = await asyncio.gather(
                live.token(database, providers, saved, NOW),
                live.token(database, providers, saved, NOW),
            )

    assert tokens == ["access-2", "access-2"]
    assert refreshed == ["refresh-1"]
    stored = load_tokens(saved.credential_id)
    assert stored is not None and stored.refresh_token == "refresh-2"
