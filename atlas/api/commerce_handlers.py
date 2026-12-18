"""Commerce delivery and watch /ws RPC handlers (`commerce.list`, `commerce.watch_create`,
`commerce.watch_toggle`, `commerce.watch_delete`, `commerce.delivery_upsert`)."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from atlas.api.contracts.commerce import (
    CommerceChangedPayload,
    CommerceListParams,
    CommerceListResult,
    DeliveryUpsertParams,
    DeliveryUpsertResult,
    DeliveryView,
    WatchCreateParams,
    WatchDeleteParams,
    WatchDeleteResult,
    WatchToggleParams,
    WatchToggleResult,
    WatchView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import after_the_answer, rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import commerce_tracking
from atlas.store.commerce_tracking import CommerceState, DeliveryInput, NoSuchWatch, WatchInput
from atlas.store.db import transaction

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _to_commerce_result(state: CommerceState) -> CommerceListResult:
    return CommerceListResult.model_validate(state, from_attributes=True)


def _broadcast_commerce(connection: RpcConnection, now: float) -> None:
    state = _to_commerce_result(commerce_tracking.list_state(connection.database, now=now))
    after_the_answer(
        partial(connection.sessions.tell_every_client, CommerceChangedPayload(state=state))
    )


async def _commerce_list(
    connection: RpcConnection, params: CommerceListParams
) -> CommerceListResult:
    return _to_commerce_result(
        commerce_tracking.list_state(
            connection.database, session_id=params.session_id, now=connection.now()
        )
    )


async def _watch_create(connection: RpcConnection, params: WatchCreateParams) -> WatchView:
    now = connection.now()
    try:
        with transaction(connection.database):
            created = commerce_tracking.create_watch(
                connection.database,
                WatchInput(
                    kind=params.kind,
                    title=params.title,
                    merchant=params.merchant,
                    product_url=params.product_url,
                    session_id=params.session_id,
                    routine_id=params.routine_id,
                    target_price_minor=params.target_price_minor,
                    current_price_minor=params.current_price_minor,
                    ceiling_price_minor=params.ceiling_price_minor,
                    currency=params.currency,
                    savings_minor=params.savings_minor,
                    seller_lock=params.seller_lock,
                    payment_card_id=params.payment_card_id,
                    renew_at=params.renew_at,
                    expires_at=params.expires_at,
                    last_note=params.last_note,
                ),
                now=now,
            )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    _broadcast_commerce(connection, now)
    return WatchView.model_validate(created, from_attributes=True)


async def _watch_toggle(connection: RpcConnection, params: WatchToggleParams) -> WatchToggleResult:
    now = connection.now()
    try:
        with transaction(connection.database):
            watch = commerce_tracking.toggle_watch(
                connection.database, params.watch_id, active=params.active, now=now
            )
    except (NoSuchWatch, ValueError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    _broadcast_commerce(connection, now)
    return WatchToggleResult(watch=WatchView.model_validate(watch, from_attributes=True))


async def _watch_delete(connection: RpcConnection, params: WatchDeleteParams) -> WatchDeleteResult:
    now = connection.now()
    try:
        with transaction(connection.database):
            deleted = commerce_tracking.delete_watch(connection.database, params.watch_id)
    except NoSuchWatch as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    _broadcast_commerce(connection, now)
    return WatchDeleteResult(deleted=deleted)


async def _delivery_upsert(
    connection: RpcConnection, params: DeliveryUpsertParams
) -> DeliveryUpsertResult:
    now = connection.now()
    try:
        with transaction(connection.database):
            outcome = commerce_tracking.upsert_delivery(
                connection.database,
                DeliveryInput(
                    merchant=params.merchant,
                    order_number=params.order_number,
                    item_summary=params.item_summary,
                    carrier=params.carrier,
                    tracking_url=params.tracking_url,
                    stage=params.stage,
                    status_headline=params.status_headline,
                    arrival_text=params.arrival_text,
                    latest_scan=params.latest_scan,
                    session_id=params.session_id,
                    routine_id=params.routine_id,
                ),
                now=now,
            )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    _broadcast_commerce(connection, now)
    return DeliveryUpsertResult(
        delivery=DeliveryView.model_validate(outcome.delivery, from_attributes=True),
        folded_previous=outcome.folded_previous,
    )


COMMERCE_ANSWERS = (
    rpc("commerce.list", _commerce_list, "List live deliveries, watches, and monthly savings."),
    rpc(
        "commerce.watch_create",
        _watch_create,
        "Create a price, restock, reorder, or trial watch.",
    ),
    rpc("commerce.watch_toggle", _watch_toggle, "Pause or resume a commerce watch."),
    rpc("commerce.watch_delete", _watch_delete, "Delete a commerce watch."),
    rpc(
        "commerce.delivery_upsert",
        _delivery_upsert,
        "Record or fold a delivery tracking update.",
    ),
)
