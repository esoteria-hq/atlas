"""Finance providers' clients ("finance": an action of the provider's catalogue, as the user), made
from the provider's integration (`integrations.finance_apps`): one way for a provider reached
through its MCP server (`finance_mcp`) and one for a provider reached through its REST API
(`finance_api`), whose requests keep within its limits and whose changes are made once by the
Finance card's id."""

from collections.abc import Awaitable, Callable
from typing import Any, cast

from atlas.connections.clients import Clients, Line
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_api import FinanceApi
from atlas.integrations.finance_apps import FINANCE_APPS
from atlas.integrations.finance_catalogue import ActionKind, Catalogue, FinanceAction
from atlas.integrations.finance_mcp import FinanceMcp

type Json = dict[str, Any]
# One action as the rep, through the line: given the action, its arguments and the card's id.
type _Call = Callable[[Line, str, Json, str | None], Awaitable[Json]]


class _Finance:
    """A finance provider's `Finance` clients over its catalogue, whatever reaches it."""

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
    """The clients of a finance provider reached through its MCP server: finance work only."""

    async def call(line: Line, action: str, arguments: Json, once: str | None) -> Json:
        http = line.http
        return await line.call(lambda token: finance.call(http, token, action, arguments))

    return Clients(
        products={"finance": finance.name}, finance=_Finance(finance.name, finance.catalogue, call)
    )


def api_clients(finance: FinanceApi) -> Clients:
    """The clients of a finance provider reached through its REST API: finance work only, each
    request within the provider's limits for the account (and, where it limits them, no more in
    flight at once), a change made once by `once`, each request given which account it is in when
    the connection says (QuickBooks' company address, Xero's organisation: `FinanceApi.at`)."""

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
    """The clients of the finance app `provider`, by how its integration reaches it. Raises
    KeyError for a provider that isn't a finance app."""
    finance = FINANCE_APPS[provider]
    return mcp_clients(finance) if isinstance(finance, FinanceMcp) else api_clients(finance)
