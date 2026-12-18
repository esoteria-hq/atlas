"""Shopping cart /ws RPC handlers (`cart.list`, `cart.add`, `cart.update`, `cart.remove`,
`cart.clear`, `cart.checkout`)."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from atlas.api.contracts.commerce import (
    CartAddParams,
    CartChangedPayload,
    CartCheckoutParams,
    CartCheckoutResult,
    CartClearParams,
    CartListParams,
    CartListResult,
    CartRemoveParams,
    CartUpdateParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import after_the_answer, rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import sessions, shopping_cart
from atlas.store.db import transaction
from atlas.store.shopping_cart import CartItemInput, CartSnapshot, NoSuchCartItem

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _to_cart_result(snapshot: CartSnapshot) -> CartListResult:
    return CartListResult.model_validate(snapshot, from_attributes=True)


def _broadcast_cart(connection: RpcConnection, cart: CartListResult) -> None:
    after_the_answer(partial(connection.sessions.tell_every_client, CartChangedPayload(cart=cart)))


def _checkout_prompt(cart: CartListResult, store_domain: str) -> str:
    domain = store_domain.strip().lower()
    group = next((entry for entry in cart.groups if entry.store_domain == domain), None)
    if group is None or not group.items:
        return ""
    items_summary = ", ".join(
        f"{item.quantity}x {item.product_name}"
        + (f" ({item.variant_label})" if item.variant_label else "")
        for item in group.items
    )
    return f"Please check out my cart for {group.store_name} ({items_summary})"


async def _cart_list(connection: RpcConnection, params: CartListParams) -> CartListResult:
    return _to_cart_result(
        shopping_cart.list_cart(connection.database, params.session_id, now=connection.now())
    )


async def _cart_add(connection: RpcConnection, params: CartAddParams) -> CartListResult:
    stored = sessions.find_session(connection.database, params.session_id)
    if stored is None and connection.sessions.get(params.session_id) is None:
        raise RpcError(RpcErrorCode.SESSION_NOT_FOUND, f"No session {params.session_id!r}.")
    now = connection.now()
    try:
        with transaction(connection.database):
            if stored is None:
                sessions.create_session(
                    connection.database, params.session_id, source="chat", model="", now=now
                )
            shopping_cart.add_item(
                connection.database,
                CartItemInput(
                    session_id=params.session_id,
                    store_name=params.store_name,
                    store_domain=params.store_domain,
                    product_name=params.product_name,
                    variant_label=params.variant_label,
                    product_url=params.product_url,
                    unit_price_minor=params.unit_price_minor,
                    currency=params.currency,
                    original_price_minor=params.original_price_minor,
                    quantity=params.quantity,
                    image_data_url=params.image_data_url,
                ),
                now=now,
            )
            cart = _to_cart_result(
                shopping_cart.list_cart(connection.database, params.session_id, now=now)
            )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    _broadcast_cart(connection, cart)
    return cart


async def _cart_update(connection: RpcConnection, params: CartUpdateParams) -> CartListResult:
    try:
        with transaction(connection.database):
            snapshot = shopping_cart.update_quantity(
                connection.database, params.item_id, params.quantity, now=connection.now()
            )
    except (NoSuchCartItem, ValueError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    cart = _to_cart_result(snapshot)
    _broadcast_cart(connection, cart)
    return cart


async def _cart_remove(connection: RpcConnection, params: CartRemoveParams) -> CartListResult:
    try:
        with transaction(connection.database):
            snapshot = shopping_cart.remove_item(
                connection.database, params.item_id, now=connection.now()
            )
    except NoSuchCartItem as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    cart = _to_cart_result(snapshot)
    _broadcast_cart(connection, cart)
    return cart


async def _cart_clear(connection: RpcConnection, params: CartClearParams) -> CartListResult:
    try:
        with transaction(connection.database):
            snapshot = shopping_cart.clear_cart(
                connection.database,
                params.session_id,
                store_domain=params.store_domain,
                now=connection.now(),
            )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    cart = _to_cart_result(snapshot)
    _broadcast_cart(connection, cart)
    return cart


async def _cart_checkout(
    connection: RpcConnection, params: CartCheckoutParams
) -> CartCheckoutResult:
    state = "active" if params.cancel else "checking_out"
    try:
        with transaction(connection.database):
            snapshot = shopping_cart.set_checkout_state(
                connection.database,
                params.session_id,
                params.store_domain,
                state=state,
                now=connection.now(),
            )
    except (NoSuchCartItem, ValueError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    cart = _to_cart_result(snapshot)
    _broadcast_cart(connection, cart)
    prompt = "" if params.cancel else _checkout_prompt(cart, params.store_domain)
    return CartCheckoutResult(cart=cart, prompt=prompt)


CART_ANSWERS = (
    rpc("cart.list", _cart_list, "List active items grouped by store for one chat session."),
    rpc("cart.add", _cart_add, "Add a product variant to the 14-day persistent chat cart."),
    rpc("cart.update", _cart_update, "Update quantity for an existing cart item."),
    rpc("cart.remove", _cart_remove, "Remove one item from the chat cart."),
    rpc("cart.clear", _cart_clear, "Clear all cart items or a single store group."),
    rpc("cart.checkout", _cart_checkout, "Start or cancel store checkout from the cart."),
)
