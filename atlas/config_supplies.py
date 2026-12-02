"""config.yaml's settings for what the operator supplies a profile and what it costs: the dated
research rates and quotas of the paid sources a profile reads (`research_rates:`,
`youtube_projects:`, `reddit_access:`), the server's price list for the work Atlas supplies itself
(`price_list:`), the profile's share of Esoteria's Blitz key (`blitz_share:`) and whether an
invited guest's Model allowance is used up (`model_allowance_used_up:`), each read on every call
(`atlas.config` describes the file)."""

import logging
import math
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field

from atlas import paths
from atlas.config_file import load, section

# The line the builder writes in an invited guest's config.yaml as their Free week's Model allowance
# is used up, and lifts (`atlas model-allowance`;
# docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md).
MODEL_ALLOWANCE_USED_UP = "model_allowance_used_up"


def model_allowance_used_up(config_file: Path | None = None) -> bool:
    """Whether the builder found this profile's Model allowance used up: no model call goes out on
    Esoteria's key until it lifts the line. `config_file`: another profile's, as root reads it."""
    return load(config_file or paths.config_file()).get(MODEL_ALLOWANCE_USED_UP) is True


class ResearchRate(BaseModel):
    """Dated unit rates and bounds for one exclusively assigned research provider account."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    dated: date
    usd_per_unit: float = Field(gt=0, le=100)
    profile_day_units: int = Field(gt=0, le=1000000)
    task_units: int = Field(gt=0, le=100000)
    exclusive_profile: bool = False
    operations: dict[str, int]
    prices: dict[str, float] = Field(default_factory=dict)
    retention_review: str = ""
    retention_policy: Literal["unreviewed", "atlas_default", "unsupported"] = "unreviewed"


def research_rate(provider: str, operation: str) -> tuple[ResearchRate, int]:
    raw = section(load(paths.config_file()), "research_rates").get(provider)
    if raw is None:
        raise ValueError("Configure dated research rates and unit bounds before this paid read.")
    try:
        rate = ResearchRate.model_validate(raw)
    except ValueError:
        raise ValueError(
            "Research rates are invalid; ask your Atlas operator to check them."
        ) from None
    if rate.retention_policy != "atlas_default" or not rate.retention_review.strip():
        raise ValueError(
            "Provider retention/deletion terms must be reviewed against Atlas "
            "storage before reading."
        )
    bound = rate.operations.get(operation, 0)
    if rate.dated > date.today() or not rate.exclusive_profile or not 1 <= bound <= 100000:  # noqa: TID251 - written before the clock rule
        raise ValueError(
            "Research needs a dated finite endpoint bound and a provider account "
            "assigned exclusively to this Profile."
        )
    price = rate.prices.get(operation, rate.usd_per_unit)
    if not math.isfinite(price) or not 0 < price <= 100:
        raise ValueError("Configure a finite dated resource price for this operation.")
    return rate.model_copy(update={"usd_per_unit": price}), bound


class YouTubeQuota(BaseModel):
    """Operator-allocated console quota for a project exclusively assigned to this Profile."""

    model_config = ConfigDict(extra="forbid")
    exclusive_profile: bool = False
    retention_review: str = ""
    retention_policy: Literal["unreviewed", "atlas_default", "unsupported"] = "unreviewed"
    search_day: int = Field(gt=0, le=1000000)
    other_day: int = Field(gt=0, le=100000000)
    task_requests: int = Field(gt=0, le=10000)


class PriceEntry(BaseModel):
    """One dated price of a unit Atlas supplies: what the supplier charges Esoteria, and what the
    rep pays (equal while Stackless is tested,
    docs/adr/2026-10-15-stackless-work-is-paid-from-an-atlas-balance-at-supplier-cost.md)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    dated: date
    supplier_cost_usd: Decimal = Field(gt=0, le=100_000)
    rep_price_usd: Decimal = Field(gt=0, le=100_000)


@dataclass(frozen=True)
class UnitPrice:
    """A unit's price in effect, in exact millionths of a dollar, and the date it took effect."""

    unit: str
    dated: date
    supplier_cost: int
    rep_price: int


@dataclass(frozen=True)
class PriceList:
    """The server's price list: each unit's dated entries."""

    entries: dict[str, list[PriceEntry]]

    def has(self, unit: str) -> bool:
        return bool(self.entries.get(unit))

    def price(self, unit: str, on: date) -> UnitPrice | None:
        """The unit's price in effect on `on`: its latest entry dated then or before; None when
        it has none yet."""
        dated = [entry for entry in self.entries.get(unit, []) if entry.dated <= on]
        if not dated:
            return None
        entry = max(dated, key=lambda each: each.dated)
        return UnitPrice(
            unit, entry.dated, _micro_usd(entry.supplier_cost_usd), _micro_usd(entry.rep_price_usd)
        )


def price_list() -> PriceList | None:
    """config.yaml's `price_list:`, read on every call; None when it is missing, or invalid (a
    price that isn't whole millionths of a dollar among them), so nothing Atlas supplies is
    offered."""
    section: object = load(paths.config_file()).get("price_list")
    if section is None:
        return None
    try:
        if not isinstance(section, dict):
            raise ValueError("The price list must map units to dated entries.")
        entries = {
            str(unit): [PriceEntry.model_validate(entry) for entry in cast(list[Any], dated)]
            for unit, dated in cast(dict[str, Any], section).items()
        }
        for listed in entries.values():
            for entry in listed:
                _micro_usd(entry.supplier_cost_usd)
                _micro_usd(entry.rep_price_usd)
    except (ValueError, TypeError):
        logging.getLogger(__name__).warning("config.yaml's price_list is invalid, so it is off")
        return None
    return PriceList(entries) if entries else None


class BlitzShare(BaseModel):
    """This Profile's share of Esoteria's one Blitz key, which the operator sets so that every
    Profile's together stay within Blitz's limits: requests a second (a fraction for less than
    one) and records in a calendar month (UTC)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    requests_a_second: float = Field(gt=0, le=1000)
    records_a_month: int = Field(gt=0, le=1_000_000_000)


def blitz_share() -> BlitzShare | None:
    """config.yaml's `blitz_share:`, read on every call; None when missing or invalid, so Atlas's
    own lookups aren't offered."""
    share = section(load(paths.config_file()), "blitz_share")
    try:
        return BlitzShare.model_validate(share) if share else None
    except ValueError:
        logging.getLogger(__name__).warning("config.yaml's blitz_share is invalid, so it is off")
        return None


def _micro_usd(usd: Decimal) -> int:
    """Dollars as exact millionths of a dollar; ValueError past a millionth."""
    micro = usd * 1_000_000
    if micro != micro.to_integral_value():
        raise ValueError(f"{usd} isn't a whole number of millionths of a dollar.")
    return int(micro)


def youtube_quota(project: str) -> YouTubeQuota:
    raw = section(load(paths.config_file()), "youtube_projects").get(project)
    if raw is None:
        raise ValueError("Configure this YouTube project's allocated console quota before reading.")
    quota = YouTubeQuota.model_validate(raw)
    if quota.retention_policy != "atlas_default" or not quota.retention_review.strip():
        raise ValueError("YouTube retention/deletion terms must be reviewed before reading.")
    if not quota.exclusive_profile:
        raise ValueError("Shared YouTube projects need central quota admission before reading.")
    return quota


class RedditAccess(BaseModel):
    """Operator evidence for the actual commercial application and its supported contract."""

    model_config = ConfigDict(extra="forbid")
    agreement: str = Field(min_length=1, max_length=2048)
    application_id: str = Field(min_length=1, max_length=128)
    reviewed: date
    user_agent: str = Field(min_length=10, max_length=200)
    identity_free: bool = False


def reddit_access(application_id: str | None = None) -> RedditAccess:
    try:
        access = RedditAccess.model_validate(section(load(paths.config_file()), "reddit_access"))
        if (
            access.reviewed > date.today()  # noqa: TID251 - written before the clock rule
            or not access.identity_free
            or application_id is not None
            and access.application_id != application_id
        ):
            raise ValueError()
        research_rate("reddit", "reddit_read")
        return access
    except ValueError:
        raise ValueError(
            "Reddit commercial access and matching pricing/retention review are required."
        ) from None
