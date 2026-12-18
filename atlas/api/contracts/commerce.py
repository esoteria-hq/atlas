"""Shopping cart, live shipment tracking, and commerce watches over /ws."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.info_cards import ShipmentStage
from atlas.api.contracts.request_keys import Keyed

# Lifecycle of an item kept in a session's 14-day in-chat cart.
type CartItemStatus = Literal["active", "checking_out", "ordered", "removed"]
# Kind of background commerce rule tracked in Routines and Needs you.
type CommerceWatchKind = Literal["price_drop", "restock", "buy_then", "subscription_trial"]
# Operational status of a commerce watch or bounded Buy then rule.
type CommerceWatchStatus = Literal[
    "active", "paused", "paused_over_ceiling", "triggered", "completed", "expired"
]


class CartItem(BaseModel):
    """One item kept in a session's 14-day store-grouped shopping cart."""

    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    store_name: str
    store_domain: str
    product_name: str
    variant_label: str = ""
    product_url: str
    unit_price_minor: int
    currency: str = "USD"
    price_display: str
    original_price_minor: int = 0
    savings_display: str = ""
    quantity: int = Field(default=1, ge=1)
    line_total_display: str = ""
    image_data_url: str = ""
    status: CartItemStatus = "active"
    created_at: float = 0.0
    updated_at: float = 0.0
    expires_at: float = 0.0
    days_remaining: int = 14


class CartStoreGroup(BaseModel):
    """Items grouped by store for clean single-merchant checkout."""

    model_config = ConfigDict(extra="forbid")

    store_name: str
    store_domain: str
    item_count: int
    subtotal_minor: int
    currency: str = "USD"
    subtotal_display: str
    checking_out: bool = False
    items: list[CartItem] = Field(default_factory=list[CartItem])


class CartListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)


class CartListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    total_count: int
    groups: list[CartStoreGroup]


class CartAddParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)
    store_name: str = Field(min_length=1, max_length=120)
    store_domain: str = Field(min_length=1, max_length=160)
    product_name: str = Field(min_length=1, max_length=300)
    variant_label: str = Field(default="", max_length=160)
    product_url: str = Field(min_length=1, max_length=2000)
    unit_price_minor: int = Field(ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    quantity: int = Field(default=1, ge=1, le=99)
    original_price_minor: int = Field(default=0, ge=0)
    image_data_url: str = ""


class CartUpdateParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(min_length=1)
    quantity: int = Field(ge=0, le=99)


class CartRemoveParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(min_length=1)


class CartClearParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)
    store_domain: str = ""


class CartCheckoutParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)
    store_domain: str = Field(min_length=1)
    cancel: bool = False


class CartCheckoutResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cart: CartListResult
    prompt: str = ""


class CartChangedPayload(BaseModel):
    """Broadcast when a session's in-chat cart adds, updates, removes, or clears items."""

    model_config = ConfigDict(extra="forbid")

    cart: CartListResult


class DeliveryView(BaseModel):
    """One live shipment shown on Routines with 4-stage state and folded scan history."""

    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str = ""
    routine_id: str = ""
    merchant: str
    order_number: str
    item_summary: str
    carrier: str
    tracking_url: str
    stage: ShipmentStage
    status_headline: str
    arrival_text: str = ""
    latest_scan: str = ""
    previous_updates: list[str] = Field(default_factory=list[str])
    superseded_count: int = 0
    created_at: float = 0.0
    updated_at: float = 0.0


class WatchView(BaseModel):
    """One active or paused commerce watch (price drop, restock, Buy then, or trial)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str = ""
    routine_id: str = ""
    kind: CommerceWatchKind
    title: str
    merchant: str
    product_url: str
    target_price_minor: int = 0
    current_price_minor: int = 0
    ceiling_price_minor: int = 0
    currency: str = "USD"
    target_display: str = ""
    current_display: str = ""
    ceiling_display: str = ""
    savings_minor: int = 0
    savings_display: str = ""
    seller_lock: str = ""
    payment_card_id: str = ""
    renew_at: float = 0.0
    status: CommerceWatchStatus = "active"
    last_checked_at: float = 0.0
    last_note: str = ""
    expires_at: float = 0.0
    created_at: float = 0.0
    updated_at: float = 0.0


class CommerceListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = ""


class CommerceListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deliveries: list[DeliveryView]
    watches: list[WatchView]
    monthly_savings_minor: int = 0
    monthly_savings_display: str = "$0.00"


class WatchCreateParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    kind: CommerceWatchKind
    title: str = Field(min_length=1, max_length=240)
    merchant: str = Field(min_length=1, max_length=120)
    product_url: str = Field(min_length=1, max_length=2000)
    session_id: str = ""
    routine_id: str = ""
    target_price_minor: int = Field(default=0, ge=0)
    current_price_minor: int = Field(default=0, ge=0)
    ceiling_price_minor: int = Field(default=0, ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    savings_minor: int = Field(default=0, ge=0)
    seller_lock: str = ""
    payment_card_id: str = ""
    renew_at: float = 0.0
    expires_at: float = 0.0
    last_note: str = ""


class WatchToggleParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    watch_id: str = Field(min_length=1)
    active: bool


class WatchToggleResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    watch: WatchView


class WatchDeleteParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    watch_id: str = Field(min_length=1)


class WatchDeleteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deleted: str


class DeliveryUpsertParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    merchant: str = Field(min_length=1, max_length=120)
    order_number: str = Field(min_length=1, max_length=120)
    item_summary: str = Field(min_length=1, max_length=300)
    carrier: str = Field(min_length=1, max_length=80)
    tracking_url: str = Field(min_length=1, max_length=2000)
    stage: ShipmentStage
    status_headline: str = Field(min_length=1, max_length=200)
    arrival_text: str = ""
    latest_scan: str = ""
    session_id: str = ""
    routine_id: str = ""


class DeliveryUpsertResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery: DeliveryView
    folded_previous: bool = False


class CommerceChangedPayload(BaseModel):
    """Broadcast when deliveries, watches, or monthly savings change."""

    model_config = ConfigDict(extra="forbid")

    state: CommerceListResult
