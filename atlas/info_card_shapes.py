"""Shared info-card wire shapes used across leaf integrations and API contracts.

Kept in the base layer so leaf provider clients (`atlas.integrations.travel_providers`) can return
typed `PlaceCard` and `FlightCard` models without importing `atlas.api`.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


def _none(value: object) -> bool:
    return value is None


class GeoPoint(BaseModel):
    """Geographic coordinates in decimal degrees."""

    model_config = ConfigDict(extra="forbid")

    lat: float = Field(description="Latitude in decimal degrees (-90 to 90).")
    lng: float = Field(description="Longitude in decimal degrees (-180 to 180).")


class PlaceDetail(BaseModel):
    """Structured map and contact metadata for a place card."""

    model_config = ConfigDict(extra="forbid")

    coordinates: GeoPoint | None = Field(
        default=None, description="Map pin coordinates; null when unknown."
    )
    address: str | None = Field(default=None, description="Full street address; null when unknown.")
    phone: str | None = Field(default=None, description="Contact phone number; null when unknown.")
    open_now: bool | None = Field(
        default=None, description="Whether the place is currently open; null when unknown."
    )
    hours: list[str] = Field(
        default_factory=list[str], description="Weekly opening hours lines as shown."
    )


class FlightFare(BaseModel):
    """Fare rules and baggage summary for a flight offer."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(description='Fare class or cabin summary: "Main Cabin".')
    carry_on: str | None = Field(
        default=None,
        description='Carry-on baggage allowance ("1 carry-on included"); null if none.',
    )
    change_fee: str | None = Field(
        default=None, description='Change fee policy ("Free changes"); null when unknown.'
    )
    refund_policy: str | None = Field(
        default=None, description='Refund policy ("Credit only"); null when unknown.'
    )
    void_window: str | None = Field(
        default=None, description='Free void window ("24-hour free void"); null when unknown.'
    )


class FlightBookingRef(BaseModel):
    """Offer and booking reference metadata for a flight card."""

    model_config = ConfigDict(extra="forbid")

    offer_id: str = Field(description="Provider offer identifier.")
    booking_ref: str | None = Field(
        default=None, description="Airline booking reference once ticketed; null before booking."
    )
    voidable: bool = Field(
        default=False, description="Whether this fare supports a 24-hour free void."
    )
    bookable: bool = Field(default=True, description="Whether this offer can currently be booked.")


class PlaceCard(BaseModel):
    """A place Atlas recommends, such as a restaurant, cafe, hotel, or venue."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["place"] = "place"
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
    detail: PlaceDetail | None = Field(
        default=None,
        exclude_if=_none,
        description="Structured coordinates, address, phone, and hours; omitted when absent.",
    )


class FlightCard(BaseModel):
    """A flight option or itinerary Atlas found."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["flight"] = "flight"
    route: str = Field(description='Origin and destination as shown: "SFO to JFK".')
    airline: str = Field(description='Airline and flight number if shown: "Delta DL 402".')
    departure: str = Field(description='Departure date and time: "Thu Dec 17, 8:15 AM".')
    url: str
    arrival: str | None = Field(description="Arrival time as shown; null when none.")
    stops: str | None = Field(description='Stops summary ("Nonstop"); null when none.')
    price: str | None = Field(description='Fare as shown ("$389"); null when none.')
    confirmation: str | None = Field(description="Confirmation code if booked; null when none.")
    fare: FlightFare | None = Field(
        default=None,
        exclude_if=_none,
        description="Structured fare rules and baggage summary; omitted when absent.",
    )
    booking: FlightBookingRef | None = Field(
        default=None,
        exclude_if=_none,
        description="Offer and booking reference metadata; omitted when absent.",
    )
