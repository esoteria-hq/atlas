"""Shopping cart /ws RPC handlers (`cart.list`, `cart.add`, `cart.update`, `cart.remove`,
`cart.clear`, `cart.checkout`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.commerce import (
    CartAddParams,
    CartCheckoutParams,
    CartCheckoutResult,
    CartClearParams,
    CartListParams,
    CartListResult,
    CartRemoveParams,
    CartUpdateParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def _cart_list(_connection: RpcConnection, _params: CartListParams) -> CartListResult:
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Shopping cart handler not initialized.")


async def _cart_add(_connection: RpcConnection, _params: CartAddParams) -> CartListResult:
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Shopping cart add handler not initialized.")


async def _cart_update(_connection: RpcConnection, _params: CartUpdateParams) -> CartListResult:
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Shopping cart update handler not initialized.")


async def _cart_remove(_connection: RpcConnection, _params: CartRemoveParams) -> CartListResult:
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Shopping cart remove handler not initialized.")


async def _cart_clear(_connection: RpcConnection, _params: CartClearParams) -> CartListResult:
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Shopping cart clear handler not initialized.")


async def _cart_checkout(
    _connection: RpcConnection, _params: CartCheckoutParams
) -> CartCheckoutResult:
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Shopping cart checkout handler not initialized.")


CART_ANSWERS = (
    rpc("cart.list", _cart_list, "List active items grouped by store for one chat session."),
    rpc("cart.add", _cart_add, "Add a product variant to the 14-day persistent chat cart."),
    rpc("cart.update", _cart_update, "Update quantity for an existing cart item."),
    rpc("cart.remove", _cart_remove, "Remove one item from the chat cart."),
    rpc("cart.clear", _cart_clear, "Clear all cart items or a single store group."),
    rpc("cart.checkout", _cart_checkout, "Start or cancel store checkout from the cart."),
)
