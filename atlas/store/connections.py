"""Connections: linked Google and Microsoft accounts, Slack and Notion workspaces, Linear and
Figma accounts, CRMs, the Apollo, Instantly and Clay accounts a campaign uses, the public research
sources (ScrapeCreators, YouTube, X, Xquik, Reddit), the rep's accounts in the apps of the apps
table, and the rep's finance apps, each with its settings (answers the rep gave when connecting it)
and a notice from its last connect. Tokens and keys live elsewhere. One connection is Atlas's own,
not the rep's: the Profile's Atlas-supplied Instantly workspace in Esoteria's account
(`atlas_supplied`), which the operator sets; `list_connections` never lists it, so nothing the rep
sees or uses reaches it, and a rep's own Instantly connection stays apart from it.

Functions take the profile's database as `database`, as `ToolContext` names it, since a
connection here always means one of the rep's accounts.
"""

import json
import sqlite3
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import cast

from atlas.apps import APPS
from atlas.crm_account import CrmAccount
from atlas.native_connectors import NATIVE_CONNECTORS
from atlas.store.db import transaction
from atlas.store.lifecycles import CONNECTIONS, ConnectionState
from atlas.workspace import Workspace


@dataclass(frozen=True)
class Connection:
    id: str
    provider: str
    # Lowercase. Workspace email for Slack/Notion; the rep’s email for a CRM.
    address: str
    name: str
    # The scopes the account granted.
    scopes: tuple[str, ...]
    state: ConnectionState
    # Why it needs reconnecting, in the rep's words.
    problem: str | None
    connected_at: float
    # The Slack or Notion workspace; None for any other provider.
    workspace: Workspace | None = None
    # A CRM's account and the rep's user there, or QuickBooks' company or Xero's organisation and
    # who signed in; None for any other provider.
    crm: CrmAccount | None = None
    # Answers the rep gave when connecting it, by setting id (Instantly's `crm_recording`).
    settings: dict[str, str] = field(default_factory=dict[str, str])
    # What the rep should know of it while it works, from its last connect (Clay's research
    # function Atlas couldn't find); None when nothing.
    notice: str | None = None
    # Stable provider identity used for quota/admission, independent of editable settings.
    account_key: str = ""
    # Who signed in to make it through an admin link, as the provider reports them
    # (finance@acme.com); None when the rep made it.
    connected_by: str | None = None
    # Atlas's own connection, not the rep's (the Atlas-supplied Instantly workspace).
    atlas_supplied: bool = False

    @property
    def described(self) -> str:
        """The address with its Slack/Notion workspace or CRM account
        ("maya@northwind.io in HubSpot (northwind.io)"); for an account with no address
        (Instantly's workspace), its name at the provider; for one with neither (an app that
        doesn't say who signed in), the user's account there ("Your Streak account"); a custom
        connection, by the name the user gave it ("Company CRM")."""
        if self.workspace:
            return f"{self.address or self.name} in {self.workspace.name}"
        if self.crm:
            return f"{self.address} in {PROVIDER_NAMES[self.provider]} ({self.crm.name})"
        provider = self.app_name
        if self.custom:
            return provider
        if not self.address:
            return f"{self.name} in {provider}" if self.name else f"Your {provider} account"
        return self.address

    @property
    def app_name(self) -> str:
        """The app as the user knows it: a custom connection by the name they gave it on Connectors
        ("Company CRM"), any other by its provider's ("Google")."""
        if self.custom and self.name:
            return self.name
        return PROVIDER_NAMES.get(self.provider, self.provider)

    @property
    def custom(self) -> bool:
        """A custom connection: an MCP server the user added and named on Connectors."""
        return self.provider == "custom_mcp"

    @property
    def workspace_name(self) -> str:
        """The provider workspace's name; the address for any other connection."""
        return self.workspace.name if self.workspace else self.address

    @property
    def workspace_address(self) -> str:
        """The provider workspace's address (acme.slack.com, lowercase as Slack's sign-in gave it);
        empty for any other connection."""
        return self.workspace.address if self.workspace else ""

    @property
    def in_logs(self) -> str:
        """The connection as logs name it: its provider, workspace id for Slack/Notion, and in a CRM
        its account's id; never its address or a token."""
        where = f" in workspace {self.workspace.id}" if self.workspace else ""
        where += f" in account {self.crm.id}" if self.crm else ""
        return f"a {self.provider} connection{where}"


# Each provider a connection can be with, by the name the user knows it by: the native
# connectors' (`atlas.native_connectors`), then the apps table's; the connections table's provider
# check names every one (`tests/store/test_connections.py` reads it).
PROVIDER_NAMES = {
    **{connector.id: connector.name for connector in NATIVE_CONNECTORS},
    **{app.id: app.name for app in APPS},
}

_COLUMNS = (
    "id, provider, address, name, scopes, state, problem, connected_at, "
    "workspace_id, workspace_name, workspace_address, crm_account_id, "
    "crm_account_name, crm_account_address, crm_user, settings, notice, "
    "account_key, connected_by, atlas_supplied"
)


def save_connection(
    database: sqlite3.Connection,
    *,
    provider: str,
    address: str,
    name: str,
    scopes: tuple[str, ...],
    now: float,
    key: str | None = None,
    workspace: Workspace | None = None,
    crm: CrmAccount | None = None,
    notice: str | None = None,
    connected_by: str | None = None,
    atlas_supplied: bool = False,
) -> Connection:
    """Connect the account, or update it when it is already connected: one row per provider and
    account `key` (the address unless given; workspace and member for Slack or Notion; account
    and user for a CRM; in Apollo, the team and user; in Instantly, the workspace; in Clay, the
    workspace and user; in an app of the apps table, the fields its entry names, or empty for one
    that doesn't say who signed in, so it has one, the rep's own address first for an app at it,
    so it has one at each). A connection saved again is connected, whatever was wrong with it
    before, keeps its settings and takes this connect's `notice` and `connected_by` (an admin who
    signed in through an admin link; None when the rep connected it). An `atlas_supplied` one is
    Atlas's own, kept apart from the rep's by its `key`."""
    account_key = key if key is not None else address.lower()
    where = (workspace.id, workspace.name, workspace.address) if workspace else (None, None, None)
    crm_columns = (crm.id, crm.name, crm.address, crm.user) if crm else (None, None, None, None)
    with transaction(database):
        database.execute(
            "INSERT INTO connections (id, provider, address, account_key, name, scopes,"
            " connected_at, workspace_id, workspace_name, workspace_address, crm_account_id,"
            " crm_account_name, crm_account_address, crm_user, notice, connected_by,"
            " atlas_supplied) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (provider, account_key) DO UPDATE SET address = excluded.address,"
            " name = excluded.name, scopes = excluded.scopes, state = 'connected',"
            " problem = NULL, connected_at = excluded.connected_at,"
            " workspace_name = excluded.workspace_name,"
            " workspace_address = excluded.workspace_address,"
            " crm_account_name = excluded.crm_account_name,"
            " crm_account_address = excluded.crm_account_address, notice = excluded.notice,"
            " connected_by = excluded.connected_by",
            (
                uuid.uuid4().hex,
                provider,
                address.lower(),
                account_key,
                name,
                " ".join(scopes),
                now,
                *where,
                *crm_columns,
                notice,
                connected_by.lower() if connected_by else None,
                int(atlas_supplied),
            ),
        )
        row = database.execute(
            f"SELECT {_COLUMNS} FROM connections WHERE provider = ? AND account_key = ?",
            (provider, account_key),
        ).fetchone()
    return _connection(row)


def list_connections(database: sqlite3.Connection) -> list[Connection]:
    """Every connection of the rep's, in the order they first made them; the first is their
    default. Never an Atlas-supplied one."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM connections WHERE atlas_supplied = 0 ORDER BY rowid"
    ).fetchall()
    return [_connection(row) for row in rows]


def all_connected(database: sqlite3.Connection, provider: str) -> bool:
    """True when the rep has an account of `provider` and none of them needs reconnecting."""
    states = {each.state for each in list_connections(database) if each.provider == provider}
    return states == {"connected"}


def apps_named(provider: str, accounts: Iterable[Connection]) -> str:
    """`provider`'s app as the user knows it, among `accounts`: a custom connection by the names
    the user gave those of them ("Company CRM", "Company CRM and Acme ERP"), else, as for every
    other provider, by its provider's name ("Google", "Custom MCP")."""
    names = list(
        dict.fromkeys(
            each.app_name for each in accounts if each.provider == provider and each.custom
        )
    )
    if not names:
        return PROVIDER_NAMES.get(provider, provider)
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def lost_apps(database: sqlite3.Connection, provider: str) -> str:
    """`provider`'s app as Atlas asks the user to reconnect it: a custom connection by the names
    of those that need reconnecting (`apps_named`)."""
    lost = [each for each in list_connections(database) if each.state == "needs_reconnect"]
    return apps_named(provider, lost)


def atlas_supplied(database: sqlite3.Connection, provider: str) -> Connection | None:
    """The Profile's Atlas-supplied connection with `provider` ("instantly"), or None."""
    row = database.execute(
        f"SELECT {_COLUMNS} FROM connections WHERE atlas_supplied = 1 AND provider = ?"
        " ORDER BY rowid DESC LIMIT 1",
        (provider,),
    ).fetchone()
    return None if row is None else _connection(row)


def find_connection(database: sqlite3.Connection, connection_id: str) -> Connection | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM connections WHERE id = ?", (connection_id,)
    ).fetchone()
    return None if row is None else _connection(row)


def mark_needs_reconnect(
    database: sqlite3.Connection, seen: Connection | None, problem: str
) -> bool:
    """The provider no longer accepts the sign-in of `seen`, the connection as the call it refused
    read it; `problem` says so for the user. False, changing nothing, when the account was
    connected again since or removed (or `seen` is None, gone already): the refusal was of the
    sign-in that connect replaced. Connecting the account again clears it."""
    if seen is None:
        return False
    with transaction(database):
        return CONNECTIONS.move(
            database,
            seen.id,
            "needs_reconnect",
            sets={"problem": problem},
            where="connected_at=?",
            args=(seen.connected_at,),
        )


def save_settings(
    database: sqlite3.Connection, connection_id: str, settings: dict[str, str]
) -> Connection | None:
    """Merge `settings` into the connection's own, by setting id; None when it isn't there."""
    with transaction(database):
        connection = find_connection(database, connection_id)
        if connection is None:
            return None
        merged = {**connection.settings, **settings}
        database.execute(
            "UPDATE connections SET settings = ? WHERE id = ?",
            (json.dumps(merged, sort_keys=True), connection_id),
        )
    return find_connection(database, connection_id)


def delete_connection(database: sqlite3.Connection, connection_id: str) -> None:
    with transaction(database):
        database.execute("DELETE FROM connections WHERE id = ?", (connection_id,))


type _Row = tuple[
    str,
    str,
    str,
    str,
    str,
    str,
    str | None,
    float,
    str | None,
    str | None,
    str | None,
    str | None,
    str | None,
    str | None,
    str | None,
    str,
    str | None,
    str,
    str | None,
    int,
]


def _connection(row: _Row) -> Connection:
    id_, provider, address, name, scopes, state, problem, connected_at = row[:8]
    workspace_id, workspace_name, workspace_address = row[8:11]
    crm_id, crm_name, crm_address, crm_user, settings, notice, account_key, connected_by = row[
        11:19
    ]
    return Connection(
        id=id_,
        provider=provider,
        address=address,
        name=name,
        scopes=tuple(scopes.split()),
        state=cast(ConnectionState, state),
        problem=problem,
        connected_at=connected_at,
        workspace=Workspace(workspace_id, workspace_name or "", workspace_address or "")
        if workspace_id is not None
        else None,
        crm=CrmAccount(crm_id, crm_name or "", crm_address or "", crm_user or "")
        if crm_id is not None
        else None,
        settings=cast(dict[str, str], json.loads(settings)),
        notice=notice,
        account_key=account_key,
        connected_by=connected_by,
        atlas_supplied=bool(row[19]),
    )


def set_notice(database: sqlite3.Connection, connection_id: str, notice: str | None) -> None:
    with transaction(database):
        database.execute("UPDATE connections SET notice=? WHERE id=?", (notice, connection_id))
