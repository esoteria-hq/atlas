"""Connections: linked Google and Microsoft accounts, Slack and Notion workspaces, CRMs and the
user's other apps, each with its settings and a notice from its last connect."""

import json
import sqlite3
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal, cast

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
    # Lowercase. Workspace email for Slack/Notion; the user's email for a CRM.
    address: str
    name: str
    scopes: tuple[str, ...]
    state: ConnectionState
    problem: str | None
    connected_at: float
    # The Slack or Notion workspace; None for any other provider.
    workspace: Workspace | None = None
    # A CRM's account, or QuickBooks' company or Xero's organisation; None for other providers.
    crm: CrmAccount | None = None
    settings: dict[str, str] = field(default_factory=dict[str, str])
    notice: str | None = None
    # Stable provider identity used for quota/admission, independent of editable settings.
    account_key: str = ""
    # Who signed in through an admin link, as the provider reports them; None when the user did.
    connected_by: str | None = None
    # Structured OAuth sign-out reason (`SignOutReason`) when `state == "needs_reconnect"`.
    sign_out_reason: str | None = None
    signed_out_at: float | None = None
    last_revoked_at: float | None = None
    repeat_explained_at: float | None = None
    blocked_scopes: tuple[str, ...] = ()

    @property
    def described(self) -> str:
        """The address with its Slack/Notion workspace or CRM account ("maya@northwind.io in
        HubSpot (northwind.io)"); with no address, its name at the provider, else the user's
        account there; a custom connection by the name the user gave it."""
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
        return self.provider == "custom_mcp"

    @property
    def workspace_name(self) -> str:
        """The provider workspace's name; the address for any other connection."""
        return self.workspace.name if self.workspace else self.address

    @property
    def member_id(self) -> str:
        """The provider member id inside `account_key`, stripping any leading `<workspace_id>:`."""
        key = self.account_key.strip()
        if self.workspace is not None:
            prefix = f"{self.workspace.id}:"
            if key.startswith(prefix):
                return key.removeprefix(prefix).strip()
        if ":" in key:
            return key.rsplit(":", 1)[1].strip()
        return key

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


PROVIDER_NAMES = {
    **{connector.id: connector.name for connector in NATIVE_CONNECTORS},
    **{app.id: app.name for app in APPS},
}

_COLUMNS = (
    "id, provider, address, name, scopes, state, problem, connected_at, "
    "workspace_id, workspace_name, workspace_address, crm_account_id, "
    "crm_account_name, crm_account_address, crm_user, settings, notice, "
    "account_key, connected_by, sign_out_reason, signed_out_at, "
    "last_revoked_at, repeat_explained_at, blocked_scopes"
)

_REPEAT_REVOCATION_WINDOW = 7 * 86400.0
_REPEAT_EXPLAIN_COOLDOWN = 86400.0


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
    blocked_scopes: tuple[str, ...] = (),
) -> Connection:
    """Connect the account, or update it when it is already connected: one row per provider and
    account `key` (the address unless given). A connection saved again is connected, keeps its
    settings and revocation history, clears `problem`/`sign_out_reason`, and takes this connect's
    `notice`, `connected_by`, and `blocked_scopes`."""
    account_key = key if key is not None else address.lower()
    where = (workspace.id, workspace.name, workspace.address) if workspace else (None, None, None)
    crm_columns = (crm.id, crm.name, crm.address, crm.user) if crm else (None, None, None, None)
    blocked = " ".join(dict.fromkeys(scope for scope in blocked_scopes if scope))
    with transaction(database):
        database.execute(
            "INSERT INTO connections (id, provider, address, account_key, name, scopes,"
            " connected_at, workspace_id, workspace_name, workspace_address, crm_account_id,"
            " crm_account_name, crm_account_address, crm_user, notice, connected_by,"
            " blocked_scopes)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (provider, account_key) DO UPDATE SET address = excluded.address,"
            " name = excluded.name, scopes = excluded.scopes, state = 'connected',"
            " problem = NULL, sign_out_reason = NULL, signed_out_at = NULL,"
            " connected_at = excluded.connected_at,"
            " workspace_name = excluded.workspace_name,"
            " workspace_address = excluded.workspace_address,"
            " crm_account_name = excluded.crm_account_name,"
            " crm_account_address = excluded.crm_account_address, notice = excluded.notice,"
            " connected_by = excluded.connected_by, blocked_scopes = excluded.blocked_scopes",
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
                blocked,
            ),
        )
        row = database.execute(
            f"SELECT {_COLUMNS} FROM connections WHERE provider = ? AND account_key = ?",
            (provider, account_key),
        ).fetchone()
    return _connection(row)


def list_connections(database: sqlite3.Connection) -> list[Connection]:
    """Every connection of the user's, in the order they first made them; the first is their
    default."""
    rows = database.execute(f"SELECT {_COLUMNS} FROM connections ORDER BY rowid").fetchall()
    return [_connection(row) for row in rows]


def all_connected(database: sqlite3.Connection, provider: str) -> bool:
    """True when the user has an account of `provider` and none of them needs reconnecting."""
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


def find_connection(database: sqlite3.Connection, connection_id: str) -> Connection | None:
    try:
        row = database.execute(
            f"SELECT {_COLUMNS} FROM connections WHERE id = ?", (connection_id,)
        ).fetchone()
    except sqlite3.OperationalError:
        base_columns = ", ".join(_COLUMNS.split(", ")[:19])
        base = database.execute(
            f"SELECT {base_columns} FROM connections WHERE id = ?", (connection_id,)
        ).fetchone()
        row = None if base is None else (*base, None, None, None, None, "")
    return None if row is None else _connection(row)


def mark_needs_reconnect(
    database: sqlite3.Connection,
    seen: Connection | None,
    problem: str,
    *,
    reason: str | None = None,
    now: float | None = None,
) -> bool:
    """The provider no longer accepts the sign-in of `seen`, the connection as the refused call
    read it. False, changing nothing, when the account was connected again since or removed, or
    `seen` is None. Connecting the account again clears it."""
    if seen is None:
        return False
    sets: dict[str, object] = {"problem": problem}
    if reason is not None:
        sets["sign_out_reason"] = reason
    if now is not None and seen.signed_out_at is None:
        sets["signed_out_at"] = now
    if seen.state == "connected" and reason == "revoked" and now is not None:
        if (
            seen.provider == "google"
            and _is_repeat_revocation(seen, now)
            and (
                seen.repeat_explained_at is None
                or now - seen.repeat_explained_at >= _REPEAT_EXPLAIN_COOLDOWN
            )
        ):
            sets["repeat_explained_at"] = now
        sets["last_revoked_at"] = now
    with transaction(database):
        return CONNECTIONS.move(
            database,
            seen.id,
            "needs_reconnect",
            sets=sets,
            where="connected_at=?",
            args=(seen.connected_at,),
        )


def _is_repeat_revocation(seen: Connection, now: float) -> bool:
    return seen.last_revoked_at is not None and (
        now - seen.last_revoked_at <= _REPEAT_REVOCATION_WINDOW
        or now - seen.connected_at <= _REPEAT_REVOCATION_WINDOW
    )


def repeat_google_revocation_mode(connection: Connection) -> Literal["none", "full", "short"]:
    """Whether a signed-out Google connection is a recent repeat revocation, and whether it is due
    for the once-per-day full explanation or the same-day short reminder."""
    if (
        connection.provider != "google"
        or connection.state != "needs_reconnect"
        or connection.sign_out_reason != "revoked"
        or connection.signed_out_at is None
        or connection.repeat_explained_at is None
    ):
        return "none"
    if connection.signed_out_at == connection.repeat_explained_at:
        return "full"
    elapsed = connection.signed_out_at - connection.repeat_explained_at
    if 0 < elapsed < _REPEAT_EXPLAIN_COOLDOWN:
        return "short"
    return "none"


def record_blocked_scopes(
    database: sqlite3.Connection, connection_id: str, scopes: Iterable[str]
) -> Connection | None:
    """Remember ungranted or 403-blocked scopes on `connection_id` until a reconnect grants them."""
    incoming = [scope for scope in scopes if scope]
    if not incoming:
        return find_connection(database, connection_id)
    with transaction(database):
        connection = find_connection(database, connection_id)
        if connection is None:
            return None
        merged = tuple(dict.fromkeys((*connection.blocked_scopes, *incoming)))
        database.execute(
            "UPDATE connections SET blocked_scopes = ? WHERE id = ?",
            (" ".join(merged), connection_id),
        )
    return find_connection(database, connection_id)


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
    str | None,
    float | None,
    float | None,
    float | None,
    str,
]


def _connection(row: _Row) -> Connection:
    id_, provider, address, name, scopes, state, problem, connected_at = row[:8]
    workspace_id, workspace_name, workspace_address = row[8:11]
    crm_id, crm_name, crm_address, crm_user, settings, notice, account_key, connected_by = row[
        11:19
    ]
    sign_out_reason, signed_out_at, last_revoked_at, repeat_explained_at, blocked_scopes = row[
        19:24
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
        sign_out_reason=sign_out_reason,
        signed_out_at=signed_out_at,
        last_revoked_at=last_revoked_at,
        repeat_explained_at=repeat_explained_at,
        blocked_scopes=tuple(blocked_scopes.split()),
    )


def set_notice(database: sqlite3.Connection, connection_id: str, notice: str | None) -> None:
    with transaction(database):
        database.execute("UPDATE connections SET notice=? WHERE id=?", (notice, connection_id))
