"""Info cards on the wire (GLOSSARY: Info card): what Atlas found, shown under its reply in a chat
by a message that listed their ids or a `ShowInfoCards` step that worked: a headline it read, a
product it recommends, a shipment whose tracking page it read. Nothing to approve; each opens
`url`, the http or https page it came from, in the user's browser. Every word is what Atlas read,
never worked out by the desktop."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class HeadlineCard(BaseModel):
    """News Atlas read: "Acme raises $40M Series C", from TechCrunch."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["headline"]
    title: str
    # Who published it: "TechCrunch", "Hacker News".
    source: str
    url: str
    # When it was published, Unix seconds; null when the page didn't say.
    published_at: float | None
    # Why it matters to the user, as Atlas read it: "Acme is in your pipeline ($22,500)".
    why: str | None


class ProductCard(BaseModel):
    """Something Atlas recommends buying, as its page shows it."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["product"]
    name: str
    # As the page shows it: "$219.00".
    price: str
    seller: str
    url: str
    # Out of 5 stars; null when the page showed none.
    rating: float | None
    # "in stock"; null when the page didn't say.
    availability: str | None


class ShipmentCard(BaseModel):
    """A package, as its tracking page (`url`) says it stands."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["shipment"]
    # What is shipping, and to whom: "Demo kit to Dana at Acme".
    item: str
    carrier: str
    status: str
    url: str
    # When it arrives, as the tracking page says: "today by 7 PM"; null when it doesn't.
    arrival: str | None


type InfoCard = HeadlineCard | ProductCard | ShipmentCard


class InfoCardsShownPayload(BaseModel):
    """Cards a quiet chat showed, by a ShowInfoCards call or a message listing their ids.

    `tool_call_id` is that call, a SendToUser call for a message
    (docs/adr/2026-11-07-info-cards-show-by-id.md)."""

    model_config = ConfigDict(extra="forbid")

    tool_call_id: str
    cards: list[InfoCard]
    at: float | None = None
