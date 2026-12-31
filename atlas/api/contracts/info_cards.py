"""Info cards on the wire: what Atlas found, shown under its reply in a chat
by a message that listed their ids or a `ShowInfoCards` step that worked: a headline it read, a
product, place, flight, hotel, reservation, or event it found, or a shipment whose tracking page
it read."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas import info_card_shapes


def _none(value: object) -> bool:
    return value is None


class GeoPoint(info_card_shapes.GeoPoint):
    """Geographic coordinates in decimal degrees."""


class PlaceDetail(info_card_shapes.PlaceDetail):
    """Structured map and contact metadata for a place card."""


class FlightFare(info_card_shapes.FlightFare):
    """Fare rules and baggage summary for a flight offer."""


class FlightBookingRef(info_card_shapes.FlightBookingRef):
    """Offer and booking reference metadata for a flight card."""


class FinanceSpendCategory(info_card_shapes.FinanceSpendCategory):
    """One spending category row inside a FinanceSpendCard."""


class FinanceTransactionItem(info_card_shapes.FinanceTransactionItem):
    """One transaction line item shown inside a FinanceSpendCard."""


class PortfolioHolding(info_card_shapes.PortfolioHolding):
    """One asset, cash, or treasury holding inside a PortfolioCard."""


class WeatherDay(info_card_shapes.WeatherDay):
    """One daily forecast entry inside a WeatherCard."""


class WeatherHour(info_card_shapes.WeatherHour):
    """One hourly forecast entry inside a WeatherCard."""


class HotelStay(BaseModel):
    """Structured stay pricing, cancellation terms, and safe photo previews for a hotel card."""

    model_config = ConfigDict(extra="forbid")

    total_price: str = Field(description='Total stay cost including taxes/fees: "$620 total".')
    nights: int = Field(description="Number of nights in the stay.")
    cancellation: str | None = Field(
        default=None, description='Cancellation policy ("Free cancellation until Dec 15").'
    )
    rebook_savings: str | None = Field(
        default=None, description='Potential price-drop savings ("Save $45 vs booked rate").'
    )
    photos: list[str] = Field(
        default_factory=list[str],
        description=(
            "Photo captions or inline data:image/ previews; never raw remote URLs fetched by the "
            "renderer."
        ),
    )


class DiningSlots(BaseModel):
    """Live dining table availability slots for a reservation card."""

    model_config = ConfigDict(extra="forbid")

    party_size: int = Field(description="Number of guests in the party.")
    platform: str | None = Field(
        default=None, description='Booking platform ("Resy", "OpenTable"); null when unknown.'
    )
    slots: list[str] = Field(
        default_factory=list[str], description='Available seating times: ["6:30 PM", "7:15 PM"].'
    )


class EventShowtime(BaseModel):
    """One showtime or performance slot for an event card."""

    model_config = ConfigDict(extra="forbid")

    time: str = Field(description='Showtime label: "7:15 PM".')
    format: str | None = Field(
        default=None, description='Format or seating tier ("IMAX", "3D", "Floor"); null if plain.'
    )
    booking_url: str | None = Field(
        default=None, description="Direct ticketing web page for this showtime; null if none."
    )


class HeadlineCard(BaseModel):
    """News Atlas read: "Acme raises $40M Series C", from TechCrunch."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["headline"]
    title: str
    source: str = Field(description='Who published it: "TechCrunch", "Hacker News".')
    url: str
    published_at: float | None = Field(
        description="When it was published, Unix seconds; null when the page didn't say."
    )
    why: str | None = Field(
        description=(
            'Why it matters to the user, as Atlas read it: "Acme is in your pipeline ($22,500)".'
        )
    )


class ProductVariant(BaseModel):
    """One selectable option combination (color, size, finish) on a rich product card."""

    model_config = ConfigDict(extra="forbid")

    label: str
    color_hex: str = ""
    price: str = ""
    in_stock: bool = True
    url: str = ""
    image_data_url: str = ""


class ProductOffer(BaseModel):
    """One store's price, delivery estimate, and link in a product card's seller comparison."""

    model_config = ConfigDict(extra="forbid")

    seller: str
    price: str
    delivery: str = ""
    url: str = ""
    in_stock: bool = True
    note: str = ""


class ProductSpec(BaseModel):
    """One label/value hardware or product specification row."""

    model_config = ConfigDict(extra="forbid")

    label: str
    value: str


class ProductRich(BaseModel):
    """Rich discovery details shown on commerce product cards without breaking compact rows."""

    model_config = ConfigDict(extra="forbid")

    store_domain: str = ""
    original_price: str = ""
    savings_label: str = ""
    badge: str = ""
    rating_count: int = 0
    image_data_url: str = ""
    about: str = ""
    review_summary: str = ""
    in_stock: bool = True
    variants: list[ProductVariant] = Field(default_factory=list[ProductVariant])
    offers: list[ProductOffer] = Field(default_factory=list[ProductOffer])
    specs: list[ProductSpec] = Field(default_factory=list[ProductSpec])


class ProductCard(BaseModel):
    """Something Atlas recommends buying, as its page shows it."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["product"]
    name: str
    price: str = Field(description='As the page shows it: "$219.00".')
    seller: str
    url: str
    rating: float | None = Field(description="Out of 5 stars; null when the page showed none.")
    availability: str | None = Field(description='"in stock"; null when the page didn\'t say.')
    rich: ProductRich | None = Field(default=None, exclude_if=lambda value: value is None)


type ShipmentStage = Literal[
    "ordered", "shipped", "out_for_delivery", "delivered", "delayed", "cancelled"
]


class ShipmentTracking(BaseModel):
    """Live 4-stage tracking details and folded scan history for commerce shipments."""

    model_config = ConfigDict(extra="forbid")

    delivery_id: str = ""
    stage: ShipmentStage = "ordered"
    order_number: str = ""
    merchant: str = ""
    latest_scan: str = ""
    previous_updates: list[str] = Field(default_factory=list[str])
    superseded_count: int = 0


class ShipmentCard(BaseModel):
    """A package, as its tracking page (`url`) says it stands."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["shipment"]
    item: str = Field(description='What is shipping, and to whom: "Demo kit to Dana at Acme".')
    carrier: str
    status: str
    url: str
    arrival: str | None = Field(
        description=(
            'When it arrives, as the tracking page says: "today by 7 PM"; null when it doesn\'t.'
        )
    )
    tracking: ShipmentTracking | None = Field(default=None, exclude_if=lambda value: value is None)


class PlaceCard(info_card_shapes.PlaceCard):
    """A place Atlas recommends, such as a restaurant, cafe, hotel, or venue."""


class FlightCard(info_card_shapes.FlightCard):
    """A flight option or itinerary Atlas found."""


class FinanceSpendCard(info_card_shapes.FinanceSpendCard):
    """An interactive spending breakdown card with up to 5 simultaneous category filters."""


class PortfolioCard(info_card_shapes.PortfolioCard):
    """An interactive personal or company portfolio snapshot card."""


class WeatherCard(info_card_shapes.WeatherCard):
    """Live weather and forecast card produced directly by GetWeather."""


class HotelCard(BaseModel):
    """A hotel option or stay Atlas found."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["hotel"]
    name: str
    location: str = Field(description="Neighborhood or city as the page shows it.")
    dates: str = Field(description='Check-in and check-out dates: "Dec 17-19 (2 nights)".')
    url: str
    price: str | None = Field(description='Nightly or total rate ("$310/night"); null when none.')
    rating: float | None = Field(description="Out of 5 stars; null when the page showed none.")
    confirmation: str | None = Field(description="Confirmation code if booked; null when none.")
    stay: HotelStay | None = Field(
        default=None,
        exclude_if=_none,
        description="Structured stay total, cancellation terms, and previews; omitted when absent.",
    )


class ReservationCard(BaseModel):
    """A dining, rental, or event reservation Atlas found."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["reservation"]
    venue: str
    when: str = Field(description='Date and time as shown: "Fri Dec 18 at 7:30 PM".')
    url: str
    category: str | None = Field(description='Kind of reservation ("Dining"); null when none.')
    party_size: str | None = Field(description='Party size ("Party of 4"); null when none.')
    location: str | None = Field(description="Neighborhood or address; null when none.")
    confirmation: str | None = Field(description="Confirmation code if booked; null when none.")
    availability: DiningSlots | None = Field(
        default=None,
        exclude_if=_none,
        description="Live dining table slots and platform; omitted when absent.",
    )


class EventCard(BaseModel):
    """A movie, concert, or live event Atlas found with optional showtimes."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["event"] = "event"
    title: str
    venue: str = Field(description='Theater, concert hall, or stadium: "AMC Metreon 16".')
    url: str
    date: str | None = Field(default=None, description='Event date as shown: "Fri Dec 18".')
    rating: str | None = Field(
        default=None, description='Content or audience rating: "PG-13", "4.8/5".'
    )
    runtime: str | None = Field(default=None, description='Duration as shown: "2h 18m".')
    director: str | None = Field(default=None, description="Director or headliner; null if none.")
    synopsis: str | None = Field(default=None, description="Short event summary; null if none.")
    cast: list[str] = Field(
        default_factory=list[str], description="Featured cast or performers; empty when none."
    )
    showtimes: list[EventShowtime] = Field(
        default_factory=list[EventShowtime],
        description="Available showtimes or performance slots.",
    )


class InboxCleanupSender(BaseModel):
    """One sender suggested for batch archive and unsubscribe in an inbox cleanup card."""

    model_config = ConfigDict(extra="forbid")

    address: str = Field(description="Sender email address.")
    email_count: int = Field(ge=1, description="How many emails from this sender would be cleaned.")
    label: str | None = Field(
        default=None, description="Optional sender display name shown beside the address."
    )
    category: str | None = Field(
        default=None, description='Optional kind such as "Newsletter" or "Promotions".'
    )
    selected: bool = Field(
        default=True, description="Whether this sender starts checked in the checklist."
    )


class InboxCleanupCard(BaseModel):
    """Multi-select checklist of noisy senders to archive and unsubscribe from in one batch."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["inbox_cleanup"] = "inbox_cleanup"
    title: str = Field(default="Inbox cleanup", description="Card heading.")
    account: str | None = Field(
        default=None, description="Mailbox address being cleaned up, when known."
    )
    senders: list[InboxCleanupSender] = Field(
        description="Suggested senders the user can check or uncheck before running cleanup."
    )
    action_label: str | None = Field(
        default=None,
        description='Optional action verb prefix; defaults to "Archive & unsubscribe".',
    )
    monthly_prompt: str | None = Field(
        default=None,
        description="Optional prompt sent when the user chooses to run this cleanup monthly.",
    )


type InfoCard = (
    HeadlineCard
    | ProductCard
    | ShipmentCard
    | PlaceCard
    | FlightCard
    | HotelCard
    | ReservationCard
    | EventCard
    | InboxCleanupCard
    | FinanceSpendCard
    | PortfolioCard
    | WeatherCard
)


class InfoCardsShownPayload(BaseModel):
    """Cards a quiet chat showed, by a ShowInfoCards call or a message listing their ids.

    `tool_call_id` is that call, a SendToUser call for a message
    (docs/adr/2026-11-07-info-cards-show-by-id.md)."""

    model_config = ConfigDict(extra="forbid")

    tool_call_id: str
    cards: list[InfoCard]
    at: float | None = None
