"""Each connected account's actions' permission levels, as the user
sets them on the account's Connectors page: a toggle, a level (Always allow, Auto-review, Needs
approval) and, on an action that makes drafts, Drafts off. An action the user never changed is
on, on Auto-review, with its drafts on. Off is the toggle: the level the row had stays kept while
it is off, so switching it back on restores it, and `effective` reads the two as one level.

A custom or hosted MCP tool's toggle is its `enabled` flag in `custom_mcp.tools`, read and written
through here, because a changed tool contract switches that flag off (`custom_mcp.refresh`); its
level and drafts live in this table like every other action's. Only the user's own click writes
here; no tool may call the writers."""

import sqlite3
from dataclasses import dataclass
from typing import Literal, cast
from urllib.parse import urlsplit, urlunsplit

from atlas.connector_action_words import own_action
from atlas.store import custom_mcp
from atlas.store.connections import find_connection, list_connections
from atlas.store.db import transaction

type Level = Literal["always_allow", "auto_review", "needs_approval"]
type PermissionLevel = Level | Literal["off"]


@dataclass(frozen=True)
class ActionPermission:
    enabled: bool = True
    level: Level = "auto_review"
    drafts_off: bool = False

    @property
    def effective(self) -> PermissionLevel:
        return self.level if self.enabled else "off"


class AccountGone(ValueError):
    """A level or Drafts off chosen for an account that isn't connected any more."""


def account_gone(account: str) -> str:
    return (
        f"{account} isn't connected any more, so Atlas can't keep this choice for it. Connect it "
        "again on the Connectors page, then choose again."
    )


def check_connected(database: sqlite3.Connection, connection_id: str, account: str) -> None:
    """Raises AccountGone, naming `account`, when the connection is gone."""
    if find_connection(database, connection_id) is None:
        raise AccountGone(account_gone(account))


def permission(database: sqlite3.Connection, connection_id: str, action: str) -> ActionPermission:
    """The action's permission in that account: as the user last set it, else the default."""
    kept = permissions(database, connection_id)
    return (
        kept.get(action)
        or kept.get(own_action(action))
        or _default(database, connection_id, action)
    )


def permissions(database: sqlite3.Connection, connection_id: str) -> dict[str, ActionPermission]:
    """Every action of the account the user changed, by action id; for a custom MCP connection,
    every tool its server listed too, with its selection as the toggle."""
    rows = database.execute(
        "SELECT action, enabled, level, drafts_off FROM permission_levels"
        " WHERE connection_id = ? ORDER BY changed_at, rowid",
        (connection_id,),
    ).fetchall()
    selection = _mcp_selection(database, connection_id)
    kept = {
        (action if selection is not None else own_action(action)): ActionPermission(
            bool(enabled), cast(Level, level), bool(drafts_off)
        )
        for action, enabled, level, drafts_off in rows
    }
    if selection is None:
        return kept
    every: dict[str, ActionPermission] = {}
    for name, enabled in selection.items():
        set_here = kept.get(name, ActionPermission())
        every[name] = ActionPermission(enabled, set_here.level, set_here.drafts_off)
    return every


def drafts_off(database: sqlite3.Connection, connection_id: str, action: str) -> bool:
    """Whether the user turned the action's drafts off in that account; False for one never
    changed."""
    return permission(database, connection_id, action).drafts_off


def drafts_off_everywhere(database: sqlite3.Connection) -> list[tuple[str, str]]:
    """Each account and action whose drafts the user turned off, as (connection id, action),
    in the order they did."""
    on = {
        (str(connection_id), own_action(str(action))): bool(off)
        for connection_id, action, off in database.execute(
            "SELECT connection_id, action, drafts_off FROM permission_levels"
            " ORDER BY changed_at, rowid"
        )
    }
    return [each for each, off in on.items() if off]


def sibling_connection_ids(database: sqlite3.Connection, connection_id: str) -> list[str]:
    """Other connected accounts of the same service: same provider for native/app connections, or
    same preset, normalized HTTP URL, or stdio command for custom MCP connections."""
    connection = find_connection(database, connection_id)
    if connection is None:
        return []
    if connection.provider != "custom_mcp":
        return [
            other.id
            for other in list_connections(database)
            if other.id != connection_id
            and other.provider == connection.provider
            and other.state == "connected"
        ]
    saved = _saved_mcp(database, connection_id)
    if saved is None:
        return []
    url = _normalize_url(saved.url) if saved.transport == "http" else ""
    command = saved.command.strip() if saved.transport == "stdio" else ""
    siblings: list[str] = []
    for other in custom_mcp.listing(database):
        if other.id == connection_id or other.state != "connected":
            continue
        same_preset = bool(saved.preset_id) and other.preset_id == saved.preset_id
        same_http = (
            saved.transport == "http"
            and other.transport == "http"
            and bool(url)
            and _normalize_url(other.url) == url
        )
        same_stdio = (
            saved.transport == "stdio"
            and other.transport == "stdio"
            and bool(command)
            and other.command.strip() == command
        )
        if same_preset or same_http or same_stdio:
            siblings.append(other.id)
    return siblings


def set_permission(
    database: sqlite3.Connection,
    connection_id: str,
    action: str,
    *,
    enabled: bool | None = None,
    level: Level | None = None,
    drafts_off: bool | None = None,
    now: float,
    sync_siblings: bool = False,
) -> ActionPermission:
    """Change what is given, keeping the rest; the action's permission as now kept. Only the
    user's own click may call this. ValueError for a custom MCP tool its server never listed,
    AccountGone for an account that isn't connected any more. When `sync_siblings` is True,
    propagates the change to connected sibling accounts in the same transaction, enabling a
    custom MCP tool on a sibling only when its contract digest matches."""
    check_connected(database, connection_id, "This account")
    with transaction(database):
        current = permission(database, connection_id, action)
        changed = ActionPermission(
            current.enabled if enabled is None else enabled,
            current.level if level is None else level,
            current.drafts_off if drafts_off is None else drafts_off,
        )
        source_mcp = _saved_mcp(database, connection_id)
        if source_mcp is not None and enabled is not None:
            selection = {str(tool["name"]): bool(tool["enabled"]) for tool in source_mcp.tools}
            if action not in selection:
                raise ValueError(
                    "Refresh tools before switching on a tool the server hasn't listed."
                )
            chosen = {name for name, on in selection.items() if on} - {action}
            custom_mcp.update(
                database, connection_id, selected=sorted(chosen | ({action} if enabled else set()))
            )
        _upsert_row(database, connection_id, action, changed, now)
        if sync_siblings:
            _sync_to_siblings(
                database,
                connection_id,
                source_mcp,
                _SyncChange(action, enabled, level, drafts_off, now),
            )
    return changed


def _upsert_row(
    database: sqlite3.Connection,
    connection_id: str,
    action: str,
    changed: ActionPermission,
    now: float,
) -> None:
    database.execute(
        "INSERT INTO permission_levels"
        " (connection_id, action, enabled, level, drafts_off, changed_at)"
        " VALUES (?, ?, ?, ?, ?, ?)"
        " ON CONFLICT (connection_id, action) DO UPDATE SET enabled = excluded.enabled,"
        " level = excluded.level, drafts_off = excluded.drafts_off,"
        " changed_at = excluded.changed_at",
        (
            connection_id,
            action,
            int(changed.enabled),
            changed.level,
            int(changed.drafts_off),
            now,
        ),
    )


@dataclass(frozen=True)
class _SyncChange:
    tool_id: str
    enabled: bool | None
    level: Level | None
    drafts_off: bool | None
    now: float


def _sync_to_siblings(
    database: sqlite3.Connection,
    connection_id: str,
    source_mcp: custom_mcp.SavedMcp | None,
    change: _SyncChange,
) -> None:
    action, enabled, level, drafts_off, now = (
        change.tool_id,
        change.enabled,
        change.level,
        change.drafts_off,
        change.now,
    )
    source_digest = _tool_digest(source_mcp, action) if source_mcp is not None else None
    for sibling_id in sibling_connection_ids(database, connection_id):
        if source_mcp is None:
            sibling_current = permission(database, sibling_id, action)
            sibling_changed = ActionPermission(
                sibling_current.enabled if enabled is None else enabled,
                sibling_current.level if level is None else level,
                sibling_current.drafts_off if drafts_off is None else drafts_off,
            )
            _upsert_row(database, sibling_id, action, sibling_changed, now)
            continue
        sibling_mcp = _saved_mcp(database, sibling_id)
        if sibling_mcp is None:
            continue
        sibling_selection = {str(tool["name"]): bool(tool["enabled"]) for tool in sibling_mcp.tools}
        if action not in sibling_selection:
            continue
        sibling_digest = _tool_digest(sibling_mcp, action)
        sync_enabled: bool | None
        if enabled is False:
            sync_enabled = False
        elif enabled is True and source_digest and sibling_digest == source_digest:
            sync_enabled = True
        else:
            sync_enabled = None
        if sync_enabled is not None:
            chosen = {name for name, on in sibling_selection.items() if on} - {action}
            custom_mcp.update(
                database,
                sibling_id,
                selected=sorted(chosen | ({action} if sync_enabled else set())),
            )
        if sync_enabled is None and level is None and drafts_off is None:
            continue
        sibling_current = permission(database, sibling_id, action)
        sibling_changed = ActionPermission(
            sibling_current.enabled if sync_enabled is None else sync_enabled,
            sibling_current.level if level is None else level,
            sibling_current.drafts_off if drafts_off is None else drafts_off,
        )
        _upsert_row(database, sibling_id, action, sibling_changed, now)


def _normalize_url(url: str) -> str:
    stripped = url.strip()
    if not stripped:
        return ""
    parts = urlsplit(stripped)
    if not parts.scheme or not parts.netloc:
        return stripped.rstrip("/").lower()
    return urlunsplit(
        (
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path.rstrip("/"),
            parts.query,
            "",
        )
    )


def _saved_mcp(database: sqlite3.Connection, connection_id: str) -> custom_mcp.SavedMcp | None:
    try:
        return custom_mcp.get(database, connection_id)
    except ValueError:
        return None


def _tool_digest(saved: custom_mcp.SavedMcp, action: str) -> str:
    for tool in saved.tools:
        if str(tool["name"]) == action:
            return str(tool.get("digest") or "")
    return ""


def _default(database: sqlite3.Connection, connection_id: str, action: str) -> ActionPermission:
    selection = _mcp_selection(database, connection_id)
    return ActionPermission(enabled=selection is None)


def _mcp_selection(database: sqlite3.Connection, connection_id: str) -> dict[str, bool] | None:
    saved = _saved_mcp(database, connection_id)
    if saved is None:
        return None
    return {str(tool["name"]): bool(tool["enabled"]) for tool in saved.tools}
