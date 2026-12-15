"""The clients of an app of the apps table: its actions, and running one, as the user."""

from collections.abc import Mapping
from typing import Any, cast

from atlas.apps import ApiRoute, App, McpRoute, address_asked, app_named
from atlas.connections.clients import Clients, Line, ResearchLine
from atlas.integrations import api_apps, mcp_apps
from atlas.integrations.app_actions import AppAction
from atlas.integrations.errors import ProviderError
from atlas.store.allowances import AllowanceExceeded


class _OnItsMcpServer:
    def __init__(self, app: App) -> None:
        self._app = app

    async def actions(self, line: Line) -> list[AppAction]:
        app, http, at = self._app, line.http, self._at(line)
        return await line.call(lambda token: mcp_apps.actions(app, http, token, at=at))

    async def run(self, line: Line, action: str, arguments: dict[str, Any]) -> dict[str, Any]:
        app, http, at = self._app, line.http, self._at(line)
        return await line.call(
            lambda token: mcp_apps.run(app, http, token, action, arguments, at=at)
        )

    async def waits_on_card(self, line: Line, action: str, arguments: dict[str, Any]) -> bool:
        return action in self._app.seen_by_others

    def _at(self, line: Line) -> str | None:
        asked = address_asked(self._app)
        return line.settings.get(asked.id) if asked is not None else None


class _OnItsApi:
    def __init__(self, app: App) -> None:
        self._app = app

    async def actions(self, line: Line) -> list[AppAction]:
        return api_apps.actions(self._entry())

    async def waits_on_card(self, line: Line, action: str, arguments: dict[str, Any]) -> bool:
        return action in self._app.seen_by_others

    async def run(self, line: Line, action: str, arguments: dict[str, Any]) -> dict[str, Any]:
        app, http, settings = self._entry(), line.http, line.settings
        secrets = cast(Mapping[str, str] | None, getattr(line, "secrets", None))

        async def request(token: str) -> dict[str, Any]:
            route = app.route
            if isinstance(route, ApiRoute) and action in route.research_bounds:
                try:
                    return await cast(ResearchLine, line).research_call(
                        app.id + "_" + action,
                        lambda: api_apps.run(
                            app, http, token, action, arguments, settings, secrets
                        ),
                        minimum_units=route.research_bounds[action],
                    )
                except (ValueError, AllowanceExceeded) as error:
                    raise ProviderError("not_allowed", str(error)) from error
            return await api_apps.run(app, http, token, action, arguments, settings, secrets)

        return await line.call(request)

    def _entry(self) -> App:
        return app_named(self._app.id) or self._app


def clients(app: App) -> Clients:
    products = {"apps": app.name}
    if app.id in {"twilio", "whatsapp_business"}:
        products["messaging"] = app.name
    if isinstance(app.route, McpRoute):
        return Clients(products=products, apps=_OnItsMcpServer(app))
    return Clients(products=products, apps=_OnItsApi(app))
