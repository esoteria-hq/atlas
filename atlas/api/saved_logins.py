"""Saved-login rows over the socket (GLOSSARY: Saved-login row): `saved_login.list`, `.allow` and
`.decline`, and the `saved_login.card` event, published as a row changes, mid-call too
(`tools.saved_login_fills.show_rows_with`).

A row's username is read from the Vault as it is shown, for the user's eyes only. Allow and Don't
allow answer a Vault login's ask before it fills a website it isn't saved for, by click only (no
spoken approve reaches them): Allow claims the ask, adds that website to the login, and fills the
page in front if it is still on that website; Don't allow fills and saves nothing. Either carries
the chat on with the outcome only, never a value (`sign_in_answers.carry_on`)
(docs/adr/2026-11-02-cards-take-grok-bots-layout-in-atlas-look.md)."""

from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING

from atlas.api.contracts.registry_chat import (
    SAVED_LOGIN_ALLOW,
    SAVED_LOGIN_DECLINE,
    SAVED_LOGIN_LIST,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.saved_logins import (
    SavedLoginListParams,
    SavedLoginListResult,
    SavedLoginParams,
    SavedLoginResult,
    SavedLoginRow,
    SavedLoginRowPayload,
)
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.api.sign_in_answers import carry_on, waiting_on
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_types import Asker
from atlas.store import saved_login_rows, tasks, vault
from atlas.store.vault import NoSuchEntry, VaultUnavailable
from atlas.tools.browser_fill import FillField, fills_for, told_of_fill
from atlas.tools.saved_login_fills import (
    OTHER_WAYS,
    declined_words,
    fill_showing,
    page_origin,
    settle_showing,
    show_rows_with,
    site_words,
)

if TYPE_CHECKING:
    from atlas.api.live_sessions import LiveSessions
    from atlas.api.ws import RpcConnection

_NO_LONGER = "This saved login no longer waits for an answer."


def view(database: sqlite3.Connection, row: saved_login_rows.SavedLoginRow) -> SavedLoginRow:
    return SavedLoginRow(
        id=row.id,
        session_id=row.session_id,
        tool_call_id=row.tool_call_id,
        source=row.source,
        site=row.origin,
        title=row.title,
        username=_username(database, row.vault_entry),
        saved_for=list(row.saved_for),
        state=row.state,
        reason=row.reason,
        asked_at=row.asked_at,
        settled_at=row.settled_at,
    )


def _username(database: sqlite3.Connection, entry_id: str | None) -> str:
    """The Vault login's username, "" when there is none to read."""
    if entry_id is None:
        return ""
    try:
        return vault.login(database, entry_id).username
    except (NoSuchEntry, VaultUnavailable):
        return ""


def publishing(database: sqlite3.Connection, sessions: LiveSessions) -> None:
    """Have every row change reach its chat's clients as `saved_login.card`."""

    def published(row: saved_login_rows.SavedLoginRow) -> None:
        sessions.publish(row.session_id, SavedLoginRowPayload(row=view(database, row)))

    show_rows_with(published)


async def list_rows(
    connection: RpcConnection, params: SavedLoginListParams
) -> SavedLoginListResult:
    rows = saved_login_rows.of_session(connection.database, params.session_id)
    return SavedLoginListResult(rows=[view(connection.database, row) for row in rows])


async def allow(connection: RpcConnection, params: SavedLoginParams) -> SavedLoginResult:
    database = connection.database
    row, task = _waiting(connection, params.row_id)
    computer = connection.accounts.cloud_computer
    if computer is None:
        raise RpcError(RpcErrorCode.UNAVAILABLE, "This profile has no cloud computer.")
    if not saved_login_rows.claim(database, row.id):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_LONGER)
    claimed = saved_login_rows.find(database, row.id)
    assert claimed is not None
    told = await _allowed(connection, claimed, task, computer)
    _carry_on(connection, claimed, task, "Allow.", told)
    return _result(connection, row.id)


async def _allowed(
    connection: RpcConnection,
    row: saved_login_rows.SavedLoginRow,
    task: tasks.Task,
    computer: CloudComputer,
) -> str:
    """Add the row's website to its login and fill the page there; what the model is told."""
    database = connection.database
    clock = connection.accounts.clock
    site = site_words(row.origin)
    assert row.vault_entry is not None
    fields = [FillField.model_validate(each) for each in row.fields]
    try:
        vault.add_login_site(database, row.vault_entry, row.origin, now=clock().timestamp())
        fills = fills_for(database, fields)
    except (LookupError, VaultUnavailable, ValueError) as error:
        reason = _not_saved(error)
        settle_showing(database, row, "failed", clock().timestamp(), reason)
        return _failed(row, f"{reason} Nothing was typed.")
    asker = Asker(row.session_id, task.trigger, task.id, task.epoch)
    try:
        origin = await page_origin(computer, asker)
        if origin != row.origin:
            moved = f"The page in front moved off {site} before the fill, so nothing was typed."
            settle_showing(database, row, "failed", clock().timestamp(), moved)
            return _failed(row, f"{moved} Open {site} again and fill it with FillVaultLogin.")
        receipt = await fill_showing(
            database, row, fills, computer, asker, lambda: clock().timestamp()
        )
    except CloudComputerError as error:
        # Settles a row the page check left filling; one the fill settled stays as it is.
        settle_showing(database, row, "failed", clock().timestamp(), str(error))
        return _failed(row, str(error))
    finally:
        await computer.release(row.session_id)
    told = told_of_fill(receipt, fields, fills)
    told["message"] = (
        f"The user allowed their {row.title} login on {site}, which it is now saved for too. "
        f"{told['message']}"
    )
    return json.dumps(told, ensure_ascii=False)


def _not_saved(error: Exception) -> str:
    """Why the login couldn't be used on the new website, in the user's words."""
    if isinstance(error, VaultUnavailable):
        return str(error)
    if isinstance(error, LookupError):
        return "This login is no longer in your Vault."
    return (
        "This login is saved for as many websites as it can hold: remove one in Settings › Vault "
        "first."
    )


def _failed(row: saved_login_rows.SavedLoginRow, reason: str) -> str:
    return json.dumps(
        {
            "error": f"The user allowed their {row.title} login on {site_words(row.origin)}, but "
            f"the fill didn't go through: {reason} Read the page before going on. {OTHER_WAYS}"
        },
        ensure_ascii=False,
    )


async def decline(connection: RpcConnection, params: SavedLoginParams) -> SavedLoginResult:
    row, task = _waiting(connection, params.row_id)
    now = connection.accounts.clock().timestamp()
    if not settle_showing(connection.database, row, "declined", now):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_LONGER)
    _carry_on(connection, row, task, "Don't allow.", declined_words(row))
    return _result(connection, row.id)


def _waiting(
    connection: RpcConnection, row_id: str
) -> tuple[saved_login_rows.SavedLoginRow, tasks.Task]:
    """The ask and the work waiting on it; refused when either no longer waits, and the ask, if it
    still waited, ends."""
    row = saved_login_rows.find(connection.database, row_id)
    if row is None or row.state != "asking":
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_LONGER)
    task = waiting_on(connection.database, row.task_id, row.tool_call_id)
    if task is None:
        now = connection.accounts.clock().timestamp()
        settle_showing(connection.database, row, "ended", now)
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_LONGER)
    return row, task


def _carry_on(
    connection: RpcConnection,
    row: saved_login_rows.SavedLoginRow,
    task: tasks.Task,
    shown: str,
    told: str,
) -> None:
    now = connection.accounts.clock().timestamp()
    carry_on(connection, row.session_id, task, row.tool_call_id, shown, told, now)


def _result(connection: RpcConnection, row_id: str) -> SavedLoginResult:
    row = saved_login_rows.find(connection.database, row_id)
    assert row is not None
    return SavedLoginResult(row=view(connection.database, row))


SAVED_LOGIN_ANSWERS = (
    answered_by(SAVED_LOGIN_LIST, list_rows),
    answered_by(SAVED_LOGIN_ALLOW, allow),
    answered_by(SAVED_LOGIN_DECLINE, decline),
)
