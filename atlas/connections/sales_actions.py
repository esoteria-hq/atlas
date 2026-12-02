"""Shared discovery for native sales connections; mutations require an exact reviewed call."""

from atlas import sales_access
from atlas.connections.clients import Line
from atlas.integrations import hubspot, mcp, pipedrive, sales_catalogue, sales_requests, salesforce
from atlas.integrations.apollo import MCP_URL
from atlas.integrations.app_actions import AppAction
from atlas.integrations.errors import ProviderError
from atlas.integrations.sales_catalogue import Json
from atlas.sales_arguments import check_arguments
from atlas.sales_policy import DENIED, operation_runs


def require_review() -> None:
    if not sales_access.reviewed():
        raise ProviderError("not_allowed", "This sales operation needs exact action review.")


class SalesActions:
    def __init__(self, provider: str) -> None:
        self.provider = provider

    async def actions(self, line: Line) -> list[AppAction]:
        if self.provider == "apollo":
            listed = await line.call(
                lambda token: mcp.list_tools(line.http, MCP_URL, token, server="Apollo")
            )
            return [
                AppAction(t.name, t.description, t.input_schema, annotations=t.annotations)
                for t in listed
                if operation_runs("apollo", t.name) != "never"
            ]
        return [
            o.action()
            for o in sales_catalogue.operations(self.provider).values()
            if operation_runs(self.provider, o.id, method=o.method, path=o.path) != "never"
        ]

    async def waits_on_card(self, line: Line, action: str, arguments: Json) -> bool:
        # Every change of a native sales app waits on exact review already (`require_review`).
        return False

    async def run(self, line: Line, action: str, arguments: Json) -> Json:
        if self.provider == "apollo":
            runs = operation_runs("apollo", action)
            if runs == "never":
                raise ProviderError("not_allowed", DENIED)
            if runs != "reads":
                require_review()
            try:
                check_arguments("apollo", action, arguments)
            except ValueError as error:
                raise ProviderError("not_allowed", str(error)) from error
            listed = {a.id for a in await self.actions(line)}
            if action not in listed:
                raise ProviderError("not_found", f"Apollo has no connected tool {action}.")
            result = await line.call(
                lambda token: mcp.call_tool(
                    line.http, MCP_URL, token, action, arguments, server="Apollo"
                )
            )
            return sales_requests.without_secrets(
                result, credentials="key" in action.lower() or "token" in action.lower()
            )
        operation = sales_catalogue.operations(self.provider).get(action)
        if operation is None:
            raise ProviderError("not_found", f"{self.provider} has no action {action}.")
        if (
            operation_runs(self.provider, action, method=operation.method, path=operation.path)
            == "never"
        ):
            raise ProviderError("not_allowed", DENIED)
        if not operation.reads:
            require_review()
        limits = {
            "hubspot": hubspot.LIMITS,
            "pipedrive": pipedrive.LIMITS,
            "salesforce": salesforce.LIMITS,
        }.get(self.provider, ())
        if limits:
            await line.keep_within(limits, "search" if "/search" in operation.path else "request")
        address = line.crm.address if line.crm else ""
        return await line.call(
            lambda token: sales_requests.send(
                line.http, self.provider, address, token, operation, arguments
            )
        )
