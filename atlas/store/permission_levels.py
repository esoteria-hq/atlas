"""Each connected account's actions' permission levels (GLOSSARY: Permission level), as the user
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

from atlas.connector_action_words import own_action
from atlas.store import custom_mcp
from atlas.store.connections import find_connection
from atlas.store.db import transaction

# The levels the picker offers; Off is the toggle.
type Level = Literal["always_allow", "auto_review", "needs_approval"]
type PermissionLevel = Level | Literal["off"]


@dataclass(frozen=True)
class ActionPermission:
    enabled: bool = True
    level: Level = "auto_review"
    drafts_off: bool = False

    @property
    def effective(self) -> PermissionLevel:
        """The level the engine applies: Off while the toggle is off, else the picked one."""
        return self.level if self.enabled else "off"


class AccountGone(ValueError):
    """A level or Drafts off chosen for an account that isn't connected any more: a card outlives
    the account it was made on, and a reconnected account is a new one."""


def account_gone(account: str) -> str:
    """What the user is told when a choice names an account that isn't connected any more: how to
    connect it again (Grok Bot's "Connect the account to send",
    ~/code/grok-re/system-prompt/cards/CARD-STATES-AND-RELIABILITY.md:86)."""
    return (
        f"{account} isn't connected any more, so Atlas can't keep this choice for it. Connect it "
        "again on the Connectors page, then choose again."
    )


def check_connected(database: sqlite3.Connection, connection_id: str, account: str) -> None:
    """Raises AccountGone, naming `account`, when the connection is gone."""
    if find_connection(database, connection_id) is None:
        raise AccountGone(account_gone(account))


def permission(database: sqlite3.Connection, connection_id: str, action: str) -> ActionPermission:
    """The action's permission in that account: as the user last set it, else the default. One of
    Atlas's own actions asked for by its tool's old name is the tool's now (`own_action`); an
    app's action is its own, whatever Atlas's tools were once called."""
    kept = permissions(database, connection_id)
    return (
        kept.get(action)
        or kept.get(own_action(action))
        or _default(database, connection_id, action)
    )


def permissions(database: sqlite3.Connection, connection_id: str) -> dict[str, ActionPermission]:
    """Every action of the account the user changed, by action id; for a custom MCP connection,
    every tool its server listed too, with its selection as the toggle. Atlas's own action's level
    saved before its tool was renamed is the renamed tool's, until the user changes it there
    (`own_action`); an app's actions and a custom MCP server's tools keep their own ids, though
    one is an old tool name (GitHub's `delete_file`)."""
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
    """Whether the user turned the action's drafts off in that account: its sends then skip the
    draft card (they are still reviewed). False for one never changed."""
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


def set_permission(
    database: sqlite3.Connection,
    connection_id: str,
    action: str,
    *,
    enabled: bool | None = None,
    level: Level | None = None,
    drafts_off: bool | None = None,
    now: float,
) -> ActionPermission:
    """Change what is given, keeping the rest; the action's permission as now kept. For a custom
    MCP tool the toggle changes its selection; ValueError for a tool its server never listed,
    AccountGone for an account that isn't connected any more."""
    check_connected(database, connection_id, "This account")
    with transaction(database):
        current = permission(database, connection_id, action)
        changed = ActionPermission(
            current.enabled if enabled is None else enabled,
            current.level if level is None else level,
            current.drafts_off if drafts_off is None else drafts_off,
        )
        selection = _mcp_selection(database, connection_id)
        if selection is not None and enabled is not None:
            if action not in selection:
                raise ValueError(
                    "Refresh tools before switching on a tool the server hasn't listed."
                )
            chosen = {name for name, on in selection.items() if on} - {action}
            custom_mcp.update(
                database, connection_id, selected=sorted(chosen | ({action} if enabled else set()))
            )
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
    return changed


def _default(database: sqlite3.Connection, connection_id: str, action: str) -> ActionPermission:
    """A custom MCP tool its server never listed is off; any other action is on."""
    selection = _mcp_selection(database, connection_id)
    return ActionPermission(enabled=selection is None)


def _mcp_selection(database: sqlite3.Connection, connection_id: str) -> dict[str, bool] | None:
    """A custom MCP connection's tools by name, each with whether the user selected it; None for
    any other connection."""
    try:
        saved = custom_mcp.get(database, connection_id)
    except ValueError:
        return None
    return {str(tool["name"]): bool(tool["enabled"]) for tool in saved.tools}
