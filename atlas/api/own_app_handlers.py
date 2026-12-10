"""The user's own app with a vendor over /ws (ws.HANDLERS takes them from OWN_APP_ANSWERS): on an
Atlas with no client of Esoteria's for a native connector (a Self-hosted Atlas), the client ID and
secret of the app the user registered there themselves, saved or removed
(`Providers.save_own_app`, `integrations.own_apps`). Neither while an account is connected through
it, whose next refresh would break. Where the vendor's sign-in can't return to this Atlas (Slack),
the token the user's own app showed connects its account instead, each token a connection. A
secret or token comes in only on the user's own paste and never goes out; nothing here logs it.

Beside them, the IDs of Esoteria's desktop apps the signed Mac app offers the Self-hosted Atlas it
connects to, kept where this Atlas holds none (`integrations.built_in_apps`), never logged
either."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.connections import connection_view
from atlas.api.contracts.connectors import (
    BuiltInAppsOfferParams,
    BuiltInAppsOfferResult,
    OwnAppConnectParams,
    OwnAppConnectResult,
    OwnAppRemoveParams,
    OwnAppRemoveResult,
    OwnAppSaveParams,
    OwnAppSaveResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.api.sign_ins import CantStart, NotSetUp, Refused
from atlas.integrations import built_in_apps, tokens
from atlas.integrations.own_apps import OwnApp
from atlas.store.connections import PROVIDER_NAMES, list_connections

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def save(connection: RpcConnection, params: OwnAppSaveParams) -> OwnAppSaveResult:
    name = _changeable(connection, params.provider)
    client_id, client_secret = params.client_id.strip(), params.client_secret.strip()
    if not client_id or not client_secret:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, f"Paste both the client ID and the secret {name} shows."
        )
    own = OwnApp(params.provider, client_id, client_secret)
    try:
        await connection.accounts.providers.save_own_app(own)
    except tokens.CredentialsShut as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return OwnAppSaveResult()


async def connect(connection: RpcConnection, params: OwnAppConnectParams) -> OwnAppConnectResult:
    """The account whose token the user's own app showed, connected (`SignIns.connect_token`)."""
    try:
        connected = await connection.accounts.sign_ins.connect_token(
            params.provider, params.token.strip()
        )
    except (NotSetUp, Refused) as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from refused
    except CantStart as failed:
        raise RpcError(RpcErrorCode.INTERNAL_ERROR, str(failed)) from failed
    return OwnAppConnectResult(connection=connection_view(connected))


async def remove(connection: RpcConnection, params: OwnAppRemoveParams) -> OwnAppRemoveResult:
    _changeable(connection, params.provider)
    await connection.accounts.providers.remove_own_app(params.provider)
    return OwnAppRemoveResult()


async def offer(
    connection: RpcConnection, params: BuiltInAppsOfferParams
) -> BuiltInAppsOfferResult:
    kept = built_in_apps.keep({each.name: each.value for each in params.apps})
    connection.accounts.providers.take_built_ins()
    return BuiltInAppsOfferResult(kept=[each.name for each in params.apps if each.name in kept])


def _changeable(connection: RpcConnection, provider: str) -> str:
    name = PROVIDER_NAMES.get(provider, provider)
    steps = connection.accounts.providers.own_app_steps(provider)
    if steps is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"{name} takes no app of your own here.")
    if steps.token is not None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"{name} takes your app's {steps.token.name}, not its client ID and secret.",
        )
    if any(each.provider == provider for each in list_connections(connection.database)):
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"Disconnect your {name} account first: it signs in through this app.",
        )
    return name


OWN_APP_ANSWERS = (
    rpc(
        "connector.own_app.save",
        save,
        (
            "Keep the client ID and secret of the app the user registered with a vendor"
            " themselves, on an Atlas that offers their own app for it (`own_app`), replacing"
            " any they saved; the connector is offered at once, its sign-in through that app."
            " Refused (invalid params) where no own app is offered, with an empty ID or secret,"
            " or while an account is connected through it."
        ),
    ),
    rpc(
        "connector.own_app.remove",
        remove,
        (
            "Forget the user's own app with a vendor; the connector is offered no more until"
            " another is saved. Refused (invalid params) while an account is connected through"
            " it."
        ),
    ),
    rpc(
        "connector.own_app.connect",
        connect,
        (
            "Connect the account whose token the user's own app showed, for a vendor whose"
            " sign-in can't return to this Atlas (Slack's User OAuth Token, `own_app.kind`"
            " token): checked with the vendor and kept with no expiry, never refreshed; the"
            " same account again updates its connection. Refused (invalid params) where no such"
            " app is offered, or with the vendor's reason in the user's words when the token"
            " isn't one or the vendor refuses it; an internal error when the vendor didn't"
            " answer."
        ),
    ),
    rpc(
        "connector.built_in.offer",
        offer,
        (
            "The IDs of Esoteria's desktop apps the signed Mac app carries, offered to the"
            " Self-hosted Atlas it connects to: each one neither this Atlas's environment nor a"
            " line of its own in its key file holds is kept"  # allow-word: internals
            " in the key file as an offer's line,"  # allow-word: internals
            " replacing an earlier offer's but never a line the user or the installer wrote,"
            " and its connector signs in through it at once where nothing else is set up."
            " Answers the names whose ID changed; offering the same again keeps nothing more."
            " Refused (invalid params) for an ID a shell would read as more than its letters."
        ),
    ),
)
