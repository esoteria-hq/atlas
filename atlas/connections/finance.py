"""Finance providers' clients: an action of the provider's catalogue, as the user."""

from collections.abc import Awaitable, Callable
from typing import Any, cast

from atlas.connections.clients import Clients, Line
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_api import FinanceApi
from atlas.integrations.finance_apps import FINANCE_APPS
from atlas.integrations.finance_catalogue import ActionKind, Catalogue, FinanceAction
from atlas.integrations.finance_mcp import FinanceMcp

type Json = dict[str, Any]
type _Call = Callable[[Line, str, Json, str | None], Awaitable[Json]]


class _Finance:
    def __init__(self, name: str, catalogue: Catalogue, call: _Call) -> None:
        self._name = name
        self._catalogue = catalogue
        self._call = call

    @property
    def catalogue(self) -> Catalogue:
        return self._catalogue

    async def read(self, line: Line, action: str, arguments: Json) -> Json:
        self._of_kind(action, "read")
        return await self._call(line, action, arguments, None)

    async def change(
        self, line: Line, action: str, arguments: Json, *, once: str | None = None
    ) -> Json:
        self._of_kind(action, "change")
        return await self._call(line, action, arguments, once)

    async def current(self, line: Line, action: str, arguments: Json) -> Json:
        change = self._of_kind(action, "change")
        if change.guard is None:
            return {}
        guard = self._of_kind(change.guard, "read")
        if change.guard_arguments is not None:
            return await self._call(line, guard.name, change.guard_arguments(arguments), None)
        takes = cast(Json, guard.arguments.get("properties") or {})
        given = {k: v for k, v in arguments.items() if k in takes}
        return await self._call(line, guard.name, given, None)

    def _of_kind(self, name: str, kind: ActionKind) -> FinanceAction:
        action = self.catalogue.action(name)
        if action is None or action.kind != kind:
            raise ProviderError("not_allowed", f"{name} isn't one of Atlas's {self._name} {kind}s.")
        return action


def mcp_clients(finance: FinanceMcp) -> Clients:

    async def call(line: Line, action: str, arguments: Json, once: str | None) -> Json:
        http = line.http
        return await line.call(lambda token: finance.call(http, token, action, arguments))

    return Clients(
        products={"finance": finance.name}, finance=_Finance(finance.name, finance.catalogue, call)
    )


def api_clients(finance: FinanceApi) -> Clients:
    """Each request keeps within the provider's limits for the account, and a change is made once
    by `once`."""

    async def call(line: Line, action: str, arguments: Json, once: str | None) -> Json:
        http = line.http
        at = finance.at(line.crm) if line.crm else ""

        async def pace(endpoint: str) -> None:
            await line.keep_within(finance.limits, endpoint)

        async def run() -> Json:
            return await line.call(
                lambda token: finance.call(
                    http, token, action, arguments, pace=pace, once=once, at=at
                )
            )

        if finance.at_once is None:
            return await run()
        async with line.at_once(finance.at_once):
            return await run()

    return Clients(
        products={"finance": finance.name}, finance=_Finance(finance.name, finance.catalogue, call)
    )


def clients(provider: str) -> Clients:
    """Raises KeyError for a provider that isn't a finance app."""
    finance = FINANCE_APPS[provider]
    return mcp_clients(finance) if isinstance(finance, FinanceMcp) else api_clients(finance)
