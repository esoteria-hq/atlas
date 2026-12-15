"""Wire contracts for Sales command center analytics (`sales.summary`) and campaign/deliverability
health (`sales.campaigns_health`)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

type SalesStageBucket = Literal["leads", "qualified", "proposal", "closing"]
type SalesStageTier = Literal[1, 2, 3, 4]
type DnsCheckState = Literal["pass", "missing", "not_checked"]
type HygieneKind = Literal["past_due", "gone_quiet", "no_next_step", "no_amount"]
type SalesCampaignStatus = Literal["draft", "running", "paused", "stopped", "completed"]


class SalesSummaryParams(BaseModel):
    """Read live Sales pipeline rollups, funnel, deal mix, velocity, hygiene, and sequence guard."""

    model_config = ConfigDict(extra="forbid")


class SalesCurrencyRollup(BaseModel):
    """Per-currency pipeline total; Atlas never naively sums mixed currencies."""

    model_config = ConfigDict(extra="forbid")

    currency: str
    in_play_amount: float
    open_deal_count: int
    closing_amount: float
    closing_deal_count: int


class SalesFunnelStage(BaseModel):
    """One normalized stage of the 4-stage weighted pipeline funnel."""

    model_config = ConfigDict(extra="forbid")

    id: SalesStageBucket
    label: str
    count: int
    amount: float
    currency: str | None = None
    share_pct: float
    source_stages: list[str] = Field(default_factory=list[str])


class SalesDealMixSlice(BaseModel):
    """One account/deal slice of the Deal Mix Breakdown donut."""

    model_config = ConfigDict(extra="forbid")

    key: str
    label: str
    amount: float
    currency: str
    share_pct: float
    deal_count: int


class SalesVelocityPoint(BaseModel):
    """One recorded weekly pipeline snapshot (`W1..W8`)."""

    model_config = ConfigDict(extra="forbid")

    week_key: str
    label: str
    total_amount: float
    deal_count: int
    closing_amount: float
    closing_count: int


class SalesEnrichmentFunnel(BaseModel):
    """Conversion funnel from enriched prospect rows through personalized drafts and replies."""

    model_config = ConfigDict(extra="forbid")

    enriched: int
    personalized: int
    replied: int
    reply_rate_pct: float | None = None
    staged_amount: float | None = None
    staged_currency: str | None = None


class SalesDealHygiene(BaseModel):
    """Deterministic hygiene readout for one open Rolodex deal (keyed by `Deal.key`)."""

    model_config = ConfigDict(extra="forbid")

    deal_key: str
    stage_tier: SalesStageTier
    flags: list[HygieneKind] = Field(default_factory=list[HygieneKind])
    days_quiet: int | None = None
    past_due_days: int | None = None


class SalesSequenceGuardWarning(BaseModel):
    """Warning when a cold prospect or pending email overlaps an active open deal."""

    model_config = ConfigDict(extra="forbid")

    company: str
    deal_key: str
    deal_stage: str
    prospect_count: int
    sample_names: list[str] = Field(default_factory=list[str])


class SalesSummary(BaseModel):
    """Complete Sales command center rollup derived from Rolodex, campaigns, and prospect lists."""

    model_config = ConfigDict(extra="forbid")

    primary_currency: str | None = None
    currencies: list[SalesCurrencyRollup] = Field(default_factory=list[SalesCurrencyRollup])
    active_campaigns: int = 0
    replies_booked: int = 0
    funnel: list[SalesFunnelStage] = Field(default_factory=list[SalesFunnelStage])
    deal_mix: list[SalesDealMixSlice] = Field(default_factory=list[SalesDealMixSlice])
    velocity: list[SalesVelocityPoint] = Field(default_factory=list[SalesVelocityPoint])
    velocity_pct: float | None = None
    enrichment: SalesEnrichmentFunnel | None = None
    deal_hygiene: list[SalesDealHygiene] = Field(default_factory=list[SalesDealHygiene])
    sequence_guard: list[SalesSequenceGuardWarning] = Field(
        default_factory=list[SalesSequenceGuardWarning]
    )


class SalesCampaignsHealthParams(BaseModel):
    """Read campaign reply rates, 7-day rolling reply trajectory, and domain deliverability."""

    model_config = ConfigDict(extra="forbid")

    check_dns: bool = Field(
        default=True,
        description="Run cached non-blocking DNS TXT checks for SPF/DKIM/DMARC on sending domains.",
    )


class SalesCampaignMetric(BaseModel):
    """Per-campaign funnel numbers and computed reply rate %."""

    model_config = ConfigDict(extra="forbid")

    campaign_id: str
    name: str
    status: SalesCampaignStatus
    people: int
    sent: int
    replied: int
    bounced: int
    reply_rate_pct: float | None = None


class SalesTrajectoryDay(BaseModel):
    """One day's sent, replied, and rolling reply rate % for the 7-day trajectory."""

    model_config = ConfigDict(extra="forbid")

    day_iso: str
    label: str
    sent: int
    replied: int
    reply_rate_pct: float


class SalesCampaignTrajectory(BaseModel):
    """7-day rolling reply-rate series for one active campaign."""

    model_config = ConfigDict(extra="forbid")

    campaign_id: str
    name: str
    days: list[SalesTrajectoryDay] = Field(default_factory=list[SalesTrajectoryDay])


class SalesSendingInbox(BaseModel):
    """One connected mail or sequence sending account."""

    model_config = ConfigDict(extra="forbid")

    connection_id: str
    provider: str
    label: str
    account: str


class SalesDeliverability(BaseModel):
    """Deliverability and domain health summary derived from bounces, connections, and DNS."""

    model_config = ConfigDict(extra="forbid")

    domain: str | None = None
    health_score_pct: float | None = None
    total_sent: int = 0
    total_bounced: int = 0
    bounce_rate_pct: float | None = None
    blocked_bounces: int = 0
    spf: DnsCheckState = "not_checked"
    dkim: DnsCheckState = "not_checked"
    dmarc: DnsCheckState = "not_checked"
    inboxes: list[SalesSendingInbox] = Field(default_factory=list[SalesSendingInbox])


class SalesCampaignsHealth(BaseModel):
    """Campaign reply metrics, 7-day rolling reply trajectory, and deliverability health."""

    model_config = ConfigDict(extra="forbid")

    campaigns: list[SalesCampaignMetric] = Field(default_factory=list[SalesCampaignMetric])
    trajectory: list[SalesCampaignTrajectory] = Field(default_factory=list[SalesCampaignTrajectory])
    deliverability: SalesDeliverability
