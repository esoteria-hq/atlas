"""Connection and connector RPC methods over /ws."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import sign_in_return
from atlas.api.connection_keys import SettingRefused, add_key, update_settings
from atlas.api.connections import (
    NoSuchConnection,
    OnlyGoogleForgets,
    connection_list,
    remove_connection,
)
from atlas.api.connectors import connector_list
from atlas.api.contracts.connections import (
    ConnectionAddKeyParams,
    ConnectionAddKeyResult,
    ConnectionListParams,
    ConnectionListResult,
    ConnectionRemoveParams,
    ConnectionRemoveResult,
    ConnectionStartParams,
    ConnectionStartResult,
    ConnectionUpdateParams,
    ConnectionUpdateResult,
)
from atlas.api.contracts.connectors import ConnectorListParams, ConnectorListResult
from atlas.api.contracts.registry_connections import (
    CONNECTION_ADD_KEY,
    CONNECTION_LIST,
    CONNECTION_REMOVE,
    CONNECTION_START,
    CONNECTION_UPDATE,
    CONNECTOR_LIST,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.api.sign_ins import CantStart, NotSetUp, Refused, return_address

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def _connection_start(
    connection: RpcConnection, params: ConnectionStartParams
) -> ConnectionStartResult:
    providers, sign_ins = connection.accounts.providers, connection.accounts.sign_ins
    try:
        back = return_address(providers, params.provider, connection.public_url, params.relay_port)
        started = await sign_ins.start(
            params.provider, back, params.settings, login_hint=params.login_hint
        )
    except (NotSetUp, Refused) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    except CantStart as error:
        raise RpcError(RpcErrorCode.INTERNAL_ERROR, str(error)) from error
    return started.result()


async def _connection_add_key(
    connection: RpcConnection, params: ConnectionAddKeyParams
) -> ConnectionAddKeyResult:
    accounts = connection.accounts
    now = accounts.clock().timestamp()
    return await add_key(connection.database, accounts.providers, params, now=now)


async def _connection_update(
    connection: RpcConnection, params: ConnectionUpdateParams
) -> ConnectionUpdateResult:
    try:
        updated = update_settings(connection.database, params.connection_id, params.settings)
    except (NoSuchConnection, SettingRefused) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return ConnectionUpdateResult(connection=updated)


async def _connection_list(
    connection: RpcConnection, _: ConnectionListParams
) -> ConnectionListResult:
    accounts = connection.accounts
    return connection_list(connection.database, accounts.providers, accounts.sign_ins)


async def _connector_list(connection: RpcConnection, _: ConnectorListParams) -> ConnectorListResult:
    return connector_list(
        connection.database,
        connection.accounts.providers,
        now=connection.accounts.clock().timestamp(),
        own_app_return=sign_in_return.own_app_return(connection.public_url),
    )


async def _connection_remove(
    connection: RpcConnection, params: ConnectionRemoveParams
) -> ConnectionRemoveResult:
    try:
        accounts = connection.accounts
        await remove_connection(
            connection.database,
            accounts.providers,
            params.connection_id,
            now=accounts.clock().timestamp(),
            before_sign_out=accounts.instant.remove if accounts.instant else None,
            forget=params.forget,
        )
    except (NoSuchConnection, OnlyGoogleForgets) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return ConnectionRemoveResult()


CONNECTION_ANSWERS = (
    answered_by(CONNECTION_START, _connection_start),
    answered_by(CONNECTION_ADD_KEY, _connection_add_key),
    answered_by(CONNECTION_UPDATE, _connection_update),
    answered_by(CONNECTION_LIST, _connection_list),
    answered_by(CONNECTOR_LIST, _connector_list),
    answered_by(CONNECTION_REMOVE, _connection_remove),
)
