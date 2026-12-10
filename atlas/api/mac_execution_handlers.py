"""Each computer's Execution setting over /ws (ws.HANDLERS takes them from MAC_EXECUTION_ANSWERS):
read for every computer Atlas has seen with Commands switched on, and changed only by the user's
own request (`atlas.store.mac_execution`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.mac_execution import (
    MacExecutionEntry,
    MacExecutionListParams,
    MacExecutionListResult,
    MacExecutionSetParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import devices, mac_execution

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

# The connector a computer runs commands through.
COMMANDS = "mac_commands"


def _computers(connection: RpcConnection) -> list[MacExecutionEntry]:
    database = connection.database
    return [
        MacExecutionEntry(
            device_id=stored.id, name=stored.name, mode=mac_execution.mode(database, stored.id)
        )
        for stored in devices.listed(database)
        if COMMANDS in stored.connectors
    ]


async def listing(
    connection: RpcConnection, params: MacExecutionListParams
) -> MacExecutionListResult:
    return MacExecutionListResult(computers=_computers(connection))


async def set_mode(connection: RpcConnection, params: MacExecutionSetParams) -> MacExecutionEntry:
    if not any(each.device_id == params.device_id for each in _computers(connection)):
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Atlas hasn't seen that computer with Commands switched on.",
        )
    now = connection.accounts.clock().timestamp()
    mac_execution.set_mode(connection.database, params.device_id, params.mode, now=now)
    return next(each for each in _computers(connection) if each.device_id == params.device_id)


MAC_EXECUTION_ANSWERS = (
    rpc(
        "mac_execution.list",
        listing,
        (
            "Every computer Atlas has seen with Commands switched on, the one seen last first,"
            " each with its Execution setting: ask (Ask every time, until the user changes it),"
            " always (Always allow) or never (Never allow)."
        ),
    ),
    rpc(
        "mac_execution.set",
        set_mode,
        (
            "The user changes a computer's Execution setting. A computer Atlas has never seen"
            " with Commands switched on is refused (invalid params)."
        ),
    ),
)
