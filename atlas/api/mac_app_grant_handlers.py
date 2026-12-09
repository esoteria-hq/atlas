"""Settings › Auto-review over /ws (ws.HANDLERS takes them from MAC_APP_GRANT_ANSWERS): the apps
on the user's Mac they always allow Atlas to use, listed and removed (`store.mac_app_grants`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import files_computer
from atlas.api.contracts.mac_app_grants import (
    MacAppGrant,
    MacAppGrantsListParams,
    MacAppGrantsRemoveParams,
    MacAppGrantsResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import mac_app_grants

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_NOT_ALLOWED = "Atlas doesn't always use that app: there's nothing to remove."


async def listing(connection: RpcConnection, _: MacAppGrantsListParams) -> MacAppGrantsResult:
    return _granted(connection)


async def remove(connection: RpcConnection, params: MacAppGrantsRemoveParams) -> MacAppGrantsResult:
    if not mac_app_grants.remove(connection.database, params.bundle_id):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NOT_ALLOWED)
    return _granted(connection)


def _granted(connection: RpcConnection) -> MacAppGrantsResult:
    return MacAppGrantsResult(
        apps=[
            MacAppGrant(bundle_id=each.bundle_id, app=each.app, granted_at=each.granted_at)
            for each in mac_app_grants.granted(connection.database)
        ],
        computer=files_computer.apps_computer(),
    )


MAC_APP_GRANT_ANSWERS = (
    rpc(
        "mac_app_grants.list",
        listing,
        (
            "The apps on the user's Mac they pressed Always allow for, by name: Atlas uses each"
            " without asking."
        ),
    ),
    rpc(
        "mac_app_grants.remove",
        remove,
        (
            "Remove one app's Always allow: Atlas asks again the next time a request uses it."
            " The apps left. An app not always allowed is refused (invalid params)."
        ),
    ),
)
