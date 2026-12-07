"""Canonical wire views for retained campaign plans, chosen routes and actual progress."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.campaign_types import CampaignMode, Requirement
from atlas.work_areas import WorkArea


class CampaignSequenceStep(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    id: str
    subject: str
    body: str
    delay_days: int = Field(default=0, ge=0, le=365)


class CampaignRoute(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    requirements: list[Requirement]
    connection_id: str
    tool: str
    action: str = ""
    provider: str = ""


class CampaignSendWindow(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    days: list[str]
    start: str
    end: str
    timezone: str
    daily_limit: int


class CampaignPlanView(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    name: str
    mode: CampaignMode
    audience: str
    desired_count: int
    exclusions: list[str]
    tone: str
    cta: str
    sequence: list[CampaignSequenceStep]
    routes: list[CampaignRoute]
    requirements: list[Requirement]
    sender_connection_id: str
    sender_accounts: list[str]
    schedule: str
    timezone: str
    prospect_list_id: str | None
    send_window: CampaignSendWindow | None = None
    crm_connection_id: str = ""
    crm_sync: bool = True


class CampaignProgressView(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    people: int = 0
    accepted: int = 0
    scheduled: int = 0
    sent: int = 0
    delivered: int = 0
    replied: int = 0
    unresolved: int = 0
    crm_pending: int = 0


class CampaignView(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    id: str
    revision: int
    status: str
    origin_task_id: str
    session_id: str
    area: WorkArea | None = Field(
        default=None, description="The work area of the chat it was made in; null for none."
    )
    plan: CampaignPlanView
    skill_versions: dict[str, str]
    progress: CampaignProgressView
    blockers: list[str]
    created_at: float
    updated_at: float


class CampaignGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    campaign_id: str
    revision: int | None = Field(default=None, ge=1)


class CampaignGetResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    campaign: CampaignView


class CampaignListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str | None = None
    task_id: str | None = None


class CampaignListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    campaigns: list[CampaignView]
