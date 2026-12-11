"""`ShowInfoCards`: a product or place Atlas recommends, or a shipment's tracking page, shown as
cards under its reply in a chat. Nothing to approve; each card opens the web page it came
from. The call records nothing of its own: a call that worked is its cards, read back from its
arguments for the step's `tool.complete` and the stored reply (`api/history.py`), as `ask_user`'s
questions are. A headline is no longer one of them: the tool that found the story gives its card
an id, which SendToUser lists (`info_card_ids`; docs/adr/2026-11-07-info-cards-show-by-id.md); an
older chat's headlines are still read back (`cards_shown`)."""

import json
from typing import Annotated, Literal, cast
from urllib.parse import urlsplit

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from atlas.tools.registry import (
    JsonObject,
    ToolContext,
    invalid_arguments,
    register,
    tool_error,
)
from atlas.tools.toolsets import SHOW_INFO_CARDS

_MOST_CARDS = 10


def _web_page(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(
            "must be the http or https address of the web page you read it on, as you read it"
        )
    return url


type _Url = Annotated[
    str,
    AfterValidator(_web_page),
    Field(max_length=2000, description="The web page you read it on, as you read it."),
]
type _Words = Annotated[str, Field(min_length=1, max_length=300)]


class _Card(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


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


class Product(_Card):
    kind: Literal["product"]
    name: _Words
    price: _Words = Field(description="As the page shows it: $219.00.")
    seller: _Words = Field(description="Who sells it: Amazon.")
    url: _Url
    rating: float | None = Field(default=None, ge=0, le=5, description="Out of 5 stars.")
    availability: _Words | None = Field(default=None, description="As the page says: in stock.")


class Shipment(_Card):
    kind: Literal["shipment"]
    item: _Words = Field(description="What is shipping, and to whom: Demo kit to Dana at Acme.")
    carrier: _Words
    status: _Words = Field(description="As the tracking page says: Out for delivery.")
    url: _Url = Field(description="The tracking page you read.")
    arrival: _Words | None = Field(
        default=None, description="When it arrives, as the tracking page says: today by 7 PM."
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


class ShownCards(BaseModel):
    """What a call that worked showed, an older chat's headlines among them."""

    model_config = ConfigDict(extra="forbid")

    cards: list[Annotated[Headline | Product | Shipment | Place, Field(discriminator="kind")]] = (
        Field(min_length=1, max_length=_MOST_CARDS, description="The findings to show in the chat.")
    )


class _Shown(BaseModel):
    """What a call shows now: products, places and shipments."""

    model_config = ConfigDict(extra="forbid")

    cards: list[Annotated[Product | Shipment | Place, Field(discriminator="kind")]] = Field(
        min_length=1, max_length=_MOST_CARDS, description="The findings to show in the chat."
    )


HEADLINES_BY_ID = (
    "A headline shows by its card id, not here: list the id the tool that found the story gave "
    '(its item\'s "card") in SendToUser cards. ShowInfoCards is for products, places and '
    "shipments. Nothing was shown."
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
    "from: a product when recommending something to buy, a place such as a restaurant, cafe, "
    "hotel, or venue, and a shipment when you read a tracking page. Take every field and the url "
    "from what you actually read; never make one up. The cards carry the detail, so keep your "
    "reply's words short: a sentence or two on what matters, without repeating each card. Not "
    "for news: a story a tool found shows by the card id it gave, in SendToUser cards. Not for "
    "actions the user needs to approve. Returns the number of cards shown."
)

register(
    SHOW_INFO_CARDS,
    {"description": _DESCRIPTION, "parameters": _schema()},
    show_info_cards,
    namespace="atlas",
    step=("make", "cards of the findings"),
)
