"""Recorded usage and separately labelled infrastructure and paid-tool estimates."""

from pydantic import BaseModel, ConfigDict, Field


class CostReadParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str | None = None


class ResearchUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    provider_units: int
    reserved_units: int
    estimated_usd: float
    rate_date: str


class CostReadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_billed_usd: float
    paid_tools_estimated_usd: float
    computer_estimated_usd: float
    reserved_or_uncertain_usd: float
    infrastructure_uncertain: bool
    pricing_configured: bool
    storage_month_estimated_usd: float | None
    server_month_estimated_usd: float | None
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0

    research_usage: list[ResearchUsage] = Field(default_factory=list[ResearchUsage])
