"""Commerce delivery and watch /ws RPC handlers (`commerce.list`, `commerce.watch_create`,
`commerce.watch_toggle`, `commerce.watch_delete`, `commerce.delivery_upsert`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.commerce import (
    CommerceListParams,
    CommerceListResult,
    DeliveryUpsertParams,
    DeliveryUpsertResult,
    WatchCreateParams,
    WatchDeleteParams,
    WatchDeleteResult,
    WatchToggleParams,
    WatchToggleResult,
    WatchView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def _list_not_ready(
    _connection: RpcConnection, _params: CommerceListParams
) -> CommerceListResult:
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Commerce tracking handler not initialized.")


async def _create_not_ready(_connection: RpcConnection, _params: WatchCreateParams) -> WatchView:
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Commerce watch handler not initialized.")


async def _toggle_not_ready(
    _connection: RpcConnection, _params: WatchToggleParams
) -> WatchToggleResult:
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Commerce watch toggle handler not initialized.")


async def _delete_not_ready(
    _connection: RpcConnection, _params: WatchDeleteParams
) -> WatchDeleteResult:
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Commerce watch delete handler not initialized.")


async def _delivery_not_ready(
    _connection: RpcConnection, _params: DeliveryUpsertParams
) -> DeliveryUpsertResult:
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Commerce delivery handler not initialized.")


COMMERCE_ANSWERS = (
    rpc("commerce.list", _list_not_ready, "List live deliveries, watches, and monthly savings."),
    rpc(
        "commerce.watch_create",
        _create_not_ready,
        "Create a price, restock, reorder, or trial watch.",
    ),
    rpc("commerce.watch_toggle", _toggle_not_ready, "Pause or resume a commerce watch."),
    rpc("commerce.watch_delete", _delete_not_ready, "Delete a commerce watch."),
    rpc(
        "commerce.delivery_upsert",
        _delivery_not_ready,
        "Record or fold a delivery tracking update.",
    ),
)
