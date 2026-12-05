"""What a provider's clients use of one connection, its `Line`: the account, where and as whom it
is reached, and calls made with a fresh token."""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Protocol

import httpx

from atlas.crm_account import CrmAccount
from atlas.integrations.limits import Limit


class Line(Protocol):
    @property
    def account(self) -> str: ...

    @property
    def crm(self) -> CrmAccount | None: ...

    @property
    def settings(self) -> Mapping[str, str]: ...

    @property
    def http(self) -> httpx.AsyncClient: ...

    def now(self) -> float:
        """The run's time, in Unix seconds."""
        ...

    async def call[T](self, request: Callable[[str], Awaitable[T]]) -> T: ...

    def presents(self, token: str) -> dict[str, str]:
        """A sign-in's token as a Bearer; a pasted key as its connector presents one (Linear's
        alone, Figma's in its own header)."""
        ...

    async def keep_within(
        self, limits: tuple[Limit, ...], kind: str, *, units: int = 1
    ) -> None: ...

    def at_once(self, most: int) -> asyncio.Semaphore:
        """Shared by every run in this process (Xero allows five an organisation)."""
        ...


class ResearchLine(Line, Protocol):
    async def research_call(
        self,
        operation: str,
        request: Callable[[], Awaitable[dict[str, Any]]],
        *,
        minimum_units: int = 1,
    ) -> dict[str, Any]: ...
