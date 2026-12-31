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


class FinanceSpendCategory(BaseModel):
    """One spending category row inside a FinanceSpendCard."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Stable category slug (e.g. 'saas', 'travel').")
    name: str = Field(description="Display name (e.g. 'Software & SaaS').")
    amount_minor: int = Field(description="Total spend in currency minor units (cents).")
    transaction_count: int = Field(ge=0, description="Number of transactions in this category.")
    color_index: int = Field(default=0, ge=0, le=7, description="Palette index (0-7).")


class FinanceTransactionItem(BaseModel):
    """One transaction line item shown inside a FinanceSpendCard."""

    model_config = ConfigDict(extra="forbid")

    merchant: str = Field(description="Merchant or counterparty name.")
    category_id: str = Field(description="Matching category id from categories[].")
    amount_minor: int = Field(description="Transaction amount in currency minor units (cents).")
    currency: str = Field(default="USD", description="ISO 4217 currency code (e.g. 'USD', 'EUR').")
    date: str = Field(description="Human-readable date (e.g. 'Dec 14' or '2026-12-14').")
    account: str | None = Field(default=None, description="Source account label; null if omitted.")


class FinanceSpendCard(BaseModel):
    """Interactive spending and transaction breakdown card with up to 5 simultaneous filters."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["finance_spend"] = "finance_spend"
    title: str = Field(description="Card heading (e.g. 'Monthly Spending Breakdown').")
    period: str = Field(description="Date range label (e.g. 'Last 30 days' or 'Dec 2026').")
    currency: str = Field(default="USD", description="Primary ISO 4217 currency code.")
    total_minor: int = Field(description="Total spend across all categories in minor units.")
    sources: list[str] = Field(
        default_factory=list[str],
        description="Connected finance sources (e.g. Mercury, Brex, Plaid).",
    )
    categories: list[FinanceSpendCategory] = Field(
        default_factory=list[FinanceSpendCategory],
        description="Category totals for the multi-filter bar chart.",
    )
    transactions: list[FinanceTransactionItem] = Field(
        default_factory=list[FinanceTransactionItem],
        description="Recent transactions filterable by up to 5 categories.",
    )
    default_selected_categories: list[str] = Field(
        default_factory=list[str],
        description="Up to 5 initially selected category ids.",
    )
    url: str | None = Field(default=None, description="Optional link to view in source app.")


class PortfolioHolding(BaseModel):
    """One asset, cash, or treasury holding inside a PortfolioCard."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Asset or account name (e.g. 'VOO · S&P 500 ETF').")
    symbol: str | None = Field(default=None, description="Optional ticker or asset code.")
    source: str = Field(description="Institution or connector name (e.g. 'Plaid', 'Mercury').")
    asset_class: Literal["cash", "equity", "etf", "crypto", "treasury", "other"] = "other"
    value_minor: int = Field(description="Current value in currency minor units (cents).")
    allocation_pct: float = Field(ge=0.0, le=100.0, description="Portfolio share percentage.")
    change_pct: float | None = Field(
        default=None,
        description="Period return percentage (e.g. 4.8 or -1.2); null when unknown.",
    )


class PortfolioCard(BaseModel):
    """Interactive personal and business portfolio snapshot card."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["portfolio"] = "portfolio"
    title: str = Field(description="Card heading (e.g. 'Portfolio Snapshot').")
    as_of: str = Field(description="Freshness label (e.g. 'Updated today').")
    currency: str = Field(default="USD", description="ISO 4217 currency code.")
    total_minor: int = Field(description="Total portfolio value in currency minor units.")
    change_label: str | None = Field(
        default=None,
        description="Headline change or runway badge (e.g. '+4.8% 30d' or '14.2 mo runway').",
    )
    sources: list[str] = Field(
        default_factory=list[str],
        description="Connected institutions (e.g. Plaid, Robinhood, Coinbase, Mercury).",
    )
    holdings: list[PortfolioHolding] = Field(
        default_factory=list[PortfolioHolding],
        description="Individual holdings and cash balances.",
    )
    url: str | None = Field(default=None, description="Optional external link.")


class WeatherDay(BaseModel):
    """One daily forecast entry inside a WeatherCard."""

    model_config = ConfigDict(extra="forbid")

    date: str = Field(description="ISO calendar date (e.g. '2026-12-28').")
    condition: str = Field(description="Human-readable weather condition (e.g. 'Moderate rain').")
    high_c: float = Field(description="Daily high temperature in Celsius.")
    low_c: float = Field(description="Daily low temperature in Celsius.")
    high_f: float = Field(description="Daily high temperature in Fahrenheit.")
    low_f: float = Field(description="Daily low temperature in Fahrenheit.")
    precipitation_probability_pct: int = Field(
        default=0, ge=0, le=100, description="Peak precipitation probability percentage."
    )
    wind_max_kmh: float = Field(default=0.0, description="Peak wind speed in km/h.")
    sunrise: str | None = Field(
        default=None, description="Local sunrise ISO timestamp; null if none."
    )
    sunset: str | None = Field(
        default=None, description="Local sunset ISO timestamp; null if none."
    )


class WeatherHour(BaseModel):
    """One hourly forecast entry inside a WeatherCard."""

    model_config = ConfigDict(extra="forbid")

    time: str = Field(description="Local ISO timestamp (e.g. '2026-12-28T13:00').")
    condition: str = Field(description="Human-readable condition for the hour.")
    temperature_c: float = Field(description="Temperature in Celsius.")
    temperature_f: float = Field(description="Temperature in Fahrenheit.")
    precipitation_probability_pct: int = Field(
        default=0, ge=0, le=100, description="Precipitation probability percentage."
    )
    is_day: bool = Field(default=True, description="Whether this hour is daytime.")


class WeatherCard(BaseModel):
    """Live weather and multi-day/hourly forecast card produced directly by GetWeather."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["weather"] = "weather"
    location: str = Field(description="City or place name (e.g. 'Mountain View').")
    region: str | None = Field(default=None, description="State or region; null when unknown.")
    country: str | None = Field(default=None, description="Country name; null when unknown.")
    timezone: str = Field(default="UTC", description="IANA timezone identifier.")
    observed_at: str = Field(default="", description="Observation local ISO timestamp.")
    condition: str = Field(description="Current condition label (e.g. 'Moderate rain').")
    temperature_c: float = Field(description="Current temperature in Celsius.")
    temperature_f: float = Field(description="Current temperature in Fahrenheit.")
    feels_like_c: float = Field(description="Feels-like temperature in Celsius.")
    feels_like_f: float = Field(description="Feels-like temperature in Fahrenheit.")
    humidity_pct: int = Field(default=0, ge=0, le=100, description="Relative humidity percentage.")
    precipitation_mm: float = Field(default=0.0, description="Current precipitation in mm.")
    wind_kmh: float = Field(default=0.0, description="Current wind speed in km/h.")
    is_day: bool = Field(default=True, description="Whether it is currently daytime.")
    provider: str = Field(default="open-meteo", description="Weather data provider name.")
    daily: list[WeatherDay] = Field(
        default_factory=list[WeatherDay], description="Daily forecast entries."
    )
    hourly: list[WeatherHour] = Field(
        default_factory=list[WeatherHour], description="Upcoming hourly forecast entries."
    )
