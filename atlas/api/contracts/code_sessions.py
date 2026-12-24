"""WebSocket contracts for Atlas Code sessions (`code_session.*`) and git workspace operations
(`code_git.*`)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.code_tools import (
    CodeApprovalMode,
    CodeGitActionKind,
    CodeGitActionResult,
    CodeGitDiffResult,
    CodeGitStatusResult,
    CodeGitWorktreesResult,
)
from atlas.api.contracts.request_keys import Keyed

type CodeEffort = Literal["low", "medium", "high"]
type CodeAdvisorEffort = Literal["low", "medium", "high", "xhigh", "max"]
type CodeGrantScope = Literal["tool", "shell_prefix", "unsandboxed_denied"]
type CodeHarnessKind = Literal["atlas", "claude_code", "codex", "pi", "acp"]
type CodeModelSource = Literal[
    "subscription_claude",
    "subscription_chatgpt",
    "subscription_gemini",
    "saved_key",
    "api_key",
    "profile_default",
]
type CodeModelFamily = Literal["claude", "openai", "gemini", "deepseek", "kimi", "other"]
type CodeSubscriptionPlan = Literal["claude", "chatgpt", "gemini"]
type CodeSubscriptionRole = Literal["primary", "backup", "program"]


class CodeSessionTeammate(BaseModel):
    """The persistent Teammate that launched an Atlas Code session."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str


class CodeSessionView(BaseModel):
    """One Atlas Code session bound to a local or device workspace."""

    model_config = ConfigDict(extra="forbid")

    session_id: str
    workspace_root: str
    device_id: str | None = None
    device_name: str = ""
    branch: str = ""
    repo: str = ""
    approval_mode: CodeApprovalMode = "ask"
    advisor_model: str | None = None
    advisor_effort: CodeAdvisorEffort | None = None
    suggested_advisor_model: str | None = None
    model_override: str | None = None
    effort_override: CodeEffort | None = None
    step_budget: int = 90
    updated_at: float = 0.0
    title: str = ""
    last_activity_at: float | None = None
    harness: str = "atlas"
    external_session_id: str | None = None
    teammate: CodeSessionTeammate | None = None


class CodeSessionCreateParams(Keyed):
    """Create a new Atlas Code session or attach an existing `session_id` to a workspace."""

    model_config = ConfigDict(extra="forbid")

    workspace_root: Annotated[str, Field(min_length=1)]
    session_id: str | None = Field(default=None, min_length=1, max_length=120)
    device_id: str | None = Field(default=None, min_length=1, max_length=120)
    approval_mode: CodeApprovalMode = "ask"
    advisor_model: str | None = Field(default="auto", min_length=1, max_length=120)
    advisor_effort: CodeAdvisorEffort | None = None
    model_override: str | None = Field(default=None, min_length=1, max_length=120)
    step_budget: Annotated[int, Field(ge=1, le=500)] = 90
    harness: Annotated[str, Field(min_length=1, max_length=64)] = "atlas"
    create_worktree: bool = False
    worktree_name: str | None = Field(default=None, min_length=1, max_length=120)


class CodeSessionCreateResult(BaseModel):
    """The created or attached Atlas Code session and its live event epoch."""

    model_config = ConfigDict(extra="forbid")

    session: CodeSessionView
    epoch: str


class CodeSessionGetParams(BaseModel):
    """Read the Atlas Code workspace binding for `session_id`."""

    model_config = ConfigDict(extra="forbid")

    session_id: Annotated[str, Field(min_length=1)]


class CodeSessionGetResult(BaseModel):
    """The bound Atlas Code session, or null when `session_id` is a regular chat."""

    model_config = ConfigDict(extra="forbid")

    session: CodeSessionView | None = None


class CodeSessionListParams(BaseModel):
    """List Atlas Code sessions, most recently updated first."""

    model_config = ConfigDict(extra="forbid")

    limit: Annotated[int, Field(ge=1, le=200)] = 50


class CodeSessionListResult(BaseModel):
    """Atlas Code sessions ordered by most recent update."""

    model_config = ConfigDict(extra="forbid")

    sessions: list[CodeSessionView]


class CodeSessionUpdateParams(Keyed):
    """Update mid-session Atlas Code settings (approval mode, model, advisor, budget, workspace)."""

    model_config = ConfigDict(extra="forbid")

    session_id: Annotated[str, Field(min_length=1)]
    approval_mode: CodeApprovalMode | None = None
    advisor_model: str | None = Field(default=None, max_length=120)
    clear_advisor_model: bool = False
    advisor_effort: CodeAdvisorEffort | None = None
    clear_advisor_effort: bool = False
    model_override: str | None = Field(default=None, max_length=120)
    clear_model_override: bool = False
    effort_override: CodeEffort | None = None
    clear_effort_override: bool = False
    step_budget: Annotated[int, Field(ge=1, le=500)] | None = None
    workspace_root: str | None = Field(default=None, min_length=1)
    device_id: str | None = Field(default=None, min_length=1, max_length=120)
    clear_device_id: bool = False
    harness: str | None = Field(default=None, min_length=1, max_length=64)


class CodeSessionUpdateResult(BaseModel):
    """The updated Atlas Code session."""

    model_config = ConfigDict(extra="forbid")

    session: CodeSessionView


class CodeSessionDetachParams(Keyed):
    """Detach the Atlas Code workspace binding from `session_id`."""

    model_config = ConfigDict(extra="forbid")

    session_id: Annotated[str, Field(min_length=1)]


class CodeSessionDetachResult(BaseModel):
    """Confirmation that the workspace binding was removed."""

    model_config = ConfigDict(extra="forbid")

    detached: bool


class CodeSessionGitStatusParams(BaseModel):
    """Read git status for a bound Atlas Code session or explicit workspace path."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, min_length=1)
    workspace_root: str | None = Field(default=None, min_length=1)
    device_id: str | None = Field(default=None, min_length=1)


class CodeSessionGitDiffParams(BaseModel):
    """Read unified git diff for a bound Atlas Code session or explicit workspace path."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, min_length=1)
    workspace_root: str | None = Field(default=None, min_length=1)
    device_id: str | None = Field(default=None, min_length=1)
    path: str | None = None
    staged: bool = False


class CodeSessionGitWorktreesParams(BaseModel):
    """List git worktrees and branches for a bound Atlas Code session or workspace path."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, min_length=1)
    workspace_root: str | None = Field(default=None, min_length=1)
    device_id: str | None = Field(default=None, min_length=1)


class CodeSessionGitActionParams(Keyed):
    """Run an explicit user-triggered git action on a bound Atlas Code session or workspace."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, min_length=1)
    workspace_root: str | None = Field(default=None, min_length=1)
    device_id: str | None = Field(default=None, min_length=1)
    action: CodeGitActionKind
    paths: list[str] = Field(default_factory=list[str])
    message: str | None = None
    branch: str | None = None
    worktree_path: str | None = None
    base_branch: str | None = None
    title: str | None = None
    body: str | None = None
    draft: bool = False
    patch: str | None = None


class CodeGitReposParams(BaseModel):
    """List discoverable local and recent git repositories for the Atlas Code repo picker."""

    model_config = ConfigDict(extra="forbid")

    root: str | None = Field(default=None, min_length=1)
    device_id: str | None = Field(default=None, min_length=1)
    limit: Annotated[int, Field(ge=1, le=200)] = 50


class CodeGitRepoEntry(BaseModel):
    """One local git repository candidate for attaching to an Atlas Code session."""

    model_config = ConfigDict(extra="forbid")

    name: str
    path: str
    branch: str = ""
    repo: str = ""
    device_id: str | None = None
    last_used_at: float | None = None


class CodeGitReposResult(BaseModel):
    """Discoverable local git repositories, most recently used first."""

    model_config = ConfigDict(extra="forbid")

    repos: list[CodeGitRepoEntry]


class CodeSessionFilesParams(BaseModel):
    """List workspace files for `@file` autocomplete in an Atlas Code session."""

    model_config = ConfigDict(extra="forbid")

    session_id: Annotated[str, Field(min_length=1)]
    pattern: str | None = None
    limit: Annotated[int, Field(ge=1, le=500)] = 200


class CodeSessionFilesResult(BaseModel):
    """Workspace-relative file paths for `@file` autocomplete."""

    model_config = ConfigDict(extra="forbid")

    files: list[str]
    truncated: bool = False


class CodeSessionRunCommandParams(Keyed):
    """Run an explicit user-entered shell command inside an Atlas Code session's workspace."""

    model_config = ConfigDict(extra="forbid")

    session_id: Annotated[str, Field(min_length=1)]
    command: Annotated[str, Field(min_length=1)]
    seconds: Annotated[int, Field(ge=1, le=240)] = 60
    cwd: str | None = None


class CodeSessionRunCommandResult(BaseModel):
    """Outcome of a user-entered command run from the Atlas Code Terminal pane."""

    model_config = ConfigDict(extra="forbid")

    command: str
    exit_code: int | None = None
    output: str
    timed_out: bool = False
    truncated: bool = False
    sandboxed: bool = True
    spilled_path: str | None = None


class CodeSkillEntry(BaseModel):
    """One repo-local coding skill discovered in an Atlas Code workspace."""

    model_config = ConfigDict(extra="forbid")

    name: str
    category: str
    description: str = ""
    path: str


class CodeSkillCategoryView(BaseModel):
    """One collapsed category in the hierarchical coding skill catalog."""

    model_config = ConfigDict(extra="forbid")

    name: str
    count: int
    summary: str = ""


class CodeSessionSkillsParams(BaseModel):
    """List hierarchical coding skills discovered for an Atlas Code session's workspace."""

    model_config = ConfigDict(extra="forbid")

    session_id: Annotated[str, Field(min_length=1)]
    category: str | None = None


class CodeSessionSkillsResult(BaseModel):
    """Hierarchical categories and matching coding skills for an Atlas Code workspace."""

    model_config = ConfigDict(extra="forbid")

    categories: list[CodeSkillCategoryView] = Field(default_factory=list[CodeSkillCategoryView])
    skills: list[CodeSkillEntry] = Field(default_factory=list[CodeSkillEntry])


class CodeTurnCheckpointView(BaseModel):
    """One turn-level workspace snapshot taken before an Atlas Code turn."""

    model_config = ConfigDict(extra="forbid")

    checkpoint_id: str
    session_id: str
    turn_index: int
    tree_sha: str
    label: str = ""
    created_at: float


class CodeSessionCheckpointsParams(BaseModel):
    """List turn-level file checkpoints recorded for an Atlas Code session."""

    model_config = ConfigDict(extra="forbid")

    session_id: Annotated[str, Field(min_length=1)]
    limit: Annotated[int, Field(ge=1, le=100)] = 30


class CodeSessionCheckpointsResult(BaseModel):
    """Turn-level workspace snapshots for an Atlas Code session, newest first."""

    model_config = ConfigDict(extra="forbid")

    checkpoints: list[CodeTurnCheckpointView] = Field(default_factory=list[CodeTurnCheckpointView])


class CodeSessionRestoreCheckpointParams(Keyed):
    """Restore an Atlas Code workspace back to a previously snapshotted turn checkpoint."""

    model_config = ConfigDict(extra="forbid")

    session_id: Annotated[str, Field(min_length=1)]
    checkpoint_id: Annotated[str, Field(min_length=1)]


class CodeSessionRestoreCheckpointResult(BaseModel):
    """Outcome of restoring an Atlas Code workspace to a turn checkpoint."""

    model_config = ConfigDict(extra="forbid")

    restored: bool
    checkpoint_id: str
    tree_sha: str
    summary: str


class CodeSessionGrantParams(Keyed):
    """Record a session-scoped approval allow rule (`Allow for session`) for Atlas Code."""

    model_config = ConfigDict(extra="forbid")

    session_id: Annotated[str, Field(min_length=1)]
    scope: CodeGrantScope
    pattern: Annotated[str, Field(min_length=1, max_length=240)]


class CodeSessionGrantResult(BaseModel):
    """Confirmation that a session-scoped allow rule was recorded."""

    model_config = ConfigDict(extra="forbid")

    granted: bool
    session_id: str
    scope: CodeGrantScope
    pattern: str


class CodeHarnessChoice(BaseModel):
    """One selectable coding harness in an Atlas Code session."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    kind: CodeHarnessKind
    command: str = ""
    installed: bool = False
    description: str = ""


class CodeSessionHarnessesParams(BaseModel):
    """List selectable coding harnesses and their local installation status."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, min_length=1)


class CodeSessionHarnessesResult(BaseModel):
    """Available built-in and pluggable external coding harnesses."""

    model_config = ConfigDict(extra="forbid")

    harnesses: list[CodeHarnessChoice] = Field(default_factory=list[CodeHarnessChoice])


class CodeModelChoice(BaseModel):
    """One selectable writer or reviewer model backed by a connected subscription, saved key,
    configured API key, or profile default."""

    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    family: CodeModelFamily
    source: CodeModelSource
    source_label: str
    is_default: bool = False


class CodeSessionModelsParams(BaseModel):
    """List models currently available to run as writer or reviewer in an Atlas Code session."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, min_length=1)


class CodeSubscriptionCapability(BaseModel):
    """One connected or locally available $0 subscription plan and its Atlas Code capabilities."""

    model_config = ConfigDict(extra="forbid")

    name: CodeSubscriptionPlan
    role: CodeSubscriptionRole
    cli_available: bool
    native_harness: bool
    external_harness: str
    cooling_down: bool = False
    resets_at: float | None = None
    active_fallback: Literal["claude", "chatgpt"] | None = None


class CodeSessionModelsResult(BaseModel):
    """Selectable writer and reviewer models plus the active default, suggested Fusion critic,
    and connected subscription capabilities."""

    model_config = ConfigDict(extra="forbid")

    default_model: str
    default_label: str
    default_source_label: str
    suggested_advisor_model: str
    models: list[CodeModelChoice] = Field(default_factory=list[CodeModelChoice])
    subscriptions: list[CodeSubscriptionCapability] = Field(
        default_factory=list[CodeSubscriptionCapability]
    )


__all__ = [
    "CodeAdvisorEffort",
    "CodeEffort",
    "CodeGitActionResult",
    "CodeGitDiffResult",
    "CodeGitRepoEntry",
    "CodeGitReposParams",
    "CodeGitReposResult",
    "CodeGitStatusResult",
    "CodeGitWorktreesResult",
    "CodeGrantScope",
    "CodeHarnessChoice",
    "CodeHarnessKind",
    "CodeModelChoice",
    "CodeModelFamily",
    "CodeModelSource",
    "CodeSessionCheckpointsParams",
    "CodeSessionCheckpointsResult",
    "CodeSessionCreateParams",
    "CodeSessionCreateResult",
    "CodeSessionDetachParams",
    "CodeSessionDetachResult",
    "CodeSessionFilesParams",
    "CodeSessionFilesResult",
    "CodeSessionGetParams",
    "CodeSessionGetResult",
    "CodeSessionGitActionParams",
    "CodeSessionGitDiffParams",
    "CodeSessionGitStatusParams",
    "CodeSessionGitWorktreesParams",
    "CodeSessionGrantParams",
    "CodeSessionGrantResult",
    "CodeSessionHarnessesParams",
    "CodeSessionHarnessesResult",
    "CodeSessionListParams",
    "CodeSessionListResult",
    "CodeSessionModelsParams",
    "CodeSessionModelsResult",
    "CodeSessionRestoreCheckpointParams",
    "CodeSessionRestoreCheckpointResult",
    "CodeSessionRunCommandParams",
    "CodeSessionRunCommandResult",
    "CodeSessionSkillsParams",
    "CodeSessionSkillsResult",
    "CodeSessionTeammate",
    "CodeSessionUpdateParams",
    "CodeSessionUpdateResult",
    "CodeSessionView",
    "CodeSkillCategoryView",
    "CodeSkillEntry",
    "CodeSubscriptionCapability",
    "CodeSubscriptionPlan",
    "CodeSubscriptionRole",
    "CodeTurnCheckpointView",
]
