"""Every connector this Atlas knows, in the order the Connectors page lists them: each native
connector as its entry has it (`atlas.native_connectors`) and each app of the apps table
(`atlas.apps`) after them on its shelf unless it is switched off, with, for a key connector, where
to find the key and the settings its drawer asks for; and the Connectors list (connector.list):
each with whether this server offers it and the user's connections under it, and for an app not
connected whose signed-in site the user had in front on their Mac on enough days lately, why it
is worth connecting (Glances, counted by code: once a user day, an hour after the last count once
more Glances were kept, and at once when a counted Glance is gone or the last count found none;
never on each look at the page)."""

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import cast, get_args

from pydantic import TypeAdapter

from atlas import apps
from atlas.api.connections import connection_view
from atlas.api.contracts.connections import ConnectionView, KeyProvider, Provider
from atlas.api.contracts.connectors import (
    ConnectorListResult,
    ConnectorSetting,
    ConnectorShelf,
    ConnectorView,
    ConnectsBy,
    KeyHelp,
    OwnAppTokenView,
    OwnAppView,
    SettingChoice,
)
from atlas.apps import App, AppSetting
from atlas.apps import KeyHelp as AppKeyHelp
from atlas.config import finance_switched_on, rep_timezone
from atlas.connector_lines import tile_line
from atlas.integrations.providers import Providers, own_app_manifest, scopes_asked
from atlas.native_connectors import (
    NATIVE_CONNECTORS,
    SHELVES,
    NativeConnector,
    Tile,
    in_page_order,
)
from atlas.store import glances
from atlas.store.connections import list_connections

# An app not connected says why it is worth connecting once the user had its signed-in site in
# front on this many different days of the last `WHY_WINDOW_DAYS`.
WHY_AT_LEAST_DAYS = 3
WHY_WINDOW_DAYS = 30
# Seconds after a count before Glances kept since are counted again: a month of a busy Mac's
# Glances takes a tenth of a second or more to count, and the page is looked at every second.
RECOUNT_AFTER = 3600.0


@dataclass(frozen=True)
class Connector:
    id: Provider | KeyProvider
    name: str
    shelf: ConnectorShelf
    connects_by: ConnectsBy
    reads: str
    may_draft: str | None
    key_help: KeyHelp | None = None
    # What its key drawer asks besides the key, kept as the connection's settings.
    settings: tuple[ConnectorSetting, ...] = ()
    # Whether only an admin may connect it, so the rep can send their admin an admin link.
    admin_invite: bool = False

    @property
    def what(self) -> str:
        """Its tile's one line, what it is for: "Only the pages you share" (`tile_line`)."""
        return tile_line(self.id)


def _key_help(key_help: AppKeyHelp | None) -> KeyHelp | None:
    return KeyHelp(words=key_help.words, link=key_help.link) if key_help else None


def _settings(settings: tuple[AppSetting, ...]) -> tuple[ConnectorSetting, ...]:
    return tuple(
        ConnectorSetting(
            id=setting.id,
            label=setting.label,
            help=setting.help,
            kind=setting.kind,
            choices=[SettingChoice(value=value, label=label) for value, label in setting.choices],
            asked=setting.asked,
            default=setting.default,
            secret=setting.secret,
        )
        for setting in settings
    )


def _native_connector(connector: NativeConnector, tile: Tile) -> Connector:
    """A native connector as its tile shows it, from its entry (`atlas.native_connectors`)."""
    return Connector(
        id=cast(Provider | KeyProvider, connector.id),
        name=tile.name or connector.name,
        shelf=tile.shelf,
        connects_by=connector.connects_by,
        reads=tile.reads,
        may_draft=tile.may_draft,
        key_help=_key_help(tile.key_help),
        settings=_settings(tile.settings),
        admin_invite=connector.admin_invite,
    )


# A new native connector is its entry in `atlas.native_connectors` and its provider in
# `atlas.integrations.providers`; an app of the apps table is its entry there alone.
_OWN: tuple[Connector, ...] = tuple(
    _native_connector(connector, connector.tile)
    for connector in NATIVE_CONNECTORS
    if connector.tile is not None
)


def _app_connector(app: App) -> Connector:
    """An app of the apps table as its tile shows it. Raises ValueError for one whose id the
    wire's list of providers it connects by (a key's, else a sign-in's) doesn't name."""
    takes_a_key = app.connects_by == "key"
    if app.id not in get_args((KeyProvider if takes_a_key else Provider).__value__):
        listed = "key providers" if takes_a_key else "sign-in providers"
        raise ValueError(f"the wire's {listed} don't name {app.id}")
    return Connector(
        id=cast(Provider | KeyProvider, app.id),
        name=app.name,
        shelf=app.shelf,
        connects_by="key" if app.connects_by == "key" else "sign_in",
        reads=app.reads,
        may_draft=app.may_change,
        key_help=_key_help(app.key_help),
        settings=_settings(app.settings),
    )


if get_args(ConnectorShelf.__value__) != SHELVES:
    raise ValueError("the wire's ConnectorShelf must name native_connectors.SHELVES, in order")


def connectors() -> tuple[Connector, ...]:
    """Every connector, shelf by shelf in the page's order, each app of the apps table as the
    table has it now, after Atlas's own on its shelf; an app switched off is none of them."""
    the_apps = (_app_connector(app) for app in apps.APPS if app.switched_off is None)
    return tuple(in_page_order((*_OWN, *the_apps), lambda connector: connector.shelf))


# Picks the tile's model by how it connects, refusing an id of another kind.
_CONNECTOR_VIEW: TypeAdapter[ConnectorView] = TypeAdapter(ConnectorView)


def connector_list(
    database: sqlite3.Connection, providers: Providers, *, now: float, own_app_return: str
) -> ConnectorListResult:
    """Every connector, offered here or not, but a finance one the profile switched off; where the
    user may register their own app, the steps, with `own_app_return` as its return address."""
    connections = [connection_view(connection) for connection in list_connections(database)]
    seen = app_days(database, now=now)
    listed: list[ConnectorView] = []
    for connector in connectors():
        if not finance_switched_on(connector.id):
            continue
        own = [each for each in connections if each.provider == connector.id]
        days = seen.get(connector.id, 0)
        listed.append(
            connector_view(
                connector,
                signs_in=providers.signs_in(connector.id),
                connections=own,
                why=_why(days) if not own and days >= WHY_AT_LEAST_DAYS else None,
                own_app=_own_app(providers, connector.id, own_app_return),
            )
        )
    return ConnectorListResult(connectors=listed)


def _own_app(
    providers: Providers, connector_id: str, return_address: str
) -> OwnAppView | OwnAppTokenView | None:
    steps = providers.own_app_steps(connector_id)
    if steps is None:
        return None
    if steps.token is not None:
        return OwnAppTokenView(
            kind="token",
            console=steps.console,
            steps=list(steps.steps),
            manifest=own_app_manifest(connector_id),
            token_name=steps.token.name,
            token_prefix=steps.token.prefix,
            built_in=providers.built_in(connector_id) is not None,
        )
    scopes, optional = scopes_asked(connector_id) if steps.lists_scopes else ((), ())
    own = providers.own_app(connector_id)
    return OwnAppView(
        console=steps.console,
        steps=list(steps.steps),
        return_address=return_address,
        scopes=list(scopes),
        optional_scopes=list(optional),
        client_id=own.client_id if own else None,
        built_in=providers.built_in(connector_id) is not None,
        kind="client",
    )


@dataclass(frozen=True)
class _Counted:
    day: str
    # The `seq` of the last Glance kept when counted (0 when none was), and how many times Glances
    # had been deleted then.
    last_kept: int
    deletes: int
    at: float
    days: Mapping[str, int]

    def stands(self, database: sqlite3.Connection, day: str, now: float) -> bool:
        """Whether the count still stands: the same day of the user's, no Glance deleted since,
        and none kept since, unless it counted some and `RECOUNT_AFTER` hasn't passed."""
        if self.day != day or glances.deletes() != self.deletes:
            return False
        if glances.last_kept(database) == self.last_kept:
            return True
        return self.last_kept > 0 and now - self.at < RECOUNT_AFTER


# The last count of each database's Glances, by its file.
_COUNTED: dict[str, _Counted] = {}


def app_days(database: sqlite3.Connection, *, now: float) -> Mapping[str, int]:
    """On how many days of the last `WHY_WINDOW_DAYS` the user had each app's signed-in site in
    front (`glances.app_days`), as last counted: counted again on a new day of the user's, at
    once when a Glance it counted is gone (a Forget, Forget everything) so a why never outlives
    its Glances, at once when Glances were kept after a count of none (a new or freshly seeded
    profile), and else once `RECOUNT_AFTER` has passed since the last count when Glances were
    kept since."""
    where = str(database.execute("PRAGMA database_list").fetchone()[2])
    day = datetime.fromtimestamp(now, rep_timezone() or UTC).date().isoformat()
    counted = _COUNTED.get(where)
    if counted is not None and counted.stands(database, day, now):
        return counted.days
    deletes, last_kept = glances.deletes(), glances.last_kept(database)
    days = glances.app_days(database, since=now - WHY_WINDOW_DAYS * 86_400)
    _COUNTED[where] = _Counted(day, last_kept, deletes, now, days)
    return days


def _why(days: int) -> str:
    """Said under the app's name on its tile, in two lines of a narrow tile at most."""
    return f"Open on {days} days in the past month."


def connector_view(
    connector: Connector,
    *,
    signs_in: bool,
    connections: list[ConnectionView],
    why: str | None = None,
    own_app: OwnAppView | OwnAppTokenView | None = None,
) -> ConnectorView:
    """`connector`'s tile, with the user's `connections` to it, on a server that can sign in to it
    or not (`signs_in`: its client ID and secret are in the key file, or the user saved their
    `own_app`). A sign-in connector is offered only where the server can sign in to it; a key
    connector always is, and so is one taking either (Stripe, Linear), as a key connector where the
    server can't sign in to it and offers no own app (Esoteria's Stripe App isn't in the key
    file). An admin link goes through
    Esoteria's app alone: the user's own app returns to their own computer."""
    connects_by: ConnectsBy = (
        "key"
        if connector.connects_by == "sign_in_or_key" and not signs_in and own_app is None
        else connector.connects_by
    )
    return _CONNECTOR_VIEW.validate_python(
        {
            "id": connector.id,
            "name": connector.name,
            "what": connector.what,
            "shelf": connector.shelf,
            "connects_by": connects_by,
            "key_help": connector.key_help,
            "settings": list(connector.settings),
            "offered": connector.connects_by != "sign_in" or signs_in,
            "reads": connector.reads,
            "may_draft": connector.may_draft,
            "admin_invite": connector.admin_invite and signs_in and own_app is None,
            "connections": connections,
            "why": why,
            **({"own_app": own_app} if own_app is not None else {}),
        }
    )


def find_connector(connector_id: str) -> Connector | None:
    return next((c for c in connectors() if c.id == connector_id), None)
