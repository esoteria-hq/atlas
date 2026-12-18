"""Connection and connector RPC methods over /ws."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import sign_in_return
from atlas.api import data_recipients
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
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.api.sign_ins import CantStart, NotSetUp, Refused, StartContext, return_address
from atlas.harness import subscription_choice

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def _connection_start(
    connection: RpcConnection, params: ConnectionStartParams
) -> ConnectionStartResult:
    if params.provider == "google":
        blocked = data_recipients.google_blocked_reason(
            connection.database,
            on=subscription_choice.chosen(connection.database),
            atlas_key=connection.agent.atlas_key,
        )
        if blocked is not None:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, blocked)
    providers, sign_ins = connection.accounts.providers, connection.accounts.sign_ins
    try:
        back = return_address(providers, params.provider, connection.public_url, params.relay_port)
        started = await sign_ins.start(
            params.provider,
            back,
            params.settings,
            context=StartContext(login_hint=params.login_hint, client=connection.client),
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
    rpc(
        "connection.start",
        _connection_start,
        (
            "Start connecting one of the user's accounts: the provider's consent page, asking"
            " for every product, to open in the user's browser. The link works once, for 1"
            " hour. Refused (invalid params) when this server has no OAuth client for the"
            " provider."
        ),
    ),
    rpc(
        "connection.add_key",
        _connection_add_key,
        (
            "Connect a key connector (Instantly) with the key the user pasted and the settings"
            " asked beside it: Atlas tests the key with one read and keeps it, as the"
            " connection's secret, only when it works. Answers the connection with Atlas's"
            " guesses at the settings asked once the key is good, or refused words with nothing"
            " stored."
        ),
    ),
    rpc(
        "connection.update",
        _connection_update,
        (
            "Change a connection's settings, the answers given when connecting it; those left"
            " out keep theirs. An unknown id, a setting its connector doesn't ask or an answer"
            " it can't take is refused (invalid params)."
        ),
    ),
    rpc(
        "connection.list",
        _connection_list,
        (
            "The user's connections, in the order they were first made, and the providers this"
            " server can connect. A sign-in finished in the browser shows up here."
        ),
    ),
    rpc(
        "connector.list",
        _connector_list,
        (
            "Every connector this Atlas knows, in the order the Connectors page lists them: its"
            " shelf, how it connects, whether this server offers it (one whose client ID or"
            " secret isn't in the key file is listed,"  # allow-word: internals
            " never connectable), and the user's"
            " connections to it."
        ),
    ),
    rpc(
        "connection.remove",
        _connection_remove,
        (
            "Remove a connection: Atlas is signed out at the provider where it can be, and its"
            " tokens are deleted, with `forget` what Atlas read from the account too, even when"
            " the provider can't sign it out. An unknown id is refused (invalid params)."
        ),
    ),
)
