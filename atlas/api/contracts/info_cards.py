"""Info cards on the wire: what Atlas found, shown under its reply in a chat
by a message that listed their ids or a `ShowInfoCards` step that worked: a headline it read, a
product, place, flight, hotel, or reservation it found, or a shipment whose tracking page it
read."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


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


class PlaceCard(BaseModel):
    """A place Atlas recommends, such as a restaurant, cafe, hotel, or venue."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["place"]
    name: str
    category: str = Field(description='What kind of place it is: "Restaurant", "Hotel".')
    location: str = Field(description="Neighborhood, city, or street address as the page shows it.")
    url: str
    rating: float | None = Field(description="Out of 5 stars; null when the page showed none.")
    price_level: str | None = Field(
        description='Price range as the page shows it: "$$"; null when the page showed none.'
    )
    note: str | None = Field(
        description="Short useful detail from what Atlas read; null when none."
    )


class FlightCard(BaseModel):
    """A flight option or itinerary Atlas found."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["flight"]
    route: str = Field(description='Origin and destination as shown: "SFO to JFK".')
    airline: str = Field(description='Airline and flight number if shown: "Delta DL 402".')
    departure: str = Field(description='Departure date and time: "Thu Dec 17, 8:15 AM".')
    url: str
    arrival: str | None = Field(description="Arrival time as shown; null when none.")
    stops: str | None = Field(description='Stops summary ("Nonstop"); null when none.')
    price: str | None = Field(description='Fare as shown ("$389"); null when none.')
    confirmation: str | None = Field(description="Confirmation code if booked; null when none.")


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


type InfoCard = (
    HeadlineCard | ProductCard | ShipmentCard | PlaceCard | FlightCard | HotelCard | ReservationCard
)


class InfoCardsShownPayload(BaseModel):
    """Cards a quiet chat showed, by a ShowInfoCards call or a message listing their ids.

    `tool_call_id` is that call, a SendToUser call for a message
    (docs/adr/2026-11-07-info-cards-show-by-id.md)."""

    model_config = ConfigDict(extra="forbid")

    tool_call_id: str
    cards: list[InfoCard]
    at: float | None = None
