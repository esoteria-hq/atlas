"""config.yaml's settings for what a profile is supplied with and what it costs: the dated
research rates and quotas of the paid sources a profile reads (`research_rates:`,
`youtube_projects:`, `reddit_access:`), whether an invited guest's Model allowance is used up
(`model_allowance_used_up:`) and what happens when the user's own plan is (`at_plan_limit:`), each
read on every call (`atlas.config` describes the file)."""

import math
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas import paths
from atlas.config_file import load, section

# The line the builder writes in an invited guest's config.yaml as their Model allowance is used up
# (docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md).
MODEL_ALLOWANCE_USED_UP = "model_allowance_used_up"


def model_allowance_used_up(config_file: Path | None = None) -> bool:
    """Whether the builder found this profile's Model allowance used up: no model call goes out on
    Esoteria's key until it lifts the line. `config_file`: another profile's, as root reads it."""
    return load(config_file or paths.config_file()).get(MODEL_ALLOWANCE_USED_UP) is True


# "switch": another connected plan answers, and with none left the work waits for the reset.
# "wait": the work waits for the reset. "ask": it waits for the user to say which.
type AtPlanLimit = Literal["switch", "wait", "ask"]
_AT_PLAN_LIMIT: tuple[AtPlanLimit, ...] = ("switch", "wait", "ask")


def at_plan_limit() -> AtPlanLimit:
    """What Atlas does when the plan its work runs on is used up. Anything else in the file is
    "switch"."""
    given = load(paths.config_file()).get("at_plan_limit")
    chosen: AtPlanLimit | None = next((each for each in _AT_PLAN_LIMIT if each == given), None)
    return chosen or "switch"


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
    if rate.dated > date.today() or not rate.exclusive_profile or not 1 <= bound <= 100000:  # noqa: TID251 - an operator's date, checked against the real calendar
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
            access.reviewed > date.today()  # noqa: TID251 - an operator's date, checked against the real calendar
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
