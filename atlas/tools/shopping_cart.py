"""Commerce chat & routines tools: 14-day cart management, live delivery tracking, watches, and
verified spend/savings logging."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from atlas.store import commerce_tracking, sessions, shopping_cart
from atlas.store.commerce_tracking import (
    CommerceWatchKind,
    DeliveryInput,
    ShipmentStage,
    SpendEventInput,
    SpendEventKind,
    WatchInput,
    format_minor,
)
from atlas.store.db import transaction
from atlas.store.shopping_cart import CartItemInput, NoSuchCartItem, validate_image_data_url
from atlas.tools.registry import (
    Effects,
    EmptyParams,
    InARun,
    Step,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
    typed_handler,
)

type _ImageDataUrl = Annotated[
    str,
    AfterValidator(validate_image_data_url),
    Field(
        description=(
            "Optional product thumbnail as a base64 png, jpeg, or webp data URL (<= 200 KB); "
            "http, https, and svg URLs are refused."
        )
    ),
]


class AddToCartParams(BaseModel):
    """Parameters for adding or incrementing an item in the 14-day persistent cart."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    store_name: str = Field(min_length=1, description="Store display name, e.g. Fellow.")
    store_domain: str = Field(
        min_length=1,
        description="Merchant hostname without scheme, e.g. fellowproducts.com.",
    )
    product_name: str = Field(min_length=1, description="Exact product title from the page.")
    variant_label: str = Field(
        default="",
        description="Option such as color or size, or empty string if none.",
    )
    product_url: str = Field(min_length=1, description="Exact http or https product page URL.")
    unit_price_minor: int = Field(
        ge=0, description="Current unit price in minor units (cents for USD)."
    )
    original_price_minor: int = Field(
        default=0,
        ge=0,
        description="Original pre-discount unit price in minor units, or 0.",
    )
    currency: str = Field(
        default="USD",
        min_length=3,
        max_length=3,
        description="Three-letter ISO currency code such as USD or EUR.",
    )
    quantity: int = Field(default=1, ge=1, description="Positive quantity to add or merge.")
    image_data_url: _ImageDataUrl = ""


class RemoveFromCartParams(BaseModel):
    """Parameters for removing one item, clearing a store group, or clearing the session cart."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    item_id: str = Field(
        default="",
        description="Specific cart item id to remove, or empty when clearing a store/cart.",
    )
    store_domain: str = Field(
        default="",
        description="Store domain whose items should be cleared when item_id is empty.",
    )
    clear_all: bool = Field(
        default=False,
        description="Set true to empty the entire session cart when no item_id or domain is set.",
    )


class UpsertDeliveryTrackerParams(BaseModel):
    """Parameters for recording or folding a 4-stage live package delivery update."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    merchant: str = Field(min_length=1, description="Merchant name, e.g. Breville.")
    order_number: str = Field(min_length=1, description="Order number or tracking reference.")
    item_summary: str = Field(min_length=1, description="Short summary of items in the shipment.")
    carrier: str = Field(min_length=1, description="Shipping carrier such as UPS, FedEx, or USPS.")
    tracking_url: str = Field(min_length=1, description="http or https carrier tracking page URL.")
    stage: ShipmentStage = Field(
        description=(
            "Normalized stage: ordered, shipped, out_for_delivery, delivered, delayed, "
            "or cancelled."
        )
    )
    status_headline: str = Field(min_length=1, description="Current status line from tracking.")
    arrival_text: str = Field(
        default="",
        description="Estimated arrival window as shown, or empty string.",
    )
    latest_scan: str = Field(
        default="",
        description="Latest carrier location and timestamp scan, or empty string.",
    )
    routine_id: str = Field(
        default="",
        description="Optional routine id when updated by a standing routine.",
    )


class CreateCommerceWatchParams(BaseModel):
    """Parameters for creating a price-drop, restock, Buy then ceiling, or trial watch."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: CommerceWatchKind = Field(
        description="Watch kind: price_drop, restock, buy_then, or subscription_trial."
    )
    title: str = Field(min_length=1, description="Product or subscription name being watched.")
    merchant: str = Field(min_length=1, description="Store or subscription provider name.")
    product_url: str = Field(min_length=1, description="http or https URL to monitor.")
    target_price_minor: int = Field(
        default=0,
        ge=0,
        description="Target price threshold in minor units (cents), or 0.",
    )
    current_price_minor: int = Field(
        default=0,
        ge=0,
        description="Currently observed price in minor units, or 0.",
    )
    ceiling_price_minor: int = Field(
        default=0,
        ge=0,
        description="Hard maximum price limit in minor units; required > 0 for buy_then.",
    )
    currency: str = Field(
        default="USD",
        min_length=3,
        max_length=3,
        description="Three-letter ISO currency code such as USD or EUR.",
    )
    savings_minor: int = Field(
        default=0,
        ge=0,
        description="Expected savings in minor units if triggered, or 0.",
    )
    seller_lock: str = Field(
        default="",
        description="Required merchant/seller lock for buy_then watches, or empty string.",
    )
    payment_card_id: str = Field(
        default="",
        description="Optional Vault payment card entry id authorized for buy_then.",
    )
    renew_at: float = Field(
        default=0.0,
        ge=0.0,
        description="Trial renewal timestamp in Unix seconds for subscription_trial, or 0.",
    )
    expires_at: float = Field(
        default=0.0,
        ge=0.0,
        description="Watch expiry timestamp in Unix seconds, or 0 for no expiry.",
    )
    last_note: str = Field(
        default="",
        description="Optional short note explaining the watch threshold or rule.",
    )
    routine_id: str = Field(
        default="",
        description="Optional routine id linked to this watch.",
    )


class RecordCommerceSavingParams(BaseModel):
    """Parameters for recording a verified spend or savings event to the monthly ledger."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: SpendEventKind = Field(
        description=(
            "Ledger kind: order, promo_code, cheaper_store, direct_booking, price_match, "
            "subscription_cancel, or refund."
        )
    )
    merchant: str = Field(min_length=1, description="Merchant or booking provider name.")
    item: str = Field(
        min_length=1,
        description="Short summary of the order, code, or price difference.",
    )
    amount_minor: int = Field(
        ge=0,
        description="Verified spend or savings amount in minor units (cents for USD).",
    )
    currency: str = Field(
        default="USD",
        min_length=3,
        max_length=3,
        description="Three-letter ISO currency code such as USD or EUR.",
    )
    order_number: str = Field(
        default="",
        description="Optional merchant order or booking confirmation code.",
    )
    proof_url: str = Field(
        default="",
        description="Optional http or https receipt or price-comparison proof URL.",
    )
    approval_id: str = Field(
        default="",
        description="Optional approval card id associated with this purchase.",
    )


def _add_to_cart(params: AddToCartParams, context: ToolContext) -> str:
    now = context.clock().timestamp()
    try:
        with transaction(context.database):
            if sessions.find_session(context.database, context.session_id) is None:
                sessions.create_session(
                    context.database, context.session_id, source="chat", model="", now=now
                )
            added = shopping_cart.add_item(
                context.database,
                CartItemInput(
                    session_id=context.session_id,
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
            snapshot = shopping_cart.list_cart(context.database, context.session_id, now=now)
    except ValueError as error:
        return tool_error(str(error))
    return json.dumps(
        {"added_item_id": added.id, "cart": asdict(snapshot)},
        ensure_ascii=False,
    )


def _view_cart(_params: EmptyParams, context: ToolContext) -> str:
    now = context.clock().timestamp()
    with transaction(context.database):
        snapshot = shopping_cart.list_cart(context.database, context.session_id, now=now)
    return json.dumps(asdict(snapshot), ensure_ascii=False)


def _remove_from_cart(params: RemoveFromCartParams, context: ToolContext) -> str:
    now = context.clock().timestamp()
    try:
        with transaction(context.database):
            if params.item_id:
                snapshot = shopping_cart.remove_item(context.database, params.item_id, now=now)
            elif params.store_domain:
                snapshot = shopping_cart.clear_cart(
                    context.database, context.session_id, store_domain=params.store_domain, now=now
                )
            elif params.clear_all:
                snapshot = shopping_cart.clear_cart(context.database, context.session_id, now=now)
            else:
                return tool_error("Pass item_id, store_domain, or clear_all=true.")
    except (NoSuchCartItem, ValueError) as error:
        return tool_error(str(error))
    return json.dumps(asdict(snapshot), ensure_ascii=False)


def _upsert_delivery_tracker(params: UpsertDeliveryTrackerParams, context: ToolContext) -> str:
    now = context.clock().timestamp()
    try:
        with transaction(context.database):
            outcome = commerce_tracking.upsert_delivery(
                context.database,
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
                    session_id=context.session_id,
                    routine_id=params.routine_id,
                ),
                now=now,
            )
    except ValueError as error:
        return tool_error(str(error))
    return json.dumps(
        {"folded_previous": outcome.folded_previous, "delivery": asdict(outcome.delivery)},
        ensure_ascii=False,
    )


def _create_commerce_watch(params: CreateCommerceWatchParams, context: ToolContext) -> str:
    now = context.clock().timestamp()
    try:
        with transaction(context.database):
            watch = commerce_tracking.create_watch(
                context.database,
                WatchInput(
                    kind=params.kind,
                    title=params.title,
                    merchant=params.merchant,
                    product_url=params.product_url,
                    session_id=context.session_id,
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
        return tool_error(str(error))
    return json.dumps({"watch": asdict(watch)}, ensure_ascii=False)


def _record_commerce_saving(params: RecordCommerceSavingParams, context: ToolContext) -> str:
    now = context.clock().timestamp()
    try:
        with transaction(context.database):
            event = commerce_tracking.record_spend_event(
                context.database,
                SpendEventInput(
                    kind=params.kind,
                    merchant=params.merchant,
                    item=params.item,
                    amount_minor=params.amount_minor,
                    currency=params.currency,
                    order_number=params.order_number,
                    proof_url=params.proof_url,
                    approval_id=params.approval_id,
                ),
                now=now,
            )
            monthly_minor = commerce_tracking.monthly_savings_minor(context.database, now=now)
    except ValueError as error:
        return tool_error(str(error))
    return json.dumps(
        {
            "event": asdict(event),
            "monthly_savings_minor": monthly_minor,
            "monthly_savings_display": format_minor(monthly_minor, event.currency),
        },
        ensure_ascii=False,
    )


register(
    "AddToCart",
    schema_from_model(
        "Add a product variant to this chat's 14-day persistent store-grouped shopping cart, "
        "merging matching product URL and variant labels cleanly. Not for checking out or charging "
        "a payment card (use RequestCardPurchase or guide checkout instead). Returns the added "
        "item id and updated store-grouped cart snapshot.",
        AddToCartParams,
    ),
    typed_handler(AddToCartParams, _add_to_cart),
    namespace="atlas",
    step=Step(("add", "to the cart")),
    effects=Effects(acts=True),
    in_a_run=InARun(progress=True, keeps_records=True),
)

register(
    "ViewCart",
    schema_from_model(
        "Read all non-expired items in this chat session's 14-day persistent store-grouped cart, "
        "automatically pruning entries past their 14-day TTL. Not for viewing placed order "
        "shipments (check commerce deliveries instead). Returns store groups, subtotals, savings, "
        "and remaining days.",
        EmptyParams,
    ),
    typed_handler(EmptyParams, _view_cart),
    namespace="atlas",
    step=Step(("list", "items in the cart")),
)

register(
    "RemoveFromCart",
    schema_from_model(
        "Remove a specific item id, clear one store domain group, or clear the entire session "
        "cart. Not for cancelling an already placed merchant order (handle returns or "
        "cancellations with the store instead). Returns the updated store-grouped cart snapshot.",
        RemoveFromCartParams,
    ),
    typed_handler(RemoveFromCartParams, _remove_from_cart),
    namespace="atlas",
    step=Step(("remove", "from the cart")),
    effects=Effects(acts=True),
    in_a_run=InARun(progress=True, keeps_records=True),
)

register(
    "UpsertDeliveryTracker",
    schema_from_model(
        "Create or update a persistent 4-stage package delivery tracker keyed by merchant and "
        "order number, folding superseded headlines or carrier scans into prior updates without "
        "duplicating rows. Not for rendering a transient chat shipment card alone (use "
        "ShowInfoCards too). Returns whether prior updates were folded and the delivery record.",
        UpsertDeliveryTrackerParams,
    ),
    typed_handler(UpsertDeliveryTrackerParams, _upsert_delivery_tracker),
    namespace="atlas",
    step=Step(("update", "delivery tracker")),
    effects=Effects(acts=True),
    in_a_run=InARun(progress=True, keeps_records=True),
)

register(
    "CreateCommerceWatch",
    schema_from_model(
        "Save a price-drop, restock, Buy then auto-purchase ceiling, or subscription-trial "
        "cancellation watch under Routines. Enforces a hard ceiling_price_minor for buy_then "
        "watches so price jumps pause for Needs you instead of ordering. Not for immediate "
        "checkout (add to cart or purchase directly instead). Returns the saved watch record.",
        CreateCommerceWatchParams,
    ),
    typed_handler(CreateCommerceWatchParams, _create_commerce_watch),
    namespace="atlas",
    step=Step(("save", "a commerce watch")),
    effects=Effects(acts=True),
    in_a_run=InARun(progress=True, keeps_records=True),
)

register(
    "RecordCommerceSaving",
    schema_from_model(
        "Log a verified spend or saving (promo_code, cheaper_store, direct_booking, price_match, "
        "subscription_cancel, or refund) in the monthly commerce spend ledger. Not for tracking "
        "package scans (use UpsertDeliveryTracker instead). Returns the saved entry and updated "
        "monthly savings display.",
        RecordCommerceSavingParams,
    ),
    typed_handler(RecordCommerceSavingParams, _record_commerce_saving),
    namespace="atlas",
    step=Step(("record", "commerce saving")),
    effects=Effects(acts=True),
    in_a_run=InARun(progress=True, keeps_records=True),
)
