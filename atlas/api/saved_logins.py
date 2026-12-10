"""Saved-login rows over the socket: `saved_login.list`, `.allow` and
`.decline`, and the `saved_login.card` event, published as a row changes, mid-call too
(`tools.saved_login_fills.show_rows_with`).

See docs/adr/2026-11-02-cards-take-one-layout-in-atlas-look.md."""

from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.saved_logins import (
    SavedLoginListParams,
    SavedLoginListResult,
    SavedLoginParams,
    SavedLoginResult,
    SavedLoginRow,
    SavedLoginRowPayload,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.api.sign_in_answers import carry_on, waiting_on
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_types import Asker
from atlas.store import saved_login_rows, task_directions, tasks, vault
from atlas.store.db import transaction
from atlas.store.sessions import Message, add_message
from atlas.store.vault import NoSuchEntry, VaultUnavailable
from atlas.tools.browser_fill import FillField, fills_for, told_of_fill
from atlas.tools.saved_login_fills import (
    OTHER_WAYS,
    STOPPED_FILLING,
    declined_words,
    fill_showing,
    page_origin,
    settle_showing,
    show_rows_with,
    site_words,
)

if TYPE_CHECKING:
    from atlas.api.live_sessions import LiveSessions
    from atlas.api.task_methods import TaskConnection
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
    database = connection.database
    clock = connection.accounts.clock
    site = site_words(row.origin)
    assert row.vault_entry is not None
    fields = [FillField.model_validate(each) for each in row.fields]
    try:
        now = clock().timestamp()
        vault.add_login_site(database, row.vault_entry, row.origin, now=now)
        fills = fills_for(database, fields, now=now)
    except (LookupError, VaultUnavailable, ValueError) as error:
        reason = _not_saved(error)
        settle_showing(database, row, "failed", clock().timestamp(), reason)
        return _failed(row, f"{reason} Nothing was typed.")
    browsing = tasks.browser_owner(database, task)
    asker = Asker(
        browsing.session_id,
        task.trigger,
        browsing.id,
        browsing.epoch,
        browser_only=browsing.id != task.id,
    )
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
        settle_showing(database, row, "failed", clock().timestamp(), str(error))
        return _failed(row, str(error))
    finally:
        await computer.release(asker.session_id)
    told = told_of_fill(receipt, fields, fills)
    told["message"] = (
        f"The user allowed their {row.title} login on {site}, which it is now saved for too. "
        f"{told['message']}"
    )
    return json.dumps(told, ensure_ascii=False)


def _not_saved(error: Exception) -> str:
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


def recover_cut_off(database: sqlite3.Connection, now: float) -> int:
    """At start-up: fail each fill cut off by restart, and queue any task still waiting on an
    allowed saved-login ask whose fill was cut off or settled right before restart."""
    with transaction(database):
        asks = saved_login_rows.asks_in_states(database, ("filling", "filled", "failed"))
        failed = saved_login_rows.fail_cut_off(database, now)
        for row in asks:
            task = waiting_on(database, row.task_id, row.tool_call_id)
            if task is None or not tasks.continue_task(database, task.id, now=now):
                continue
            told = _recovered_words(row)
            task_directions.add_authority(database, tasks.root(database, task).id, told, now=now)
            add_message(
                database,
                task.session_id,
                Message("user", "Allow.", api_content=told),
                now=now,
                task_id=task.id,
            )
    return failed


def _recovered_words(row: saved_login_rows.SavedLoginRow) -> str:
    site = site_words(row.origin)
    if row.state == "filled":
        return json.dumps(
            {
                "message": (
                    f"The user allowed their {row.title} login on {site}, and the fill finished "
                    "before Atlas restarted. Read the page freshly before going on."
                )
            },
            ensure_ascii=False,
        )
    if row.state == "failed" and row.reason not in (
        None,
        saved_login_rows.CUT_OFF,
        STOPPED_FILLING,
    ):
        return _failed(row, row.reason)
    return json.dumps(
        {
            "error": (
                f"The user allowed their {row.title} login on {site}, but Atlas restarted while "
                "filling the page, so the fill outcome is unknown. Read the page freshly before "
                f"going on; don't assume whether the fields were filled. {OTHER_WAYS}"
            )
        },
        ensure_ascii=False,
    )


def end_waiting(
    connection: TaskConnection, session_id: str, *, task_ids: set[str] | None = None
) -> None:
    """The chat moved on or stopped: each saved-login ask still waiting there ends, published."""
    now = connection.accounts.clock().timestamp()
    for row in saved_login_rows.of_session(connection.database, session_id):
        if task_ids is not None and row.task_id not in task_ids:
            continue
        if row.state == "asking" and saved_login_rows.settle(
            connection.database, row.id, "ended", now
        ):
            settled = saved_login_rows.find(connection.database, row.id)
            if settled is not None:
                connection.sessions.publish(
                    session_id, SavedLoginRowPayload(row=view(connection.database, settled))
                )


def _waiting(
    connection: RpcConnection, row_id: str
) -> tuple[saved_login_rows.SavedLoginRow, tasks.Task]:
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
    rpc(
        "saved_login.list",
        list_rows,
        (
            "The chat's saved-login rows, oldest first, each under the reply whose browser_fill"
            " or password_manager step made it: asking, filling, filled, failed, declined or"
            " ended. The username is the user's to see; never a password."
        ),
    ),
    rpc(
        "saved_login.allow",
        allow,
        (
            "The user's Allow, by click only, on a Vault login's ask before filling a website"
            " it isn't saved for: the website is added to the login, the page in front is"
            " filled if still on it, and the chat carries on with the outcome. Refused (invalid"
            " params) for a row no longer asking."
        ),
    ),
    rpc(
        "saved_login.decline",
        decline,
        (
            "The user's Don't allow on a Vault login's ask: nothing is filled or saved, and the"
            " chat carries on told so. Refused (invalid params) for a row no longer asking."
        ),
    ),
)
