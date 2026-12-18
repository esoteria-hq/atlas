"""`ShowInfoCards`: a product, place, flight, hotel, reservation, event, or shipment tracking page,
shown as cards under Atlas's reply in a chat. Nothing to approve; each card opens the web page it
came from. The call records nothing of its own: a call that worked is its cards, read back from its
arguments for the step's `tool.complete` and the stored reply (`api/history.py`), as `ask_user`'s
questions are. A headline is no longer one of them: the tool that found the story gives its card
an id, which SendToUser lists (`info_card_ids`; docs/adr/2026-11-07-info-cards-show-by-id.md); an
older chat's headlines are still read back (`cards_shown`)."""

import json
from typing import Annotated, Literal, cast
from urllib.parse import urlsplit

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from atlas.store.shopping_cart import validate_image_data_url
from atlas.tools.registry import (
    JsonObject,
    ToolContext,
    invalid_arguments,
    register,
    tool_error,
)
from atlas.tools.toolsets import SHOW_INFO_CARDS

_MOST_CARDS = 10
_MOST_SHOWTIMES = 96
_MOST_HOTEL_PHOTOS = 12
_MOST_SPEND_FILTERS = 5
_MAX_PHOTO_DATA_URI = 200_000
_MAX_PHOTO_LABEL = 300


def _currency_code(value: str) -> str:
    code = value.strip().upper()
    if len(code) != 3 or not (code.isascii() and code.isalpha()):
        raise ValueError("currency must be a 3-letter ISO 4217 code such as USD or EUR")
    return code


def _none(value: object) -> bool:
    return value is None


def _web_page(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(
            "must be the http or https address of the web page you read it on, as you read it"
        )
    return url


def _optional_web_page(url: str) -> str:
    return _web_page(url) if url else ""


def _hotel_photo(value: str) -> str:
    trimmed = value.strip()
    if not trimmed:
        raise ValueError("photo caption or data:image/ preview must not be empty")
    lowered = trimmed.lower()
    if lowered.startswith(("http://", "https://", "//")):
        raise ValueError(
            "hotel photos cannot be remote http/https URLs; use a text caption or data:image/ "
            "preview"
        )
    if lowered.startswith("data:image/"):
        if len(trimmed) > _MAX_PHOTO_DATA_URI:
            raise ValueError("data:image/ preview exceeds size limit")
        return trimmed
    if lowered.startswith(("data:", "javascript:", "file:")):
        raise ValueError("hotel photos must be text captions or data:image/ previews")
    if len(trimmed) > _MAX_PHOTO_LABEL:
        raise ValueError(f"photo caption must be at most {_MAX_PHOTO_LABEL} characters")
    return trimmed


type _Url = Annotated[
    str,
    AfterValidator(_web_page),
    Field(max_length=2000, description="The web page you read it on, as you read it."),
]
type _OptionalUrl = Annotated[
    str,
    AfterValidator(_optional_web_page),
    Field(max_length=2000, description="Optional http or https web page URL."),
]
type _ImageDataUrl = Annotated[
    str,
    AfterValidator(validate_image_data_url),
    Field(
        description=(
            "Optional base64 data URL (image/png, image/jpeg, or image/webp, <= 200 KB); "
            "http, https, and svg URLs are rejected."
        )
    ),
]
type _Words = Annotated[str, Field(min_length=1, max_length=300)]
type _Currency = Annotated[
    str,
    AfterValidator(_currency_code),
    Field(
        min_length=3, max_length=3, description="3-letter ISO 4217 currency code (e.g. USD, EUR)."
    ),
]
type _Synopsis = Annotated[str, Field(min_length=1, max_length=600)]
type _HotelPhoto = Annotated[
    str,
    AfterValidator(_hotel_photo),
    Field(description="Short text photo caption or inline data:image/ preview; never remote URLs."),
]


class _Card(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class GeoPoint(_Card):
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False, description="Latitude (-90 to 90).")
    lng: float = Field(ge=-180, le=180, allow_inf_nan=False, description="Longitude (-180 to 180).")


class PlaceDetail(_Card):
    coordinates: GeoPoint | None = Field(default=None, description="Map pin coordinates.")
    address: _Words | None = Field(default=None, description="Full street address.")
    phone: _Words | None = Field(default=None, description="Contact phone number.")
    open_now: bool | None = Field(default=None, description="Whether currently open.")
    hours: list[_Words] = Field(
        default_factory=list[str], max_length=14, description="Weekly opening hours lines."
    )


class FlightFare(_Card):
    summary: _Words = Field(description="Fare class or cabin summary: Main Cabin.")
    carry_on: _Words | None = Field(default=None, description="Carry-on baggage allowance.")
    change_fee: _Words | None = Field(default=None, description="Change fee policy.")
    refund_policy: _Words | None = Field(default=None, description="Refund policy.")
    void_window: _Words | None = Field(default=None, description="Free void window.")


class FlightBookingRef(_Card):
    offer_id: _Words = Field(description="Provider offer identifier.")
    booking_ref: _Words | None = Field(default=None, description="Airline booking reference.")
    voidable: bool = Field(default=False, description="Whether this fare has a free void window.")
    bookable: bool = Field(default=True, description="Whether this offer can currently be booked.")


class HotelStay(_Card):
    total_price: _Words = Field(description="Total stay cost including taxes/fees: $620 total.")
    nights: int = Field(ge=1, le=365, description="Number of nights in the stay.")
    cancellation: _Words | None = Field(default=None, description="Cancellation policy.")
    rebook_savings: _Words | None = Field(
        default=None, description="Savings available by rebooking at a lower rate."
    )
    photos: list[_HotelPhoto] = Field(
        default_factory=list[str],
        max_length=_MOST_HOTEL_PHOTOS,
        description="Up to 12 text captions or inline data:image/ previews (no remote URLs).",
    )


class DiningSlots(_Card):
    party_size: int = Field(ge=1, le=50, description="Number of guests in the party.")
    platform: _Words | None = Field(default=None, description="Booking platform: Resy, OpenTable.")
    slots: list[_Words] = Field(
        default_factory=list[str], max_length=24, description="Available seating times."
    )


class EventShowtime(_Card):
    time: _Words = Field(description="Showtime label: 7:15 PM.")
    format: _Words | None = Field(default=None, description="Format or tier: IMAX, 3D, Floor.")
    booking_url: _Url | None = Field(
        default=None, description="Direct ticketing web page for this showtime."
    )


class Headline(_Card):
    kind: Literal["headline"]
    title: _Words
    source: _Words = Field(description="Who published it: TechCrunch, Hacker News, r/sales.")
    url: _Url
    published_at: AwareDatetime | None = Field(
        default=None, description="When it was published, ISO 8601 with its offset, if known."
    )
    why: _Words | None = Field(
        default=None,
        description="Why it matters to the user, from what you read: Acme is in your pipeline "
        "($22,500).",
    )


class ProductVariant(_Card):
    """Selectable product option (color, size, finish) shown on a rich product card."""

    label: _Words = Field(description="Option label as the page shows it: Matte Black.")
    color_hex: str = Field(default="", description="Optional hex color swatch, e.g. #18181B.")
    price: str = Field(default="", description="Optional price for this option as shown.")
    in_stock: bool = Field(default=True, description="Whether this option is in stock.")
    url: _OptionalUrl = ""
    image_data_url: _ImageDataUrl = ""


class ProductOffer(_Card):
    """One store's price, shipping estimate, and page link for multi-store comparison."""

    seller: _Words = Field(description="Store or seller name: Fellow.")
    price: _Words = Field(description="Offer price as the page shows it: $195.00.")
    delivery: str = Field(default="", description="Delivery estimate or shipping note.")
    url: _OptionalUrl = ""
    in_stock: bool = Field(default=True, description="Whether this offer is in stock.")
    note: str = Field(default="", description="Short offer note such as member pricing.")


class ProductSpec(_Card):
    """One label/value hardware or product specification row."""

    label: _Words = Field(description="Specification label: Capacity.")
    value: _Words = Field(description="Specification value: 0.9 L.")


class ProductRich(_Card):
    """Optional rich commerce product details, variants, multi-store offers, and specs."""

    store_domain: str = Field(default="", description="Merchant domain: fellowproducts.com.")
    original_price: str = Field(default="", description="Original price before discount: $225.00.")
    savings_label: str = Field(default="", description="Savings callout: Save $30.")
    badge: str = Field(default="", description="Short badge such as Top pick.")
    rating_count: int = Field(default=0, ge=0, description="Review count if shown.")
    image_data_url: _ImageDataUrl = ""
    about: str = Field(default="", max_length=600, description="Short product overview.")
    review_summary: str = Field(default="", max_length=400, description="Customer review summary.")
    in_stock: bool = Field(default=True, description="Whether the featured item is in stock.")
    variants: list[ProductVariant] = Field(
        default_factory=list[ProductVariant], description="Selectable product variants."
    )
    offers: list[ProductOffer] = Field(
        default_factory=list[ProductOffer], description="Seller price comparison rows."
    )
    specs: list[ProductSpec] = Field(
        default_factory=list[ProductSpec], description="Hardware or product spec rows."
    )


type ShipmentStage = Literal[
    "ordered", "shipped", "out_for_delivery", "delivered", "delayed", "cancelled"
]


class ShipmentTracking(_Card):
    """Optional 4-stage live progress and folded prior scans for a tracked shipment."""

    delivery_id: str = Field(default="", description="Tracked delivery id if persisted.")
    stage: ShipmentStage = Field(
        default="ordered",
        description="Normalized stage: ordered, shipped, out_for_delivery, delivered, delayed, "
        "or cancelled.",
    )
    order_number: str = Field(default="", description="Merchant order number if shown.")
    merchant: str = Field(default="", description="Merchant name if shown.")
    latest_scan: str = Field(default="", description="Most recent carrier scan and timestamp.")
    previous_updates: list[str] = Field(
        default_factory=list[str], description="Folded prior carrier updates, newest first."
    )
    superseded_count: int = Field(default=0, ge=0, description="Number of folded prior scans.")


class Product(_Card):
    kind: Literal["product"]
    name: _Words
    price: _Words = Field(description="As the page shows it: $219.00.")
    seller: _Words = Field(description="Who sells it: Amazon.")
    url: _Url
    rating: float | None = Field(default=None, ge=0, le=5, description="Out of 5 stars.")
    availability: _Words | None = Field(default=None, description="As the page says: in stock.")
    rich: ProductRich | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Optional rich shopping details, variants, store offers, specs, and image.",
    )


class Shipment(_Card):
    kind: Literal["shipment"]
    item: _Words = Field(description="What is shipping, and to whom: Demo kit to Dana at Acme.")
    carrier: _Words
    status: _Words = Field(description="As the tracking page says: Out for delivery.")
    url: _Url = Field(description="The tracking page you read.")
    arrival: _Words | None = Field(
        default=None, description="When it arrives, as the tracking page says: today by 7 PM."
    )
    tracking: ShipmentTracking | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Optional 4-stage tracking state and folded prior updates.",
    )


class Place(_Card):
    kind: Literal["place"]
    name: _Words = Field(description="Name of the place as the page shows it: Tartine Bakery.")
    category: _Words = Field(
        description="What kind of place it is: Restaurant, Cafe, Hotel, Museum."
    )
    location: _Words = Field(
        description="Neighborhood, city, or street address as the page shows it: Mission District, "
        "San Francisco."
    )
    url: _Url
    rating: float | None = Field(default=None, ge=0, le=5, description="Out of 5 stars.")
    price_level: _Words | None = Field(
        default=None, description="Price range as the page shows it: $$, $30-$50."
    )
    note: _Words | None = Field(
        default=None,
        description="Short useful detail from what you read: Open until 10 PM, reservations "
        "recommended.",
    )
    detail: PlaceDetail | None = Field(
        default=None,
        exclude_if=_none,
        description="Optional structured map coordinates, address, phone, open_now, and hours.",
    )


class Flight(_Card):
    kind: Literal["flight"]
    route: _Words = Field(description="Origin and destination as shown: SFO to JFK.")
    airline: _Words = Field(description="Airline and flight number if shown: Delta DL 402.")
    departure: _Words = Field(description="Departure date and time as shown: Thu Dec 17, 8:15 AM.")
    url: _Url
    arrival: _Words | None = Field(default=None, description="Arrival time as shown: 4:45 PM.")
    stops: _Words | None = Field(default=None, description="Nonstop, 1 stop in DEN.")
    price: _Words | None = Field(default=None, description="Fare as shown: $389.")
    confirmation: _Words | None = Field(
        default=None, description="Booking confirmation code if booked: Conf #K8P4M2."
    )
    fare: FlightFare | None = Field(
        default=None,
        exclude_if=_none,
        description="Optional fare class, carry-on, change fee, refund policy, and void window.",
    )
    booking: FlightBookingRef | None = Field(
        default=None,
        exclude_if=_none,
        description="Optional offer_id, booking_ref, voidable, and bookable metadata.",
    )


class Hotel(_Card):
    kind: Literal["hotel"]
    name: _Words = Field(description="Hotel name as the page shows it: The Ludlow Hotel.")
    location: _Words = Field(
        description="Neighborhood or city as shown: Lower East Side, New York."
    )
    dates: _Words = Field(description="Check-in and check-out dates: Dec 17-19 (2 nights).")
    url: _Url
    price: _Words | None = Field(default=None, description="Nightly or total rate: $310/night.")
    rating: float | None = Field(default=None, ge=0, le=5, description="Out of 5 stars.")
    confirmation: _Words | None = Field(
        default=None, description="Booking confirmation code if booked: Conf #HTL-9921."
    )
    stay: HotelStay | None = Field(
        default=None,
        exclude_if=_none,
        description="Optional stay total_price, nights, cancellation, rebook_savings, and photos.",
    )


class Reservation(_Card):
    kind: Literal["reservation"]
    venue: _Words = Field(description="Restaurant, rental, or event name: Balthazar.")
    when: _Words = Field(description="Date and time as shown: Fri Dec 18 at 7:30 PM.")
    url: _Url
    category: _Words | None = Field(
        default=None, description="Kind of reservation: Dining, Car rental, Event."
    )
    party_size: _Words | None = Field(default=None, description="Party size if shown: Party of 4.")
    location: _Words | None = Field(
        default=None, description="Neighborhood or address as shown: SoHo, New York."
    )
    confirmation: _Words | None = Field(
        default=None, description="Confirmation code if booked: Conf #RES-4410."
    )
    availability: DiningSlots | None = Field(
        default=None,
        exclude_if=_none,
        description="Optional live dining slots, party_size, and platform.",
    )


class Event(_Card):
    kind: Literal["event"] = "event"
    title: _Words = Field(description="Movie, concert, or event title.")
    venue: _Words = Field(description="Theater, concert hall, or stadium: AMC Metreon 16.")
    url: _Url
    date: _Words | None = Field(default=None, description="Event date as shown: Fri Dec 18.")
    rating: _Words | None = Field(default=None, description="Content or audience rating: PG-13.")
    runtime: _Words | None = Field(default=None, description="Duration as shown: 2h 18m.")
    director: _Words | None = Field(default=None, description="Director or headliner.")
    synopsis: _Synopsis | None = Field(default=None, description="Short event summary.")
    cast: list[_Words] = Field(
        default_factory=list[str], max_length=20, description="Featured cast or performers."
    )
    showtimes: list[EventShowtime] = Field(
        default_factory=list[EventShowtime],
        max_length=_MOST_SHOWTIMES,
        description="Up to 96 available showtimes or performance slots.",
    )


class InboxCleanupSender(_Card):
    address: _Words = Field(description="Sender email address.")
    email_count: int = Field(ge=1, description="How many emails from this sender would be cleaned.")
    label: _Words | None = Field(
        default=None, description="Optional sender display name shown beside the address."
    )
    category: _Words | None = Field(
        default=None, description="Optional category such as Newsletter or Promotions."
    )
    selected: bool = Field(
        default=True, description="Whether this sender starts checked in the checklist."
    )


class InboxCleanup(_Card):
    kind: Literal["inbox_cleanup"] = "inbox_cleanup"
    title: _Words = Field(default="Inbox cleanup", description="Card heading.")
    account: _Words | None = Field(
        default=None, description="Mailbox address being cleaned up, when known."
    )
    senders: list[InboxCleanupSender] = Field(
        min_length=1,
        max_length=50,
        description="Suggested senders the user can check or uncheck before running cleanup.",
    )
    action_label: _Words | None = Field(
        default=None,
        description='Optional action verb prefix; defaults to "Archive & unsubscribe".',
    )
    monthly_prompt: _Synopsis | None = Field(
        default=None,
        description="Optional prompt sent when the user chooses to run this cleanup monthly.",
    )


class FinanceSpendCategory(_Card):
    """One spending category row inside a FinanceSpend info card."""

    id: _Words = Field(description="Stable category slug (e.g. 'saas', 'travel').")
    name: _Words = Field(description="Display name (e.g. 'Software & SaaS').")
    amount_minor: int = Field(description="Total spend in currency minor units (cents).")
    transaction_count: int = Field(ge=0, description="Number of transactions in this category.")
    color_index: int = Field(default=0, ge=0, le=7, description="Palette index (0-7).")


class FinanceTransactionItem(_Card):
    """One transaction line item inside a FinanceSpend info card."""

    merchant: _Words = Field(description="Merchant or counterparty name.")
    category_id: _Words = Field(description="Matching category id from categories[].")
    amount_minor: int = Field(description="Transaction amount in currency minor units (cents).")
    currency: _Currency = "USD"
    date: _Words = Field(description="Human-readable or ISO date (e.g. '2026-12-14').")
    account: _Words | None = Field(default=None, description="Source account label.")


class FinanceSpend(_Card):
    """Interactive spending breakdown card with up to 5 simultaneous category filters."""

    kind: Literal["finance_spend"] = "finance_spend"
    title: _Words = Field(description="Card heading (e.g. 'Monthly Spending Breakdown').")
    period: _Words = Field(description="Date range label (e.g. 'Last 30 days').")
    currency: _Currency = "USD"
    total_minor: int = Field(description="Total spend across all categories in minor units.")
    sources: list[_Words] = Field(
        default_factory=list[str],
        max_length=20,
        description="Connected finance sources (e.g. Mercury, Brex, Plaid).",
    )
    categories: list[FinanceSpendCategory] = Field(
        default_factory=list[FinanceSpendCategory],
        max_length=50,
        description="Category totals for the multi-filter bar chart.",
    )
    transactions: list[FinanceTransactionItem] = Field(
        default_factory=list[FinanceTransactionItem],
        max_length=200,
        description="Recent transactions filterable by up to 5 categories.",
    )
    default_selected_categories: list[_Words] = Field(
        default_factory=list[str],
        max_length=_MOST_SPEND_FILTERS,
        description="Up to 5 initially selected category ids.",
    )
    url: _Url | None = Field(default=None, description="Optional link to view in source app.")


class PortfolioHolding(_Card):
    """One asset, cash, or treasury holding inside a Portfolio info card."""

    name: _Words = Field(description="Asset or account name.")
    symbol: _Words | None = Field(default=None, description="Optional ticker or asset code.")
    source: _Words = Field(description="Institution or connector name (e.g. 'Plaid', 'Mercury').")
    asset_class: Literal["cash", "equity", "etf", "crypto", "treasury", "other"] = "other"
    value_minor: int = Field(description="Current value in currency minor units (cents).")
    allocation_pct: float = Field(
        ge=0.0, le=100.0, allow_inf_nan=False, description="Portfolio share percentage (0-100)."
    )
    change_pct: float | None = Field(
        default=None, allow_inf_nan=False, description="Period return percentage."
    )


class Portfolio(_Card):
    """Interactive personal and business portfolio snapshot card."""

    kind: Literal["portfolio"] = "portfolio"
    title: _Words = Field(description="Card heading (e.g. 'Portfolio Snapshot').")
    as_of: _Words = Field(description="Freshness label (e.g. 'Updated today').")
    currency: _Currency = "USD"
    total_minor: int = Field(description="Total portfolio value in currency minor units.")
    change_label: _Words | None = Field(
        default=None, description="Headline change or runway badge (e.g. '+4.8% 30d')."
    )
    sources: list[_Words] = Field(
        default_factory=list[str],
        max_length=20,
        description="Connected institutions (e.g. Plaid, Coinbase, Alpaca, Mercury).",
    )
    holdings: list[PortfolioHolding] = Field(
        default_factory=list[PortfolioHolding],
        max_length=100,
        description="Individual holdings and cash balances.",
    )
    url: _Url | None = Field(default=None, description="Optional external link.")


type _LiveCard = (
    Product
    | Shipment
    | Place
    | Flight
    | Hotel
    | Reservation
    | Event
    | InboxCleanup
    | FinanceSpend
    | Portfolio
)


class ShownCards(BaseModel):
    """What a call that worked showed, an older chat's headlines among them."""

    model_config = ConfigDict(extra="forbid")

    cards: list[Annotated[Headline | _LiveCard, Field(discriminator="kind")]] = Field(
        min_length=1, max_length=_MOST_CARDS, description="The findings to show in the chat."
    )


class _Shown(BaseModel):
    """What a call shows now: products, places, flights, hotels, reservations, events, and
    shipments."""

    model_config = ConfigDict(extra="forbid")

    cards: list[Annotated[_LiveCard, Field(discriminator="kind")]] = Field(
        min_length=1, max_length=_MOST_CARDS, description="The findings to show in the chat."
    )


HEADLINES_BY_ID = (
    "A headline shows by its card id, not here: list the id the tool that found the story gave "
    '(its item\'s "card") in SendToUser cards. ShowInfoCards is for products, places, flights, '
    "hotels, reservations, events, and shipments. Nothing was shown."
)


def cards_shown(arguments: JsonObject) -> list[JsonObject]:
    """The cards a call that worked showed, as the wire carries them (`published_at` in Unix
    seconds); none for arguments the tool refuses."""
    try:
        shown = ShownCards.model_validate(arguments)
    except ValidationError:
        return []
    return [
        {**card.model_dump(mode="json"), "published_at": card.published_at.timestamp()}
        if isinstance(card, Headline) and card.published_at
        else card.model_dump(mode="json")
        for card in shown.cards
    ]


def show_info_cards(args: JsonObject, _context: ToolContext) -> str:
    listed: object = args.get("cards")
    if isinstance(listed, list) and any(
        isinstance(card, dict) and cast(dict[str, object], card).get("kind") == "headline"
        for card in cast(list[object], listed)
    ):
        return tool_error(HEADLINES_BY_ID)
    try:
        shown = _Shown.model_validate(args)
    except ValidationError as error:
        return invalid_arguments(error)
    count = len(shown.cards)
    return json.dumps(
        {"shown": count, "message": f"Showed {count} card{'' if count == 1 else 's'}."}
    )


def _schema() -> JsonObject:
    schema = _Shown.model_json_schema()
    schema["properties"]["cards"]["items"].pop("discriminator", None)
    return schema


_DESCRIPTION = (
    "In chat, show what you found as cards under your reply, each opening the web page it came "
    "from: a product when recommending something to buy, a place (restaurant, cafe, or venue, "
    "optionally with `detail` coordinates, address, phone, open_now, and hours for maps), a flight "
    "(optionally with `fare` rules and `booking` offer metadata), a hotel (optionally with `stay` "
    "total, cancellation, rebook savings, and caption or data:image/ photo previews), a "
    "reservation (optionally with `availability` live dining slots), an event (movie, concert, or "
    "live performance with cast and up to 96 showtimes), a shipment when you read a tracking "
    "page, a `finance_spend` spending breakdown (up to 5 default category filters), or a "
    "`portfolio` snapshot of holdings and cash balances. Take every field and any url from what "
    "you actually read; never make one up. The cards carry the detail, so keep your reply's words "
    "short: a sentence or two on what matters, without repeating each card. Not for news: a story "
    "a tool found shows by the card id it gave, in SendToUser cards. Not for actions the user "
    "needs to approve. Returns the number of cards shown."
)

register(
    SHOW_INFO_CARDS,
    {"description": _DESCRIPTION, "parameters": _schema()},
    show_info_cards,
    namespace="atlas",
    step=("make", "cards of the findings"),
)
