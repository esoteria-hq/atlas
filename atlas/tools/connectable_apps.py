"""AskToConnect's search: the apps Atlas can connect (its connectors and the hosted MCP catalog)
that best match some words, each connected or not for the user and available in this build or
not, like Grok's catalog search (`installed=yes/no` there is `connected` here). An app is found by
its name, its products' ("gmail") or what it does ("email", "crm"), as Grok's is by "what you're
after in natural language — the service name works"
(~/code/atlas-studies/grokbot/skills/managed/add-connector/SKILL.md:10); among equal matches the
ones this server offers come first."""

from dataclasses import dataclass

from atlas import apps, config
from atlas import hosted_mcp_catalog as hosted
from atlas.connections.reach import products_of
from atlas.connector_lines import tile_line
from atlas.native_connectors import native_connector
from atlas.store import connections, custom_mcp
from atlas.tools.registry import JsonObject, ToolContext, connectable
from atlas.tools.word_ranking import Entry, ranked

MATCHES = 10
NOT_AVAILABLE = "not available in this build"

# The words a user asks for each kind of work by, which find the apps Atlas reaches for it: an
# app that does the work outranks one whose line mentions it (live 2026-11-07 "email gmail
# outlook inbox" found ten email finders and no mailbox).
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
    hosted: bool
    # What finds it besides its name and id (its tile's name, its products, what it does), and
    # what describes it besides `about` (its Connectors shelf or catalog category).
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
        if self.hosted:
            shown["connects_on"] = "its tile on the Connectors page"
        return shown


def search(context: ToolContext, query: str) -> JsonObject:
    """The `MATCHES` apps best matching `query`, best first; none is hidden for being switched
    off, so the model can tell the user a service exists but isn't available here."""
    found = ranked(
        query,
        (
            Entry(
                app.id,
                f"{app.name} {app.id} {app.named}",
                f"{app.about} {app.described}",
                app,
                (app.name.lower(),),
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
        "its id as connector; a hosted one connects from its tile on the Connectors page, so "
        "point the user there. When the user named no service and several available ones fit "
        "(Google or Microsoft for mail or calendar), ask which in one question widget first.",
    }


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
            hosted=False,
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
            hosted=True,
            described=preset.category,
        )
        for preset in hosted.presets()
    ]
    return own + catalog


def _what_it_is(provider: str) -> str:
    """The words besides its name that find one of Atlas's own apps: its tile's name ("Microsoft
    365"), its products ("Outlook") and the words for the kinds of work it does ("email")."""
    connector = native_connector(provider)
    tile_name = connector.tile.name if connector and connector.tile else None
    products = products_of(provider)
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
    """The Connectors page's shelf the app sits on ("mail_and_calendar"); "" for one with none."""
    connector = native_connector(provider)
    if connector is not None:
        return connector.tile.shelf if connector.tile else ""
    app = apps.app_named(provider)
    return app.shelf if app else ""


def offered(context: ToolContext, provider: str) -> bool:
    """Whether the Connectors page offers `provider` on this server, as a Connect card needs: the
    one answer the search and AskToConnect's card give."""
    return (
        provider in connections.PROVIDER_NAMES
        and apps.switched_off(provider) is None
        and config.finance_switched_on(provider)
        and connectable(context, provider) is not False
    )
