"""Campaign plan tool schemas describe bounded intentions without a second provider catalog."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.campaign_types import CampaignMode, Requirement
from atlas.tools.registry import JsonObject, parameters_from_model

type _Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class CampaignSendWindowParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: list[_Weekday]
    start: str
    end: str
    timezone: str
    daily_limit: int = Field(ge=1, le=10000)


class CampaignSequenceStepParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(max_length=64)
    subject: str = Field(max_length=1000)
    body: str = Field(max_length=20000)
    delay_days: int | None = Field(default=None, ge=0, le=365)


class CampaignRouteParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requirements: list[Requirement] = Field(
        max_length=8,
        json_schema_extra={"uniqueItems": True},
    )
    connection_id: str
    tool: str
    action_name: str | None = Field(default=None, alias="action")
    provider: str | None = Field(default=None)


class _CampaignPlanBaseParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    crm_connection_id: str | None = Field(default=None, max_length=200)
    crm_sync: bool | None = Field(default=None)
    exclusions: list[str] | None = Field(default=None, max_length=100)
    tone: str | None = Field(default=None, max_length=1000)
    cta: str | None = Field(default=None, max_length=1000)
    requirements: list[Requirement] | None = Field(
        default=None,
        max_length=8,
        json_schema_extra={"uniqueItems": True},
    )
    prospect_list_id: str | None = Field(default=None)
    sender_connection_id: str | None = Field(default=None)
    sender_accounts: list[str] | None = Field(default=None, max_length=100)
    schedule: str | None = Field(
        default=None,
        description="now or an ISO timestamp with timezone; unresolved wording cannot send.",
    )
    timezone: str | None = Field(default=None)
    send_window: CampaignSendWindowParams | None = Field(default=None)
    sequence: list[CampaignSequenceStepParams] | None = Field(default=None, max_length=20)
    routes: list[CampaignRouteParams] | None = Field(default=None, max_length=30)


class CampaignPlanChangesParams(_CampaignPlanBaseParams):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    mode: CampaignMode | None = Field(default=None)
    audience: str | None = Field(default=None, min_length=1, max_length=4000)
    desired_count: int | None = Field(default=None, ge=1, le=10000)


class CampaignPlanParams(_CampaignPlanBaseParams):
    name: str = Field(min_length=1, max_length=200)
    mode: CampaignMode
    audience: str = Field(min_length=1, max_length=4000)
    desired_count: int = Field(ge=1, le=10000)


def plan_schema(*, changes: bool = False) -> JsonObject:
    return parameters_from_model(CampaignPlanChangesParams if changes else CampaignPlanParams)
