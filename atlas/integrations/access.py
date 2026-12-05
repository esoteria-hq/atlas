"""Fresh access tokens for the rep's connections, refreshed one at a time per connection, each
provider its own way (`Refresh`).

Two runs that need a fresh token at once make one refresh, in one process or across two (`atlas
serve` and `atlas worker` each refresh, under the connection's `TokensLock`): the second waits
for the first and uses what it stored, which matters where each refresh token works once (Slack,
Microsoft). A reconnect while a refresh is out wins: the refresh's tokens are dropped. A refresh
the provider refuses as signed out means the user must reconnect.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Protocol

import httpx

from atlas.integrations import oauth
from atlas.integrations.errors import ProviderError
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.tokens import (
    Tokens,
    TokensLock,
    check_sealing,
    load_tokens,
    save_tokens,
)

logger = logging.getLogger(__name__)

# A token with less than this left is refreshed before it is used.
_MARGIN_SECONDS = 60.0
# How often a process looks again whether another has finished refreshing a connection's tokens.
_LOCK_LOOK_SECONDS = 0.1


class Refresh(Protocol):
    """A provider's way of refreshing a connection's tokens, `now` being Unix seconds. Raises
    oauth.SignedOut when the rep's sign-in is gone, OAuthError for any other refusal (the
    provider busy or failing: tried again later, the connection left as it is)."""

    def __call__(
        self, app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float
    ) -> Awaitable[Tokens]: ...


class Access:
    """The process's refreshing of tokens; `wait` is how it waits for another process's refresh
    to end (tests record instead of sleeping)."""

    def __init__(self, wait: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        self._locks: dict[str, asyncio.Lock] = {}
        self._wait = wait

    async def token(
        self,
        app: OAuthApp,
        http: httpx.AsyncClient,
        connection_id: str,
        *,
        refresh: Refresh,
        now: float,
        in_logs: str,
        refused: str | None = None,
    ) -> str:
        """An access token for the connection that is good for at least another minute,
        `refresh`ed when it isn't; `in_logs` is how logs name the connection (its provider, and
        in Slack its workspace's id; never its address). With `refused`, the provider just
        refused that token: a newer one is returned, refreshed unless another run already did.
        Raises ProviderError (`needs_reconnect`: the rep must connect the account again)."""
        async with self._locks.setdefault(connection_id, asyncio.Lock()):
            tokens = _stored(connection_id)
            if _usable(tokens, now=now, refused=refused):
                return tokens.access_token
            async with self._held(connection_id):
                # Another process may have refreshed them while this one waited for the lock.
                tokens = _stored(connection_id)
                if _usable(tokens, now=now, refused=refused):
                    return tokens.access_token
                check_sealing()
                fresh = await _refreshed(
                    app, http, tokens, refresh=refresh, now=now, in_logs=in_logs
                )
                # A reconnect saves without the lock: its tokens, if they came meanwhile, stay.
                latest = _stored(connection_id)
                if latest.refresh_token != tokens.refresh_token:
                    return latest.access_token
                save_tokens(connection_id, fresh)
                logger.info("refreshed the token of %s", in_logs)
                return fresh.access_token

    @asynccontextmanager
    async def _held(self, connection_id: str) -> AsyncGenerator[None]:
        """The connection's tokens lock, waited for while another process holds it."""
        lock = TokensLock(connection_id)
        while not lock.take():
            await self._wait(_LOCK_LOOK_SECONDS)
        try:
            yield
        finally:
            lock.release()


def _stored(connection_id: str) -> Tokens:
    tokens = load_tokens(connection_id)
    if tokens is None:
        raise ProviderError("needs_reconnect", "Atlas has no sign-in for it on file.")
    return tokens


def _usable(tokens: Tokens, *, now: float, refused: str | None) -> bool:
    """Whether the stored access token will do: good for another minute, or, when the provider
    just refused one, a newer one than that."""
    if refused is not None:
        return tokens.access_token != refused
    return tokens.expires_at is None or tokens.expires_at - now > _MARGIN_SECONDS


async def _refreshed(
    app: OAuthApp,
    http: httpx.AsyncClient,
    tokens: Tokens,
    *,
    refresh: Refresh,
    now: float,
    in_logs: str,
) -> Tokens:
    name = app.name
    try:
        return await refresh(app, http, tokens, now=now)
    except oauth.SignedOut as error:
        logger.warning("%s needs reconnecting: %s", in_logs, error.error)
        raise ProviderError(
            "needs_reconnect", f"{name} no longer accepts Atlas's sign-in."
        ) from error
    except oauth.OAuthError as error:
        logger.warning("refreshing the token of %s failed: %s", in_logs, error.error)
        raise ProviderError(
            "failed", f"{name} couldn't refresh Atlas's sign-in just now."
        ) from error
    except httpx.HTTPError as error:
        raise ProviderError("failed", f"{name} didn't answer.") from error
