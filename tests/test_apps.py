"""The apps table: every entry sits on a shelf the Connectors page has, says where Atlas reaches it
and how the rep connects it (an app at the rep's own address asking that address before its
sign-in; an API app signing in somewhere, its catalogue loading, holding every action its sheet
names, and refusing record deletion while permitting explicit relationship removal; a key app
saying where to find it, testing it with a
free read, and asking the login a key travels with; a launch reading its campaign's status with a
free read), and is a provider on the wire, in the display names and in the connections table; the
table holds the more-apps spec's 29 apps and the vendor MCP spec's 13, those switched off the
more-apps spec's twelve and four of the 13, each saying why; the table's kinds are the wire's."""

from dataclasses import replace
from typing import get_args
from urllib.parse import urlsplit

from atlas.api.contracts.connections import KeyProvider, Provider
from atlas.api.contracts.connectors import ConnectorShelf
from atlas.api.contracts.connectors import SettingAsked as WireSettingAsked
from atlas.api.contracts.connectors import SettingKind as WireSettingKind
from atlas.apps import (
    APPS,
    ApiRoute,
    App,
    AppShelf,
    BalanceRead,
    Cap,
    CreditAction,
    LaunchAction,
    McpRoute,
    SettingAsked,
    SettingKind,
    app_named,
)
from atlas.integrations import api_apps
from atlas.store.connections import PROVIDER_NAMES, save_connection
from atlas.store.db import connect
from atlas.tools.app_rules import how_it_runs

_SIGN_INS = set(get_args(Provider.__value__))
_KEYS = set(get_args(KeyProvider.__value__))
# The spec's 29 apps, by the provider ids `.scratch/more-apps/research.md` lists.
_RESEARCHED = frozenset(
    {
        *("attio", "close", "folk", "streak", "dayai", "affinity", "activecampaign", "copper"),
        *("nutshell", "hunter", "prospeo", "rocketreach", "anymailfinder", "findymail", "lusha"),
        *("leadmagic", "dropcontact", "bouncer", "signalhire", "tomba", "icypeas", "fullenrich"),
        *("zerobounce", "theirstack", "storeleads", "explorium", "coresignal", "smartlead", "n8n"),
    }
)
# The 13 apps reached through their own MCP servers, by the provider ids
# `.scratch/vendor-mcp-apps/spec.md` lists.
_VENDOR_MCP = frozenset(
    {
        *("atlassian", "asana", "monday", "clickup", "todoist", "airtable", "calendly"),
        *("fireflies", "intercom", "dropbox", "gamma", "canva", "miro"),
    }
)
# The apps the spec switches off until each vendor permits apps like Atlas in writing
# (`.scratch/more-apps/spec.md`), by provider id. Switching one on takes it out of here, in the
# commit that changes its entry to name the permission and its date
# (`docs/guides/api/connections.md`, Switched-off apps).
_SWITCHED_OFF = frozenset(
    {
        *("activecampaign", "smartlead", "lusha", "zerobounce", "dropcontact"),
        *("affinity", "dayai", "leadmagic", "explorium", "bouncer", "fullenrich"),
        # Until Fireflies consents in writing and Intercom lets Atlas's sign-in address in
        # (`.scratch/vendor-mcp-apps/research/`).
        *("fireflies", "intercom"),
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
    """What the entry lacks, in words; empty when it has everything this table asks."""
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
    """What an app taking a key lacks, in words: where to find the key, a free read to test it
    with, the login a key travels with asked beside it; or, for any other app, a key test."""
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
    """What the entry's MCP route gets wrong, in words: an app at an address of its own without
    an https one; an app at the rep's own address naming a whole address rather than the path
    after the rep's, or not asking that address, as text, before its sign-in, alone."""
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
    """What the entry's API route gets wrong, in words: no https base among its hosts, a sign-in
    with nowhere to sign in, no catalogue, an action its sheet names that its catalogue lacks, a
    delete that could run, a free read its catalogue says changes something."""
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
    """Every action the entry names: its sheet's, its balance reads, its key's test and its
    who-is-signed-in read."""
    named = {*app.never, *app.free, *app.changes, *(cap.action for cap in app.caps)}
    named |= {spends.action for spends in app.credits}
    named |= {spends.balance.action for spends in app.credits if spends.balance is not None}
    named |= {launch.action for launch in app.launches}
    named |= {launch.while_sending.action for launch in app.launches if launch.while_sending}
    named |= {app.balance.action} if isinstance(app.balance, BalanceRead) else set()
    named |= {app.key_check.action} if app.key_check else set()
    return named | ({app.who_signed_in.action} if app.who_signed_in else set())


def _sheet_problems(app: App) -> list[str]:
    """What the entry's sheet gets wrong, in words: an action listed as two kinds, a cost that
    can't be or is said two ways, a cost by what each item asks for that names no items, a launch
    that doesn't say which argument names its campaign, a balance read that isn't free, a cap that
    holds a search to nothing."""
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


def test_the_table_holds_researched_mcp_and_api_apps_once_each() -> None:
    api_batch = {
        "firecrawl",
        "mailgun",
        "zoho_crm",
        "zoho_desk",
        "exa",
        "apify",
        "bright_data",
        "agentmail",
        "twilio",
        "whatsapp_business",
        "dataverse",
        "glean",
        "zoho_books",
    }
    assert {app.id for app in APPS} == _RESEARCHED | _VENDOR_MCP | api_batch
    assert len(APPS) == len(_RESEARCHED) + len(_VENDOR_MCP) + len(api_batch) == 55


def test_every_app_has_its_shelf_route_and_wire_provider() -> None:
    assert {app.id: _problems(app) for app in APPS} == {app.id: [] for app in APPS}


def test_an_entry_missing_its_shelf_route_or_wire_provider_is_found_out() -> None:
    hunter = app_named("hunter")
    assert hunter is not None

    broken = replace(
        hunter,
        # An app old Atlas listed that this one doesn't.
        id="snov",
        shelf="pipeline",
        route=McpRoute("http://mcp.snov.io/mcp"),
    )

    assert _problems(broken) == [
        "no shelf",
        "no https address for its MCP server",
        "not on the wire's provider list for how it connects",
        "not in the display names",
    ]


def test_an_app_at_the_reps_own_address_without_its_address_asked_is_found_out() -> None:
    n8n, hunter = app_named("n8n"), app_named("hunter")
    assert n8n is not None and hunter is not None
    address = n8n.settings[0]

    whole = replace(n8n, route=McpRoute("https://acme.app.n8n.cloud/mcp-server/http"))
    unasked = replace(n8n, settings=())
    asked_twice = replace(n8n, settings=(address, replace(address, id="workspace")))
    asked_of_hunter = replace(hunter, settings=(address,))

    assert _problems(whole) == ["a whole address for an MCP server at the rep's own address"]
    assert _problems(unasked) == ["not asking the rep's own address, as text, before the sign-in"]
    assert _problems(asked_twice) == [
        "not asking the rep's own address, as text, before the sign-in"
    ]
    assert _problems(asked_of_hunter) == ["a setting asked before a sign-in at no address"]


def test_a_sheet_wrong_about_credits_changes_or_launches_is_found_out() -> None:
    hunter = app_named("hunter")
    assert hunter is not None
    finder = CreditAction("Email-Finder", -1, items_per_charge=0)

    broken = replace(hunter, credits=(finder,), free=(*hunter.free, "Email-Finder"))
    changes_twice = replace(hunter, changes=(*hunter.changes, "List-Leads", "Start-Sequence"))
    unnamed = replace(hunter, launches=(LaunchAction("Start-Sequence", campaign=""),))

    assert _problems(broken) == [
        "Email-Finder is listed as more than one kind",
        "Email-Finder has a cost that can't be",
    ]
    assert _problems(changes_twice) == [
        "List-Leads is listed as more than one kind",
        "Start-Sequence is listed as more than one kind",
    ]
    assert _problems(unnamed) == ["Start-Sequence launches without naming its campaign's argument"]
    assert _problems(replace(hunter, credits=())) == ["a finder without its credit actions"]
    assert _problems(replace(hunter, free=())) == ["a balance read that isn't a free read"]


def test_a_launch_reading_its_campaigns_status_with_a_read_that_isnt_free_is_found_out() -> None:
    smartlead = app_named("smartlead")
    assert smartlead is not None

    unread = replace(smartlead, free=tuple(a for a in smartlead.free if a != "getCampaign"))

    assert _problems(unread) == [
        f"{action} reads its campaign's status with a read that isn't free"
        for action in (
            "addLeadsToCampaign",
            "resumeLead",
            "resumePausedLead",
            "pushLeadToSubsequence",
        )
    ]


def test_a_cost_said_two_ways_a_cheaper_costlier_one_or_a_cap_that_cant_be_is_found_out() -> None:
    prospeo = app_named("prospeo")
    assert prospeo is not None
    finder = CreditAction("enrich_person", 1, costlier_when={"enrich_mobile": 0.5})
    twice = CreditAction("search_person", 1, in_words="a credit a page")

    broken = replace(
        prospeo,
        credits=(finder, twice),
        caps=(Cap("search_person", "page_size", 0),),
    )

    assert _problems(broken) == [
        "enrich_person costs less with an argument that makes it cost more",
        "search_person says its cost as a figure and in words",
        "search_person caps page_size at 0",
    ]


def test_a_cost_by_what_each_item_asks_for_without_its_items_or_with_one_that_cant_be() -> None:
    fullenrich = app_named("fullenrich")
    assert fullenrich is not None
    enrich = next(s for s in fullenrich.credits if s.action == "postContactBulkEnrich")
    assert enrich.asked_for is not None
    negative = replace(enrich.asked_for, credits={"contact.phones": -10})

    itemless = replace(fullenrich, credits=(replace(enrich, items=None),))
    impossible = replace(fullenrich, credits=(replace(enrich, asked_for=negative),))

    assert _problems(itemless) == [
        "postContactBulkEnrich prices what each item asks for without naming its items"
    ]
    assert _problems(impossible) == ["postContactBulkEnrich has a cost that can't be"]


def test_an_api_app_whose_catalogue_lacks_an_action_or_could_delete_is_found_out() -> None:
    copper, tomba = app_named("copper"), app_named("tomba")
    assert copper is not None and tomba is not None
    assert isinstance(copper.route, ApiRoute)

    unknown = replace(copper, free=(*copper.free, "getEverything"))
    deleting = replace(copper, never=tuple(a for a in copper.never if a != "deletePerson"))
    writing = replace(tomba, free=(*tomba.free, "postLeads"), changes=())
    nowhere = replace(copper, route=replace(copper.route, sign_in=None))
    # An app old Atlas listed that this one doesn't.
    uncatalogued = replace(copper, id="snov")

    assert _problems(unknown) == ["getEverything isn't in its catalogue"]
    # Its name says it deletes, so it is never offered even off the never-list.
    assert _problems(deleting) == []
    explicitly_listed = replace(deleting, changes=("deletePerson",))
    assert how_it_runs(explicitly_listed, "deletePerson") == "never"
    assert _problems(explicitly_listed) == []
    assert _problems(writing) == ["postLeads is a free read its catalogue says changes something"]
    assert _problems(nowhere) == ["a sign-in with nowhere to sign in"]
    assert "no catalogue" in _problems(uncatalogued)


def test_a_key_app_without_its_key_help_free_key_test_or_login_is_found_out() -> None:
    nutshell, copper = app_named("nutshell"), app_named("copper")
    assert nutshell is not None and copper is not None and nutshell.key_check is not None
    paid_check = replace(nutshell.key_check, action="updateLead")

    unhelped = replace(nutshell, key_help=None, key_check=None)
    paid = replace(nutshell, key_check=paid_check)
    unasked = replace(nutshell, settings=())

    assert _problems(unhelped) == [
        "a key without where to find it",
        "a key with no free read to test it",
    ]
    assert _problems(paid) == ["a key with no free read to test it"]
    assert _problems(unasked) == ["a key travelling with a login it doesn't ask beside it"]
    assert _problems(replace(copper, key_check=nutshell.key_check)) == [
        "getListOfPipelines isn't in its catalogue",
        "a key test for an app that takes no key",
    ]


def test_an_entry_switched_off_without_saying_why_is_found_out() -> None:
    hunter = app_named("hunter")
    assert hunter is not None

    assert _problems(replace(hunter, switched_off=" ")) == ["switched off without saying why"]


def test_the_apps_switched_off_are_the_more_apps_eleven_and_two_vendor_mcp_apps() -> None:
    assert {app.id for app in APPS if app.switched_off is not None} == _SWITCHED_OFF


def test_the_connections_table_takes_a_connection_to_every_app() -> None:
    database = connect()

    made = [
        save_connection(
            database, provider=app.id, address="rep@acme.com", name="", scopes=(), now=1
        )
        for app in APPS
    ]

    assert [connection.provider for connection in made] == [app.id for app in APPS]


def test_the_tables_shelves_and_settings_are_kinds_the_wire_has() -> None:
    assert set(get_args(AppShelf.__value__)) <= set(get_args(ConnectorShelf.__value__))
    assert get_args(SettingKind.__value__) == get_args(WireSettingKind.__value__)
    assert get_args(SettingAsked.__value__) == get_args(WireSettingAsked.__value__)
