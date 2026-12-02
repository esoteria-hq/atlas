"""Native sales entries for shared action discovery; their connection setup stays native. GitHub's
entry (`atlas.github_sheet`) is found beside them."""

import json
from pathlib import Path

from atlas import apps
from atlas.apps_entry import ApiRoute, App, AppShelf, McpRoute
from atlas.github_sheet import GITHUB
from atlas.sales_policy import SALES_SHELVES as SALES_SHELVES

_ACCESS: dict[str, dict[str, list[str]]] = json.loads(
    Path(__file__).with_name("sales_operations.json").read_text()
)


def _entry(provider: str, name: str, shelf: AppShelf, host: str) -> App:
    return App(
        id=provider,
        name=name,
        what=f"Use {name}'s connected capabilities",
        shelf=shelf,
        route=McpRoute("https://mcp.apollo.io/mcp")
        if provider == "apollo"
        else ApiRoute(base=f"https://{host}", hosts=(host,)),
        connects_by="key" if provider in {"clay", "instantly"} else "sign_in",
        reads="The connected account's API resources and records",
        may_change="Requested vendor operations within the account's permissions",
        who_signed_in=None,
        free=tuple(_ACCESS.get(provider, {}).get("reads", [])),
        never=tuple(_ACCESS.get(provider, {}).get("never", [])),
    )


NATIVE_APPS = (
    _entry("apollo", "Apollo", "find_people", "mcp.apollo.io"),
    _entry("clay", "Clay", "research", "api.clay.com"),
    _entry("hubspot", "HubSpot", "crm", "api.hubapi.com"),
    _entry("salesforce", "Salesforce", "crm", "login.salesforce.com"),
    _entry("pipedrive", "Pipedrive", "crm", "api.pipedrive.com"),
    _entry("instantly", "Instantly", "outreach", "api.instantly.ai"),
)


def every_app() -> tuple[App, ...]:
    """Every app the shared app tools reach: the apps table's, the native sales apps' and
    GitHub's, as the table stands now."""
    return (*apps.APPS, *NATIVE_APPS, GITHUB)


def native_app(provider: str) -> App | None:
    return next((app for app in NATIVE_APPS if app.id == provider), None)


def discoverable_app(named: str) -> App | None:
    """Resolve the same provider ID or display name at discovery, scope and dispatch boundaries."""
    wanted = named.strip().casefold()
    return next(
        (
            app
            for app in every_app()
            if app.switched_off is None and wanted in (app.id, app.name.casefold())
        ),
        None,
    )
