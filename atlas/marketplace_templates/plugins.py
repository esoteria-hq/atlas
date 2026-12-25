"""Resolve Grok Bot marketplace plugin entries to Atlas connectors and connection state."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.hosted_mcp_catalog import presets
from atlas.store import connections, custom_mcp
from atlas.store.connections import PROVIDER_NAMES

type PluginAvailability = Literal["connected", "needs_reconnect", "available", "unavailable"]


@dataclass(frozen=True)
class PluginConnectorMapping:
    """How a Grok Bot marketplace plugin maps to Atlas's native providers or hosted MCP catalog."""

    kind: Literal["provider", "hosted_mcp"]
    target_id: str
    atlas_name: str


@dataclass(frozen=True)
class ResolvedTemplatePlugin:
    """Live Atlas connector availability for one plugin declared by a Grok Bot template."""

    plugin_id: str
    name: str
    description: str
    status: PluginAvailability
    atlas_connector_id: str | None = None
    atlas_connector_name: str | None = None


# Canonical mapping of Grok Bot marketplace plugin IDs and lowercase names to Atlas connectors.
_BY_PLUGIN_ID: dict[str, tuple[Literal["provider", "hosted_mcp"], str]] = {
    "45893410": ("provider", "google"),  # Gmail
    "45893411": ("provider", "google"),  # Google Calendar
    "45893412": ("provider", "google"),  # Google Docs
    "45893413": ("provider", "google"),  # Google Drive
    "45893414": ("provider", "google"),  # Google Sheets
    "45893415": ("provider", "google"),  # Google Slides
    "47662907": ("provider", "google"),  # Google Slides (legacy id)
    "47662908": ("provider", "google"),  # Google Sheets (legacy id)
    "66339841": ("provider", "google"),  # Google Sheets (new id)
    "674": ("provider", "slack"),
    "404": ("provider", "notion"),
    "512": ("provider", "linear"),
    "47725205": ("provider", "salesforce"),
    "72724863": ("provider", "salesforce"),  # Salesforce in Grok Bot
    "77083000": ("provider", "google_ads"),  # Google Ads
    "86150995": ("provider", "google_analytics"),  # Google Analytics
    "88758609": ("provider", "google_search_console"),  # Google Search Console
    "89009486": ("provider", "expensify"),  # Expensify
    "94862534": ("provider", "dataverse"),  # Microsoft Dynamics 365 Sales
    "657": ("provider", "figma"),
    "49086599": ("provider", "x_official"),
    "49339689": ("provider", "hubspot"),
    "62459236": ("provider", "attio"),
    "48677658": ("provider", "github"),
    "11976": ("provider", "mixpanel"),
    "86234694": ("provider", "mixpanel"),  # Mixpanel (20 Dec id)
    "48668144": ("provider", "agentmail"),
    "57302029": ("provider", "microsoft"),  # Outlook
    "57302028": ("provider", "microsoft"),  # OneDrive
    "1411": ("provider", "datadog"),
    "32766883": ("provider", "ramp"),
    "49110469": ("provider", "clay"),
    "62459238": ("provider", "hunter"),
    "5609": ("hosted_mcp", "granola"),
    "651": ("hosted_mcp", "hex"),
    "47725204": ("hosted_mcp", "gong"),
    "49104326": ("hosted_mcp", "ashby"),
    "51168001": ("hosted_mcp", "profound"),
    "649": ("hosted_mcp", "vercel"),
    "579": ("hosted_mcp", "sentry"),
    "89181669": ("hosted_mcp", "mcp-mail"),  # Superhuman Mail
}

_BY_NAME: dict[str, tuple[Literal["provider", "hosted_mcp"], str]] = {
    "gmail": ("provider", "google"),
    "google calendar": ("provider", "google"),
    "google docs": ("provider", "google"),
    "google drive": ("provider", "google"),
    "google sheets": ("provider", "google"),
    "google slides": ("provider", "google"),
    "google ads": ("provider", "google_ads"),
    "google analytics": ("provider", "google_analytics"),
    "google search console": ("provider", "google_search_console"),
    "expensify": ("provider", "expensify"),
    "microsoft dynamics 365 sales": ("provider", "dataverse"),
    "dynamics 365 sales": ("provider", "dataverse"),
    "slack": ("provider", "slack"),
    "notion": ("provider", "notion"),
    "notion-workspace": ("provider", "notion"),
    "linear": ("provider", "linear"),
    "salesforce": ("provider", "salesforce"),
    "salesforce in grok bot": ("provider", "salesforce"),
    "salesforce-headless-360": ("provider", "salesforce"),
    "salesforce (custom)": ("provider", "salesforce"),
    "figma": ("provider", "figma"),
    "x": ("provider", "x_official"),
    "hubspot": ("provider", "hubspot"),
    "attio": ("provider", "attio"),
    "github": ("provider", "github"),
    "mixpanel": ("provider", "mixpanel"),
    "agentmail": ("provider", "agentmail"),
    "outlook": ("provider", "microsoft"),
    "onedrive": ("provider", "microsoft"),
    "datadog": ("provider", "datadog"),
    "ramp": ("provider", "ramp"),
    "clay": ("provider", "clay"),
    "hunter": ("provider", "hunter"),
    "granola": ("hosted_mcp", "granola"),
    "hex": ("hosted_mcp", "hex"),
    "gong": ("hosted_mcp", "gong"),
    "ashby": ("hosted_mcp", "ashby"),
    "profound": ("hosted_mcp", "profound"),
    "vercel": ("hosted_mcp", "vercel"),
    "sentry": ("hosted_mcp", "sentry"),
    "superhuman mail": ("hosted_mcp", "mcp-mail"),
}


def _map_plugin(plugin_id: str, name: str) -> PluginConnectorMapping | None:
    """Map a marketplace plugin entry to an Atlas native provider or hosted MCP preset."""
    pair = _BY_PLUGIN_ID.get(plugin_id.strip()) or _BY_NAME.get(name.strip().lower())
    if pair is None:
        return None
    kind, target_id = pair
    if kind == "provider":
        if target_id not in PROVIDER_NAMES:
            return None
        return PluginConnectorMapping("provider", target_id, PROVIDER_NAMES[target_id])
    preset = next((p for p in presets() if p.id == target_id), None)
    if preset is None:
        return None
    return PluginConnectorMapping("hosted_mcp", preset.id, preset.name)


def resolve_plugins(
    database: sqlite3.Connection,
    plugins: list[dict[str, str]],
) -> list[ResolvedTemplatePlugin]:
    """Evaluate each template plugin against the user's current Atlas connections."""
    provider_states: dict[str, set[str]] = {}
    for conn in connections.list_connections(database):
        provider_states.setdefault(conn.provider, set()).add(conn.state)

    mcp_states: dict[str, set[str]] = {}
    for saved in custom_mcp.listing(database):
        if saved.preset_id:
            mcp_states.setdefault(saved.preset_id, set()).add(saved.state)

    resolved: list[ResolvedTemplatePlugin] = []
    for item in plugins:
        plugin_id = str(item.get("pluginId") or "")
        name = str(item.get("name") or "")
        description = str(item.get("description") or "")
        mapping = _map_plugin(plugin_id, name)
        if mapping is None:
            resolved.append(
                ResolvedTemplatePlugin(
                    plugin_id=plugin_id,
                    name=name,
                    description=description,
                    status="unavailable",
                )
            )
            continue

        if mapping.kind == "provider":
            # X can be connected as either `x_official` or `x`.
            keys = (
                ("x_official", "x") if mapping.target_id == "x_official" else (mapping.target_id,)
            )
            states: set[str] = set()
            for key in keys:
                states.update(provider_states.get(key, set()))
        else:
            states = set(mcp_states.get(mapping.target_id, set()))

        if "connected" in states:
            status: PluginAvailability = "connected"
        elif states:
            status = "needs_reconnect"
        else:
            status = "available"

        resolved.append(
            ResolvedTemplatePlugin(
                plugin_id=plugin_id,
                name=name,
                description=description,
                status=status,
                atlas_connector_id=mapping.target_id,
                atlas_connector_name=mapping.atlas_name,
            )
        )
    return resolved
