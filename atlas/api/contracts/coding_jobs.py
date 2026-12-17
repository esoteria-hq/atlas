"""The coding job card on the wire: under the latest message
of Atlas's that lists the job
(SendToUser `coding_jobs`), never in place of its words."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed
from atlas.coding_agent_kinds import CodingExecutionMode, CodingWorkspaceMode

# waiting, starting and working: under way (waiting: its turn, while the machine it runs on already
# runs as many of its coding agent's jobs as it may; it starts on its own when one ends). done,
# failed, stopped: how it ended (stopped: the user's Stop on
# the card or of the chat, or Atlas's cancel). unknown: nothing said how it ended by its time limit.
type CodingJobState = Literal[
    "waiting", "starting", "working", "done", "failed", "stopped", "unknown"
]
# Where the coding agent runs: the user's cloud computer, or a computer of theirs whose Atlas app
# takes coding jobs (a Mac or a Linux computer), "mac" as when only a Mac's did.
type CodingJobPlace = Literal["cloud_computer", "mac"]
# What the user calls that computer of theirs, as "On your …" names it.
type CodingJobComputer = Literal["Mac", "computer"]
# A pull request's state as GitHub last told it.
type CodingJobPullRequestState = Literal["draft", "open", "merged", "closed"]
# A file the job saved: a picture or recording shows as a tile, anything else as a file chip.
type CodingJobArtifactKind = Literal["image", "video", "file"]


class CodingJobChanges(BaseModel):
    """What the job changed as git counts it."""

    model_config = ConfigDict(extra="forbid")
    added: int
    removed: int
    files: int


class CodingJobPullRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str
    state: CodingJobPullRequestState


class CodingJobArtifact(BaseModel):
    """A file the job saved and its report names: where it is on the machine the job ran on, and,
    once Atlas kept a copy (a cloud computer job's, at its end), that copy's published file id,
    which the chat's files show it by; a Mac job's stays on the Mac at `path`."""

    model_config = ConfigDict(extra="forbid")
    name: str
    kind: CodingJobArtifactKind
    bytes: int = Field(description="Its size in bytes; 0 when unknown.")
    path: str
    file_id: str | None = None


class CodingJobCard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(description="The job's id, which a message lists to show this card.")
    session_id: str
    title: str
    agent: str = Field(
        description=(
            'The coding agent as the user reads it: "Atlas\'s coding agent", "Pi", a configured'
            ' open-source ACP harness, or "Claude Code" / "Codex".'
        )
    )
    where: CodingJobPlace
    computer: CodingJobComputer | None = Field(
        default=None,
        description="The user's computer it runs on, by its platform; null on the cloud computer.",
    )
    project: str = Field(
        description=(
            "The Repository as owner/name, the user's Project folder by its name, or \"New "
            "project\" for one not on GitHub (never a folder's path)."
        )
    )
    state: CodingJobState
    branch: str | None = Field(
        default=None,
        description=(
            "The branch it works on, when it reads as words; null for Atlas's own `atlas/job-<id>`."
        ),
    )
    changes: CodingJobChanges | None = None
    pull_request: CodingJobPullRequest | None = None
    artifacts: list[CodingJobArtifact] = Field(default_factory=list[CodingJobArtifact])
    error: str | None = Field(
        default=None,
        description="One-line reason the job failed, when state is failed; null otherwise.",
    )
    started_at: float


class CodingJobCardPayload(BaseModel):
    """A coding job started (during its CodingAgent launch step) or moved on: working, ended, or
    stopped. Sent to the chat that launched it and each chat watching it."""

    model_config = ConfigDict(extra="forbid")
    card: CodingJobCard


class CodingJobListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str | None = None
    limit: int = Field(default=60, ge=1, le=200)


class CodingJobListResult(BaseModel):
    """The chat's jobs (oldest first) when `session_id` is given, or recent active and finished
    jobs across chats (newest first) when `session_id` is omitted."""

    model_config = ConfigDict(extra="forbid")
    cards: list[CodingJobCard]


class CodingJobStopParams(Keyed):
    """The card's Stop, sent under the request key the press made once."""

    job_id: str


class CodingJobStopResult(BaseModel):
    """The card as the job now stands."""

    model_config = ConfigDict(extra="forbid")
    card: CodingJobCard


class CodingJobWorkParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: str


class CodingJobStep(BaseModel):
    """One tool the coding agent ran: its own name for it, how it went, and what it was for."""

    model_config = ConfigDict(extra="forbid")
    tool: str
    status: str
    title: str
    output: str | None = None


type CodingJobRole = Literal["user", "assistant"]


class CodingJobEntry(BaseModel):
    """One message of the job's conversation: what it was asked (`user`, Atlas's brief or a
    follow-up) or what the coding agent said, with the steps it took then."""

    model_config = ConfigDict(extra="forbid")
    role: CodingJobRole
    text: str
    steps: list[CodingJobStep] = Field(default_factory=list[CodingJobStep])


type CodingPermissionOptionKind = Literal[
    "allow_once", "allow_always", "reject_once", "reject_always", "other"
]


class CodingPermissionOption(BaseModel):
    """One permission choice offered by an interactive coding harness."""

    model_config = ConfigDict(extra="forbid")
    id: str
    label: str
    kind: CodingPermissionOptionKind = "allow_once"


class CodingPendingPermission(BaseModel):
    """An active permission prompt waiting for the user in Build mode."""

    model_config = ConfigDict(extra="forbid")
    request_id: str
    tool: str
    title: str
    command: str | None = None
    options: list[CodingPermissionOption] = Field(default_factory=list[CodingPermissionOption])


class CodingJobWorkResult(BaseModel):
    """The job's own work as it stands, for its view (the card's Open): its card, its
    conversation oldest first (`cut` when only the newest part was kept), and its summary and
    commits once known. `unavailable` says why its steps can't be read now (a job on the Mac keeps
    them there; the cloud computer asleep or out of reach), its card and summary still shown."""

    model_config = ConfigDict(extra="forbid")
    card: CodingJobCard
    entries: list[CodingJobEntry]
    cut: bool = False
    summary: str | None = None
    commits: list[str] = Field(default_factory=list[str])
    unavailable: str | None = None
    diff: str | None = None
    pending_permission: CodingPendingPermission | None = None


class CodingJobProgressPayload(BaseModel):
    """Real-time streamed progress for a coding job (entries, change counts, pending approval)."""

    model_config = ConfigDict(extra="forbid")
    job_id: str
    session_id: str
    entries: list[CodingJobEntry] = Field(default_factory=list[CodingJobEntry])
    cut: bool = False
    changes: CodingJobChanges | None = None
    pending_permission: CodingPendingPermission | None = None


class CodingJobFileChange(BaseModel):
    """One file changed by the coding job since it started."""

    model_config = ConfigDict(extra="forbid")
    path: str
    added: int = 0
    removed: int = 0
    binary: bool = False


class CodingJobDiffParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: str


class CodingJobDiffResult(BaseModel):
    """Changed files and bounded unified diff for a coding job, read where it runs."""

    model_config = ConfigDict(extra="forbid")
    files: list[CodingJobFileChange] = Field(default_factory=list[CodingJobFileChange])
    patch: str = ""
    truncated: bool = False
    unavailable: str | None = None


type CodingJobReplyMode = Literal["queue", "steer", "interrupt"]


class CodingJobReplyParams(Keyed):
    """Direct user follow-up or retry sent from a coding job's card or side pane."""

    job_id: str
    text: str = Field(min_length=1, max_length=20_000)
    mode: CodingJobReplyMode = "steer"


class CodingJobReplyResult(BaseModel):
    """The card as the job stands after taking the follow-up."""

    model_config = ConfigDict(extra="forbid")
    card: CodingJobCard


class CodingJobOpenFolderParams(BaseModel):
    """Ask the user's computer to reveal a local coding job's repository folder."""

    model_config = ConfigDict(extra="forbid")
    job_id: str


class CodingJobOpenFolderResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opened: bool


class CodingJobProjectItem(BaseModel):
    """One local git project folder available to attach directly to a chat."""

    model_config = ConfigDict(extra="forbid")
    name: str
    path: str
    branch: str | None = None
    repo: str | None = None


class CodingJobProjectsParams(BaseModel):
    """List local project folders and picked GitHub repositories for the coding composer."""

    model_config = ConfigDict(extra="forbid")


class CodingJobProjectsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    projects: list[CodingJobProjectItem] = Field(default_factory=list[CodingJobProjectItem])
    repositories: list[str] = Field(default_factory=list[str])
    computer_connected: bool = False
    computer_name: str | None = None


class CodingJobFilesParams(BaseModel):
    """List tracked files in a local project folder or active coding job for @file mentions."""

    model_config = ConfigDict(extra="forbid")
    folder: str | None = None
    job_id: str | None = None
    query: str = ""
    limit: int = Field(default=60, ge=1, le=200)


class CodingJobFilesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    files: list[str] = Field(default_factory=list[str])


class CodingJobStartDirectParams(Keyed):
    """Start a direct coding session inside a chat without an intermediate LLM hop."""

    session_id: str | None = None
    prompt: str = Field(min_length=1, max_length=20_000)
    folder: str | None = None
    repo: str | None = None
    new_repo: bool = False
    agent: str | None = None
    model: str | None = None
    place: CodingJobPlace | None = None
    mode: CodingExecutionMode = "auto"
    workspace_mode: CodingWorkspaceMode = "worktree"
    skills: list[str] = Field(default_factory=list[str], max_length=20)
    title: str | None = None


class CodingJobStartDirectResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str
    card: CodingJobCard


class CodingJobHandoffParams(Keyed):
    """Hand off an existing coding job to another harness on the same repo/branch."""

    job_id: str
    target_agent: str = Field(min_length=1, max_length=64)
    model: str | None = None
    note: str | None = Field(default=None, max_length=4_000)


class CodingJobHandoffResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    card: CodingJobCard


type CodingJobPermissionDecision = Literal["allow_once", "allow_always", "deny"]


class CodingJobPermissionReplyParams(Keyed):
    """Answer a coding harness's live permission prompt."""

    job_id: str
    request_id: str = Field(min_length=1, max_length=200)
    decision: CodingJobPermissionDecision
    option_id: str | None = None


class CodingJobPermissionReplyResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool


type CodingJobGitActionKind = Literal["commit", "push_pr", "open_editor"]


class CodingJobGitActionParams(Keyed):
    """Run a direct git or editor action on a local coding job from the review side pane."""

    job_id: str
    action: CodingJobGitActionKind
    message: str | None = Field(default=None, max_length=500)
    editor: str | None = Field(default=None, max_length=64)


class CodingJobGitActionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: bool
    detail: str
    pr_url: str | None = None
