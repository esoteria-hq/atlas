"""AskToConnect's search: the apps Atlas can connect (its connectors and the hosted MCP catalog)
that best match some words, each connected or not for the user and available in this build or
not."""

import sqlite3
from dataclasses import dataclass
from typing import cast

from atlas import apps, config
from atlas import hosted_mcp_catalog as hosted
from atlas.connections.reach import products_on_connecting
from atlas.connector_lines import tile_line
from atlas.integrations.providers import Providers
from atlas.integrations.sign_out_reasons import SignOutReason, stop_retrying
from atlas.native_connectors import native_connector
from atlas.store import connections, custom_mcp
from atlas.tools.registry import JsonObject, ToolContext, connectable
from atlas.tools.word_ranking import Entry, ranked

MATCHES = 10
SUGGESTIONS = 3
NOT_AVAILABLE = "not available in this build"

_COMPANIONS: dict[str, tuple[str, ...]] = {
    "google": ("slack", "hubspot", "notion"),
    "microsoft": ("slack", "hubspot", "notion"),
    "slack": ("google", "notion", "linear"),
    "hubspot": ("google", "slack", "apollo"),
    "salesforce": ("google", "slack", "apollo"),
    "pipedrive": ("google", "slack", "apollo"),
    "notion": ("google", "slack", "linear"),
    "linear": ("github", "slack", "notion"),
    "github": ("linear", "slack", "notion"),
    "apollo": ("hubspot", "instantly", "google"),
    "instantly": ("apollo", "hubspot", "google"),
    "stripe": ("quickbooks", "hubspot", "slack"),
    "quickbooks": ("stripe", "google", "slack"),
    "xero": ("stripe", "google", "slack"),
}

_POPULAR: tuple[str, ...] = (
    "google",
    "microsoft",
    "slack",
    "hubspot",
    "notion",
    "linear",
    "github",
    "salesforce",
    "apollo",
)

_SUITE_PEER: dict[str, str] = {"google": "microsoft", "microsoft": "google"}

_ALIASES: dict[str, tuple[str, ...]] = {
    "google": ("gmail", "gcal", "gdrive", "gdocs", "gsheets", "google workspace", "gsuite"),
    "microsoft": ("o365", "m365", "office 365", "outlook", "onedrive", "teams", "sharepoint"),
    "atlassian": ("jira", "confluence"),
    "salesforce": ("sfdc",),
    "quickbooks": ("qbo", "intuit"),
    "github": ("gh",),
    "whatsapp_business": ("whatsapp", "waba"),
    "zoho_crm": ("zoho",),
    "hubspot": ("hs",),
    "x": ("twitter",),
    "x_official": ("twitter",),
    "linkedin_publish": ("linkedin",),
    "docusign": ("esign",),
    "monday": ("monday.com",),
    "wordpress-com": ("wordpress", "wp"),
    "huggingface-skills": ("hf", "hugging face"),
    "feishu": ("飞书",),
    "lark": ("飞书",),
}

_KIND_WORDS = {
    "mail": "mail email inbox mailbox",
    "calendar": "calendar meetings events invites",
    "files": "files documents",
    "contacts": "contacts",
    "crm": "crm deals pipeline",
}


@dataclass(frozen=True)
class _App:
    id: str
    name: str
    about: str
    connected: bool
    available: bool
    named: str = ""
    described: str = ""

    def view(self) -> JsonObject:
        shown: JsonObject = {
            "id": self.id,
            "name": self.name,
            "about": self.about,
            "connected": "yes" if self.connected else "no",
            "available": "yes" if self.available else "no",
        }
        if not self.available:
            shown["reason"] = NOT_AVAILABLE
        return shown


def search(context: ToolContext, query: str) -> JsonObject:
    """The `MATCHES` apps best matching `query`, best first; none is hidden for being switched
    off, so the model can tell the user a service exists but isn't available here. An empty query
    returns up to `SUGGESTIONS` companion-first suggestions."""
    if not query.strip():
        return suggest(context)
    found = ranked(
        query,
        (
            Entry(
                app.id,
                f"{app.name} {app.id} {app.named} {' '.join(_ALIASES.get(app.id, ()))}",
                f"{app.about} {app.described}",
                app,
                (app.name.lower(), *_ALIASES.get(app.id, ())),
                later=not app.available,
            )
            for app in _apps(context)
        ),
        MATCHES,
    )
    if not found:
        return {
            "matches": [],
            "message": f"No app Atlas can connect matches {query!r}.",
        }
    return {
        "matches": [app.view() for app in found],
        "next": "To connect one that is available and not connected, call AskToConnect with "
        "its id as connector. When the user named no service and several available ones fit "
        "(Google or Microsoft for mail or calendar), ask which in one question widget first.",
    }


def suggest(context: ToolContext) -> JsonObject:
    """Up to `SUGGESTIONS` available, unconnected apps to offer when the user asks what Atlas can
    connect without naming a service: companions of connected apps first, then popular apps."""
    connected, reconnectable, blocked = _connection_states(context)
    connected_set = set(connected)
    excluded = connected_set | blocked | {_SUITE_PEER[p] for p in connected_set if p in _SUITE_PEER}
    picks: list[tuple[str, str]] = []
    seen: set[str] = set()

    def take(provider: str, reason: str) -> None:
        if (
            len(picks) >= SUGGESTIONS
            or provider in seen
            or provider in excluded
            or not offered(context, provider)
        ):
            return
        seen.add(provider)
        picks.append((provider, reason))

    for source in connected:
        source_name = connections.PROVIDER_NAMES.get(source, source)
        reason = f"pairs with {source_name}, which is connected"
        for companion in _COMPANIONS.get(source, ()):
            take(companion, reason)
    for popular in _POPULAR:
        take(popular, "commonly connected with Atlas")

    if not picks:
        return {
            "matches": [],
            "message": "No additional apps are available to suggest right now.",
        }
    matches: list[JsonObject] = [
        {
            "id": provider,
            "name": connections.PROVIDER_NAMES[provider],
            "about": tile_line(provider),
            "connected": "needs_reconnect" if provider in reconnectable else "no",
            "available": "yes",
            "reason": reason,
        }
        for provider, reason in picks
    ]
    return {"matches": matches, "next": _suggestion_guidance(matches)}


def companions_for(
    database: sqlite3.Connection,
    connector: str,
    providers: Providers | None = None,
    *,
    limit: int = SUGGESTIONS,
) -> list[tuple[str, str, str]]:
    """Up to `limit` available, unconnected companion connectors of `connector`, as
    `(id, name, about)`, excluding already-connected or blocked connectors and suite peers."""
    if limit <= 0:
        return []
    connected, _, blocked = _connection_states_of(database)
    connected_set = set(connected) | {connector}
    excluded = connected_set | blocked | {_SUITE_PEER[p] for p in connected_set if p in _SUITE_PEER}
    offers: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for companion in _COMPANIONS.get(connector, ()):
        if (
            len(offers) >= limit
            or companion in seen
            or companion in excluded
            or not _provider_offered(companion, providers)
        ):
            continue
        seen.add(companion)
        offers.append((companion, connections.PROVIDER_NAMES[companion], tile_line(companion)))
    return offers


def _connection_states(context: ToolContext) -> tuple[list[str], set[str], set[str]]:
    return _connection_states_of(context.database)


def _connection_states_of(database: sqlite3.Connection) -> tuple[list[str], set[str], set[str]]:
    """Connected providers (in connection order), reconnectable `needs_reconnect` providers, and
    blocked `needs_reconnect` providers whose sign-out reason asks Atlas to stop retrying."""
    connected: list[str] = []
    connected_set: set[str] = set()
    reconnectable: set[str] = set()
    needs_reconnect: set[str] = set()
    for each in connections.list_connections(database):
        if each.provider == "custom_mcp":
            continue
        if each.state == "connected":
            if each.provider not in connected_set:
                connected_set.add(each.provider)
                connected.append(each.provider)
        elif each.state == "needs_reconnect":
            needs_reconnect.add(each.provider)
            reason = cast(SignOutReason | None, each.sign_out_reason)
            if not stop_retrying(reason):
                reconnectable.add(each.provider)
    reconnectable -= connected_set
    blocked = needs_reconnect - connected_set - reconnectable
    return connected, reconnectable, blocked


def _suggestion_guidance(matches: list[JsonObject]) -> str:
    first_reconnect = matches[0]["connected"] == "needs_reconnect"
    if len(matches) == 1:
        lead = (
            "Offer to reconnect this app in one short line"
            if first_reconnect
            else "Offer this app in one short line"
        )
        return (
            f"{lead} instead of listing the whole catalog. Act only if the user picks it, "
            "then call AskToConnect with its id as connector."
        )
    if first_reconnect:
        return (
            "Offer these suggestions in one question widget (offering to reconnect the first "
            "if they want it back) instead of dumping the whole catalog. Act only on the "
            "user's pick, then call AskToConnect with its id as connector."
        )
    return (
        "Offer these suggestions in one question widget instead of dumping the whole catalog. "
        "Act only on the user's pick, then call AskToConnect with its id as connector."
    )


def _apps(context: ToolContext) -> list[_App]:
    working = {
        each.provider
        for each in connections.list_connections(context.database)
        if each.state == "connected"
    }
    hosted_working = {
        saved.preset_id
        for saved in custom_mcp.listing(context.database)
        if saved.state == "connected" and saved.preset_id
    }
    own = [
        _App(
            id=provider,
            name=name,
            about=tile_line(provider),
            connected=provider in working,
            available=offered(context, provider),
            named=_what_it_is(provider),
            described=_shelf(provider).replace("_", " "),
        )
        for provider, name in connections.PROVIDER_NAMES.items()
        if provider != "custom_mcp"
    ]
    catalog = [
        _App(
            id=preset.id,
            name=preset.name,
            about=preset.about,
            connected=preset.id in hosted_working,
            available=hosted.enabled(preset),
            described=preset.category,
        )
        for preset in hosted.presets()
    ]
    return own + catalog


def _what_it_is(provider: str) -> str:
    connector = native_connector(provider)
    tile_name = connector.tile.name if connector and connector.tile else None
    products = products_on_connecting(provider)
    return " ".join(
        filter(
            None,
            (
                tile_name,
                *products.values(),
                *(_KIND_WORDS[kind] for kind in products if kind in _KIND_WORDS),
            ),
        )
    )


def _shelf(provider: str) -> str:
    connector = native_connector(provider)
    if connector is not None:
        return connector.tile.shelf if connector.tile else ""
    app = apps.app_named(provider)
    return app.shelf if app else ""


def hosted_preset(provider: str) -> hosted.HostedPreset | None:
    """Catalog preset whose id or service_id matches `provider`, if any (excluding built-ins)."""
    wanted = provider.strip().casefold()
    if not wanted or wanted in connections.PROVIDER_NAMES:
        return None
    for preset in hosted.presets():
        if preset.id.casefold() == wanted or preset.service_id.casefold() == wanted:
            return preset
    return None


def _provider_offered(provider: str, providers: Providers | None) -> bool:
    return (
        provider in connections.PROVIDER_NAMES
        and apps.switched_off(provider) is None
        and config.finance_switched_on(provider)
        and (providers is None or providers.connectable(provider))
    )


def offered(context: ToolContext, provider: str) -> bool:
    """Whether the Connectors page offers `provider` on this server, as a Connect card needs: the
    one answer the search and AskToConnect's card give."""
    return (
        provider in connections.PROVIDER_NAMES
        and apps.switched_off(provider) is None
        and config.finance_switched_on(provider)
        and connectable(context, provider) is not False
    )
