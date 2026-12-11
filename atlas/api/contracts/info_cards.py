"""Info cards on the wire: what Atlas found, shown under its reply in a chat
by a message that listed their ids or a `ShowInfoCards` step that worked: a headline it read, a
product or place it recommends, a shipment whose tracking page it read."""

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


type InfoCard = HeadlineCard | ProductCard | ShipmentCard | PlaceCard


class InfoCardsShownPayload(BaseModel):
    """Cards a quiet chat showed, by a ShowInfoCards call or a message listing their ids.

    `tool_call_id` is that call, a SendToUser call for a message
    (docs/adr/2026-11-07-info-cards-show-by-id.md)."""

    model_config = ConfigDict(extra="forbid")

    tool_call_id: str
    cards: list[InfoCard]
    at: float | None = None
