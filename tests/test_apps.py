"""The apps table: every entry sits on a shelf the Connectors page has, and says where Atlas
reaches it and how the user connects it."""

from typing import get_args
from urllib.parse import urlsplit

from atlas.api.contracts.connections import KeyProvider, Provider
from atlas.api.contracts.connectors import ConnectorShelf
from atlas.apps import (
    APPS,
    ApiRoute,
    App,
    BalanceRead,
    McpRoute,
)
from atlas.integrations import api_apps
from atlas.store.connections import PROVIDER_NAMES, save_connection
from atlas.store.db import connect
from atlas.tools.app_rules import how_it_runs

_SIGN_INS = set(get_args(Provider.__value__))
_KEYS = set(get_args(KeyProvider.__value__))
_RESEARCHED = frozenset(
    {
        *("attio", "close", "folk", "streak", "dayai", "affinity", "activecampaign", "copper"),
        *("nutshell", "hunter", "prospeo", "rocketreach", "anymailfinder", "findymail", "lusha"),
        *("leadmagic", "dropcontact", "bouncer", "signalhire", "tomba", "icypeas", "fullenrich"),
        *("zerobounce", "theirstack", "storeleads", "explorium", "coresignal", "smartlead", "n8n"),
    }
)
_VENDOR_MCP = frozenset(
    {
        *("atlassian", "asana", "monday", "clickup", "todoist", "airtable", "calendly"),
        *("fireflies", "dropbox", "gamma", "canva", "miro"),
    }
)
_SWITCHED_OFF = frozenset(
    {
        *("smartlead", "lusha", "zerobounce", "dropcontact"),
        *("affinity", "dayai", "leadmagic", "explorium", "bouncer", "fullenrich"),
    }
)

_RELATIONSHIP_REMOVALS = {
    "copper": {"unrelateRecord"},
    "nutshell": {"deleteLeadCompetitorRelationship", "deleteProductOnLead"},
    "smartlead": {
        "deleteLeadFromCampaign",
        "removeTagFromLead",
        "removeFromBlockList",
        "removeEmailAccountsFromCampaign",
        "removeTagsFromCampaigns",
        "removeTagsFromEmailAccounts",
    },
}


def _problems(app: App) -> list[str]:
    problems: list[str] = []
    if app.shelf not in get_args(ConnectorShelf.__value__):
        problems.append("no shelf")
    if not (app.id and app.name and app.reads):
        problems.append("no id, name or words on its tile")
    if isinstance(app.route, McpRoute):
        problems += _mcp_route_problems(app, app.route)
    if isinstance(app.route, ApiRoute):
        problems += _api_route_problems(app, app.route)
    wire = _KEYS if app.connects_by == "key" else _SIGN_INS
    if app.id not in wire:
        problems.append("not on the wire's provider list for how it connects")
    if PROVIDER_NAMES.get(app.id) != app.name:
        problems.append("not in the display names")
    if app.who_signed_in is not None and not (
        app.who_signed_in.action and app.who_signed_in.account and app.who_signed_in.address
    ):
        problems.append("a who-is-signed-in read without its action or fields")
    if app.switched_off is not None and not app.switched_off.strip():
        problems.append("switched off without saying why")
    return problems + _key_problems(app) + _sheet_problems(app)


def _key_problems(app: App) -> list[str]:
    if app.connects_by != "key":
        return ["a key test for an app that takes no key"] if app.key_check else []
    problems: list[str] = []
    if app.key_help is None:
        problems.append("a key without where to find it")
    if app.key_check is None or app.key_check.action not in app.free:
        problems.append("a key with no free read to test it")
    login = app.route.login if isinstance(app.route, ApiRoute) else None
    asked = {setting.id for setting in app.settings if setting.asked == "with_key"}
    if (
        isinstance(app.route, ApiRoute)
        and app.route.auth == "basic"
        and not app.route.basic_user
        and login not in asked
    ):
        problems.append("a key travelling with a login it doesn't ask beside it")
    return problems


def _mcp_route_problems(app: App, route: McpRoute) -> list[str]:
    before = [setting for setting in app.settings if setting.asked == "before_sign_in"]
    if app.connects_by != "address_then_sign_in":
        problems = (
            [] if route.address.startswith("https://") else ["no https address for its MCP server"]
        )
        return problems + (["a setting asked before a sign-in at no address"] if before else [])
    problems: list[str] = []
    if route.address and not route.address.startswith("/"):
        problems.append("a whole address for an MCP server at the rep's own address")
    if [setting.kind for setting in before] != ["text"]:
        problems.append("not asking the rep's own address, as text, before the sign-in")
    return problems


def _api_route_problems(app: App, route: ApiRoute) -> list[str]:
    problems: list[str] = []
    if route.tenant_setting:
        if not any(s.id == route.tenant_setting and s.identity for s in app.settings):
            problems.append("a tenant origin without an immutable setup setting")
    elif not (route.base.startswith("https://") and urlsplit(route.base).hostname in route.hosts):
        problems.append("no https API base among its hosts")
    if app.connects_by == "sign_in" and route.sign_in is None:
        problems.append("a sign-in with nowhere to sign in")
    if app.shelf == "finance":
        from atlas.integrations.zoho_books import BOOKS

        assert app.id == BOOKS.provider and BOOKS.catalogue.actions
        return problems
    try:
        methods = api_apps.methods(app)
    except FileNotFoundError:
        return [*problems, "no catalogue"]
    for action in sorted(_named(app) - set(methods)):
        problems.append(f"{action} isn't in its catalogue")
    for method in methods.values():
        if (
            method.http_method == "DELETE"
            and how_it_runs(app, method.id) != "never"
            and method.id not in _RELATIONSHIP_REMOVALS.get(app.id, set())
        ):
            problems.append(f"{method.id} deletes but isn't never offered")
        if method.id in app.free and not method.reads:
            problems.append(f"{method.id} is a free read its catalogue says changes something")
    return problems


def _named(app: App) -> set[str]:
    named = {*app.never, *app.free, *app.changes, *(cap.action for cap in app.caps)}
    named |= {spends.action for spends in app.credits}
    named |= {spends.balance.action for spends in app.credits if spends.balance is not None}
    named |= {launch.action for launch in app.launches}
    named |= {launch.while_sending.action for launch in app.launches if launch.while_sending}
    named |= {app.balance.action} if isinstance(app.balance, BalanceRead) else set()
    named |= {app.key_check.action} if app.key_check else set()
    return named | ({app.who_signed_in.action} if app.who_signed_in else set())


def _sheet_problems(app: App) -> list[str]:
    problems: list[str] = []
    if app.shelf == "find_people" and not app.credits:
        problems.append("a finder without its credit actions")
    kinds = (
        app.never,
        app.free,
        app.changes,
        tuple(spends.action for spends in app.credits),
        tuple(launch.action for launch in app.launches),
    )
    listed = [action for kind in kinds for action in set(kind)]
    for action in sorted({action for action in listed if listed.count(action) > 1}):
        problems.append(f"{action} is listed as more than one kind")
    for spends in app.credits:
        asked = spends.asked_for.credits.values() if spends.asked_for else ()
        if (
            (spends.credits_per_item or 0) < 0
            or spends.items_per_charge < 1
            or min(asked, default=0) < 0
        ):
            problems.append(f"{spends.action} has a cost that can't be")
        if spends.asked_for and not spends.items:
            problems.append(
                f"{spends.action} prices what each item asks for without naming its items"
            )
        if any(more < (spends.credits_per_item or 0) for more in spends.costlier_when.values()):
            problems.append(f"{spends.action} costs less with an argument that makes it cost more")
        if spends.in_words is not None and spends.credits_per_item is not None:
            problems.append(f"{spends.action} says its cost as a figure and in words")
    for launch in app.launches:
        if not launch.campaign:
            problems.append(f"{launch.action} launches without naming its campaign's argument")
        if launch.while_sending and launch.while_sending.action not in app.free:
            problems.append(
                f"{launch.action} reads its campaign's status with a read that isn't free"
            )
    balances = [app.balance, *(spends.balance for spends in app.credits)]
    reads = [read for read in balances if isinstance(read, BalanceRead)]
    if any(read.action not in app.free for read in reads):
        problems.append("a balance read that isn't a free read")
    for cap in app.caps:
        if cap.at_most < 1:
            problems.append(f"{cap.action} caps {cap.argument} at {cap.at_most}")
    return problems


def test_every_app_has_its_shelf_route_and_wire_provider() -> None:
    assert {app.id: _problems(app) for app in APPS} == {app.id: [] for app in APPS}


def test_the_connections_table_takes_a_connection_to_every_app() -> None:
    database = connect()

    made = [
        save_connection(
            database, provider=app.id, address="rep@acme.com", name="", scopes=(), now=1
        )
        for app in APPS
    ]

    assert [connection.provider for connection in made] == [app.id for app in APPS]
