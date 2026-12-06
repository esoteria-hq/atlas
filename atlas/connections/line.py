"""What a provider's clients use of one connection, its `Line`: the account, where and as whom it
is reached, and calls made with a fresh token, carried as the connection's kind of credential
takes it (a sign-in's token, or a key the user pasted)."""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Protocol

import httpx

from atlas.crm_account import CrmAccount
from atlas.integrations.limits import Limit


class Line(Protocol):
    """What a provider's clients use of a connection (its `Reach`): the account, the CRM account
    a CRM's connection is in (where its API is reached, when that differs by account), the
    answers the user gave when connecting it (an app at their own address: where it is), the
    scopes it granted, the provider's HTTP client, the time, a call made with a fresh token and
    the headers that carry it, a wait that keeps the next request of a kind within the provider's
    published limits, and a cap on its requests in flight at once."""

    @property
    def account(self) -> str: ...

    @property
    def crm(self) -> CrmAccount | None: ...

    @property
    def settings(self) -> Mapping[str, str]: ...

    @property
    def scopes(self) -> tuple[str, ...]: ...

    @property
    def http(self) -> httpx.AsyncClient: ...

    def now(self) -> float:
        """The run's time, in Unix seconds."""
        ...

    async def call[T](self, request: Callable[[str], Awaitable[T]]) -> T: ...

    def presents(self, token: str) -> dict[str, str]:
        """The headers carrying `token`, the one `call` gave, on a request to the provider: a
        sign-in's as a Bearer, a key the user pasted as its connector presents one (Linear's
        alone, Figma's in its own header)."""
        ...

    async def keep_within(
        self, limits: tuple[Limit, ...], kind: str, *, units: int = 1
    ) -> None: ...

    def at_once(self, most: int) -> asyncio.Semaphore:
        """A hold on one of `most` places for the connection's requests in flight at once, shared
        by every run in this process (Xero allows five an organisation)."""
        ...


class ResearchLine(Line, Protocol):
    async def research_call(
        self,
        operation: str,
        request: Callable[[], Awaitable[dict[str, Any]]],
        *,
        minimum_units: int = 1,
    ) -> dict[str, Any]: ...
