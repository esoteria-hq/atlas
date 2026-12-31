"""Persistent Teammates over the WebSocket: roster, profiles, private memories, and handoffs."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.approvals import ApprovalKind
from atlas.api.contracts.code_tools import CodeApprovalMode
from atlas.api.contracts.events import Effort
from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.routines import RoutineStuckFix
from atlas.api.contracts.teammate_outcomes import TeammateOutcomeSummary

type TeammateMemoryKind = Literal["profile", "journal"]
type HandoffDirection = Literal["incoming", "outgoing"]


class MessageHandoffView(BaseModel):
    """Structured bot-to-bot handoff metadata attached to a teammate message."""

    model_config = ConfigDict(extra="forbid")

    direction: HandoffDirection
    from_teammate_id: str
    from_teammate_name: str
    to_teammate_id: str
    to_teammate_name: str
    title: str
    hop_count: int = 0


class PrimaryDeliveryLink(BaseModel):
    """Link from a Home card or brief to the Primary teammate message that delivered it."""

    model_config = ConfigDict(extra="forbid")

    teammate_id: str
    session_id: str
    message_id: int
    delivered_at: float | None = None


class TeammateView(BaseModel):
    """One persistent Teammate as the desktop roster and settings show it."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    label: str
    description: str
    avatar_color: str
    avatar_shape: str
    is_primary: bool
    hidden: bool
    pinned: bool
    session_id: str
    model_override: str | None = None
    effort_override: Effort | None = None
    created_by_teammate_id: str | None = None
    created_at: float
    updated_at: float
    memory_count: int = 0
    routine_count: int = 0
    skill_count: int = 0
    template_slug: str | None = None
    working: bool = False
    coding_count: int = 0
    waiting_count: int = 0
    last_activity_at: float | None = None
    active_outcome: TeammateOutcomeSummary | None = None


class TeammateMemoryView(BaseModel):
    """One entry in a Teammate's private profile or dated journal."""

    model_config = ConfigDict(extra="forbid")

    id: str
    teammate_id: str
    kind: TeammateMemoryKind
    fact: str
    learned_at: float
    source_session_id: str | None = None


class TeammateListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    include_hidden: bool = False


class TeammateListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teammates: list[TeammateView]


class TeammateGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)


class TeammateGetResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teammate: TeammateView


class TeammateCreateParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80, pattern=r"\S")
    label: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=8000)
    avatar_color: str = Field(default="ink", min_length=1, max_length=32)
    avatar_shape: str = Field(default="circle", min_length=1, max_length=32)
    is_primary: bool = False
    model_override: str | None = Field(default=None, min_length=1, max_length=200)
    effort_override: Effort | None = None
    created_by_teammate_id: str | None = Field(default=None, min_length=1, max_length=128)
    kickstart: bool = False


class TeammateCreateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teammate: TeammateView


class TeammateUpdateParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)
    name: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"\S")
    label: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=8000)
    avatar_color: str | None = Field(default=None, min_length=1, max_length=32)
    avatar_shape: str | None = Field(default=None, min_length=1, max_length=32)
    hidden: bool | None = None
    pinned: bool | None = None
    model_override: str | None = Field(default=None, min_length=1, max_length=200)
    effort_override: Effort | None = None


class TeammateUpdateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teammate: TeammateView


class TeammateSetPrimaryParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)


class TeammateSetPrimaryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teammate: TeammateView


class TeammateResetParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)


class TeammateResetResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teammate: TeammateView


class TeammateDeleteParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)


class TeammateDeleteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deleted_id: str


class TeammateKickstartParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)


class TeammateKickstartResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    started: bool
    task_id: str | None = None


class TeammateMemoriesParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)
    kind: TeammateMemoryKind | None = None
    limit: int = Field(default=100, ge=1, le=500)


class TeammateMemoriesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memories: list[TeammateMemoryView]


class TeammateMemoryWriteParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    teammate_id: str = Field(min_length=1, max_length=128)
    memory_id: str | None = Field(default=None, min_length=1, max_length=128)
    fact: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    kind: TeammateMemoryKind = "profile"


class TeammateMemoryWriteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memory: TeammateMemoryView


class TeammateMemoryDeleteParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    teammate_id: str = Field(min_length=1, max_length=128)
    memory_id: str = Field(min_length=1, max_length=128)


class TeammateMemoryDeleteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deleted: bool


class TeammateApprovalAttention(BaseModel):
    """A pending approval card waiting on the user for a Teammate."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["approval"] = "approval"
    teammate_id: str
    teammate_name: str
    teammate_label: str
    teammate_session_id: str
    card_id: str
    card_kind: ApprovalKind
    title: str
    summary: str
    created_at: float


class TeammateQuestionAttention(BaseModel):
    """A pending blocking question waiting on the user for a Teammate."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["question"] = "question"
    teammate_id: str
    teammate_name: str
    teammate_label: str
    teammate_session_id: str
    question_id: str
    task_id: str
    title: str
    summary: str
    created_at: float


class TeammateStuckRoutineAttention(BaseModel):
    """A Teammate-owned routine currently recorded in `routine_stuck`."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["stuck_routine"] = "stuck_routine"
    teammate_id: str
    teammate_name: str
    teammate_label: str
    teammate_session_id: str
    routine_id: str
    task_id: str | None = None
    title: str
    summary: str
    fix: RoutineStuckFix
    connector: str | None = None
    question: str | None = None
    created_at: float


class TeammateLoginAttention(BaseModel):
    """A pending site sign-in card waiting on the user for a Teammate's routine."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["login"] = "login"
    teammate_id: str
    teammate_name: str
    teammate_label: str
    teammate_session_id: str
    task_id: str
    routine_id: str
    origin: str
    address: str
    title: str
    summary: str
    created_at: float


class TeammateConnectAttention(BaseModel):
    """A pending app connection card waiting on the user for a Teammate or its routine."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["connect"] = "connect"
    teammate_id: str
    teammate_name: str
    teammate_label: str
    teammate_session_id: str
    card_id: str
    session_id: str
    task_id: str | None = None
    connector: str
    title: str
    summary: str
    created_at: float


type TeammateAttentionItem = Annotated[
    TeammateApprovalAttention
    | TeammateQuestionAttention
    | TeammateStuckRoutineAttention
    | TeammateLoginAttention
    | TeammateConnectAttention,
    Field(discriminator="kind"),
]


class TeammateAttentionParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teammate_id: str | None = Field(default=None, min_length=1, max_length=128)
    include_hidden: bool = False


class TeammateAttentionResult(BaseModel):
    """Every item currently waiting on the user across active Teammates, newest first."""

    model_config = ConfigDict(extra="forbid")

    items: list[TeammateAttentionItem]


class TeammateChangedPayload(BaseModel):
    """A Teammate was created, updated, promoted, reset, or deleted; clients refresh the roster."""

    model_config = ConfigDict(extra="forbid")

    teammate_id: str | None = None


type TemplatePluginStatus = Literal["connected", "needs_reconnect", "available", "unavailable"]


class TeammateTemplatePluginView(BaseModel):
    """One app/plugin declared by a marketplace teammate template and its Atlas availability."""

    model_config = ConfigDict(extra="forbid")

    plugin_id: str
    name: str
    description: str
    status: TemplatePluginStatus
    atlas_connector_id: str | None = None
    atlas_connector_name: str | None = None


class TeammateTemplateSummaryView(BaseModel):
    """Lightweight catalog entry for one marketplace teammate template."""

    model_config = ConfigDict(extra="forbid")

    slug: str
    name: str
    title: str
    description: str
    avatar_color: str
    avatar_shape: str
    category: str | None = None
    categories: list[str]
    creator_name: str
    creator_handle: str | None = None
    memory_count: int
    skill_count: int
    routine_count: int
    plugin_count: int
    getting_started_skill: str | None = None
    plugins: list[TeammateTemplatePluginView]


type TemplateMemoryKind = Literal["profile", "log"]


class TeammateTemplateMemoryView(BaseModel):
    """One verbatim memory carried by a marketplace teammate template."""

    model_config = ConfigDict(extra="forbid")

    kind: TemplateMemoryKind | None = None
    content: str
    created_at: str | None = None


class TeammateTemplateSkillView(BaseModel):
    """One verbatim skill carried by a marketplace teammate template."""

    model_config = ConfigDict(extra="forbid")

    name: str
    slug: str
    bundled_slug: str
    description: str
    content: str


class TeammateTemplateRoutineView(BaseModel):
    """One verbatim routine carried by a marketplace teammate template."""

    model_config = ConfigDict(extra="forbid")

    slug: str
    name: str
    description: str
    content: str


class TeammateTemplateDetailView(BaseModel):
    """Complete verbatim marketplace teammate template for inspection."""

    model_config = ConfigDict(extra="forbid")

    summary: TeammateTemplateSummaryView
    memories: list[TeammateTemplateMemoryView]
    skills: list[TeammateTemplateSkillView]
    routines: list[TeammateTemplateRoutineView]


class TeammateTemplatesParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TeammateTemplatesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categories: list[str]
    templates: list[TeammateTemplateSummaryView]


class TeammateTemplateGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1, max_length=128)


class TeammateTemplateGetResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template: TeammateTemplateDetailView


class TeammateCreateFromTemplateParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1, max_length=128)
    kickstart: bool = True


class TeammateCreateFromTemplateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teammate: TeammateView


class TeammateSkillView(BaseModel):
    """One private skill saved for an active Teammate."""

    model_config = ConfigDict(extra="forbid")

    slug: str
    name: str
    description: str
    content: str


class TeammateSkillsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)


class TeammateSkillsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skills: list[TeammateSkillView]


type TeammateCodeSessionState = Literal["working", "needs_you", "done", "failed", "stopped", "idle"]


class TeammateCodeSessionCard(BaseModel):
    """Live status card for one Atlas Code session delegated by a Teammate."""

    model_config = ConfigDict(extra="forbid")

    code_session_id: str
    teammate_id: str
    task_id: str | None = None
    title: str
    repo: str
    branch: str
    workspace_root: str
    device_name: str = ""
    approval_mode: CodeApprovalMode = "auto"
    state: TeammateCodeSessionState
    note: str = ""
    created_at: float
    updated_at: float
    finished_at: float | None = None


class TeammateCodeSessionsParams(BaseModel):
    """List Atlas Code sessions delegated by one Teammate."""

    model_config = ConfigDict(extra="forbid")

    teammate_id: str = Field(min_length=1, max_length=128)
    limit: Annotated[int, Field(ge=1, le=50)] = 20


class TeammateCodeSessionsResult(BaseModel):
    """Delegated Atlas Code session cards for a Teammate, newest activity first."""

    model_config = ConfigDict(extra="forbid")

    sessions: list[TeammateCodeSessionCard]


__all__ = [
    "HandoffDirection",
    "MessageHandoffView",
    "PrimaryDeliveryLink",
    "TeammateApprovalAttention",
    "TeammateAttentionItem",
    "TeammateAttentionParams",
    "TeammateAttentionResult",
    "TeammateChangedPayload",
    "TeammateCodeSessionCard",
    "TeammateCodeSessionState",
    "TeammateCodeSessionsParams",
    "TeammateCodeSessionsResult",
    "TeammateConnectAttention",
    "TeammateCreateFromTemplateParams",
    "TeammateCreateFromTemplateResult",
    "TeammateCreateParams",
    "TeammateCreateResult",
    "TeammateDeleteParams",
    "TeammateDeleteResult",
    "TeammateGetParams",
    "TeammateGetResult",
    "TeammateKickstartParams",
    "TeammateKickstartResult",
    "TeammateListParams",
    "TeammateListResult",
    "TeammateLoginAttention",
    "TeammateMemoriesParams",
    "TeammateMemoriesResult",
    "TeammateOutcomeSummary",
    "TeammateMemoryDeleteParams",
    "TeammateMemoryDeleteResult",
    "TeammateMemoryKind",
    "TeammateMemoryView",
    "TeammateMemoryWriteParams",
    "TeammateMemoryWriteResult",
    "TeammateQuestionAttention",
    "TeammateResetParams",
    "TeammateResetResult",
    "TeammateSetPrimaryParams",
    "TeammateSetPrimaryResult",
    "TeammateSkillView",
    "TeammateSkillsParams",
    "TeammateSkillsResult",
    "TeammateStuckRoutineAttention",
    "TeammateTemplateDetailView",
    "TeammateTemplateGetParams",
    "TeammateTemplateGetResult",
    "TeammateTemplateMemoryView",
    "TeammateTemplatePluginView",
    "TeammateTemplateRoutineView",
    "TeammateTemplateSkillView",
    "TeammateTemplateSummaryView",
    "TeammateTemplatesParams",
    "TeammateTemplatesResult",
    "TeammateUpdateParams",
    "TeammateUpdateResult",
    "TeammateView",
    "TemplateMemoryKind",
    "TemplatePluginStatus",
]
