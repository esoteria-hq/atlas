"""A coding job on the user's Mac over the device line: the engine starts, follows up, stops,
dumps, reads and removes it (`coding.*`, through Commands), and the Mac tells the engine when it
ends (`coding_job_ended`, answered by `coding_job_heard`). The desktop app runs the coding agent as
one long-running job in an Atlas folder of its own, `~/Atlas/coding-jobs/<job id>`, never in the
user's own checkout: a picked Repository is cloned there, and a Project folder's job works there in
a side copy (a git worktree) of the project; the app pushes and opens the pull request with the
user's own sign-in on the Mac
(docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md); the engine reads how a
working job stands with `coding.status`, its messages and steps with `coding.transcript`, and what
is on its pull request, through the user's own `gh`, with `coding.pull_request`."""

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from atlas.api.contracts.coding_jobs import (
    CodingExecutionMode,
    CodingJobGitActionKind,
    CodingJobPermissionDecision,
    CodingJobRole,
    CodingPendingPermission,
    CodingWorkspaceMode,
)
from atlas.api.contracts.project_folders import LONGEST_BRANCH, LONGEST_PATH
from atlas.coding_agent_kinds import (
    MAX_HARNESS_ARGS,
    MAX_HARNESS_STATE_DIRS,
    validate_harness_args,
    validate_harness_command,
    validate_harness_name,
    validate_harness_slug,
    validate_state_dir,
)

# Who does the coding: Atlas's coding agent (OpenCode, which the desktop installs on first use),
# built-in open-source Pi, a user-configured open-source ACP harness, or the user's own Claude Code
# or Codex.
type MacCodingAgent = Literal["atlas", "pi", "claude_code", "codex", "acp"]
# waiting: its turn, while the Mac already runs as many of its coding agent's jobs as it may (as the
# cloud computer's `MOST_RUNNING`); it starts on its own when one ends. working: under way. done,
# failed, stopped: how its last turn ended.
type MacCodingState = Literal["waiting", "working", "done", "failed", "stopped"]
# Why the user's own coding agent couldn't work: not installed on the Mac, not signed in there (or
# its sign-in refused), or the API key it ran with there refused, as the cloud computer's drivers
# tell them (cloud_computer/cloud_computer/own_agents.py, `Trouble`).
type MacCodingTrouble = Literal["not_installed", "not_signed_in", "bad_key"]
type JobId = Annotated[str, Field(pattern=r"^job-[0-9a-f]{8,64}$")]
# How a follow-up reaches a working job (`CodingReplyParams`).
type MacReplyMode = Literal["queue", "steer", "interrupt"]
# A model the user named for their own coding agent, as the cloud computer's start takes it.
type CodingModel = Annotated[str, Field(max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$")]
# The user's saved secrets a launch named for Atlas's coding agent's commands, by their names:
# set only in its environment on the Mac, never written or logged. Each field holding them says
# `repr=False` itself: pydantic ignores it on a `type` alias.
type NamedSecrets = Annotated[dict[str, str], Field(max_length=32)]


class CodingHarnessSpec(BaseModel):
    """One user-configured open-source ACP coding harness sent with `agent == 'acp'`."""

    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[a-z0-9][a-z0-9-]{0,31}$")]
    name: Annotated[str, Field(min_length=1, max_length=60)]
    command: Annotated[str, Field(min_length=1, max_length=200)]
    args: list[str] = Field(default_factory=list[str], max_length=MAX_HARNESS_ARGS)
    state_dirs: list[str] = Field(default_factory=list[str], max_length=MAX_HARNESS_STATE_DIRS)

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if (err := validate_harness_slug(value)) is not None:
            raise ValueError(err)
        return value

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        if (err := validate_harness_name(value)) is not None:
            raise ValueError(err)
        return value.strip()

    @field_validator("command")
    @classmethod
    def _command(cls, value: str) -> str:
        if (err := validate_harness_command(value)) is not None:
            raise ValueError(err)
        return value

    @field_validator("args")
    @classmethod
    def _args(cls, value: list[str]) -> list[str]:
        if (err := validate_harness_args(value)) is not None:
            raise ValueError(err)
        return value

    @field_validator("state_dirs")
    @classmethod
    def _state_dirs(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        for folder in value:
            if (err := validate_state_dir(folder)) is not None:
                raise ValueError(err)
            if folder in seen:
                raise ValueError(f"Duplicate state folder {folder!r}.")
            seen.add(folder)
        return value


# A Project folder on the Mac, by its path from the home folder as `coding.projects` gives it.
type ProjectFolderPath = Annotated[str, Field(pattern=r"^~/", max_length=LONGEST_PATH)]
# The branch (or tag or commit) a job in a Repository or a Project folder starts from: never an
# option to git.
type StartingRef = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9._/-]*$", max_length=LONGEST_BRANCH)
]


# The API a job's model calls speak to the relay: the Responses API, or, on the user's own
# Anthropic or OpenRouter key, the Messages API (`/v1/messages`).
type CodingWire = Literal["responses", "messages"]


class CodingRelay(BaseModel):
    """The model relay Atlas's coding agent's model calls go to, and the job's token for it."""

    model_config = ConfigDict(extra="forbid")

    base_url: str = Field(
        description=(
            "Its address, or, from an engine with no public address (a Self-hosted "
            "Atlas), its path alone, which the Mac reads against the engine's address it "
            "reaches."
        )
    )
    token: str = Field(repr=False)
    wire: CodingWire = "responses"


class CodingMcpBridge(BaseModel):
    """Scoped read-only Atlas Context MCP server endpoint and per-job bearer token."""

    model_config = ConfigDict(extra="forbid")

    url: str
    token: str = Field(repr=False)


class CodingAttachment(BaseModel):
    """A file handed to the job with a launch or follow-up: put in its repository's `uploads/`,
    which its git leaves out, under `name` made a
    plain file name there (never over a file there), and listed in that turn's prompt; `image`
    when it is a picture for the coding agent to look at. The engine checked it against the
    size limits and the most one ask carries."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=255)]
    data: str = Field(description="The bytes, base64.")
    image: bool = False


class CodingStartParams(BaseModel):
    """Start a coding job on the Mac in its own Atlas folder: `repo` (owner/name) cloned there
    with the user's GitHub sign-in, from `starting_ref` (the origin's branch of that name, else a
    tag or commit the clone has; a ref it hasn't fails the job before its coding agent runs) or
    its default branch, its pull request into that branch (the default branch for a tag or a
    commit); or a side copy (a git worktree) of the user's Project folder `folder`, from
    `starting_ref` or the project's current commit, its Work branch then in the project; or a new
    empty repository when neither; on the Work branch `work_branch`; the coding
    agent told `prompt` with its `attachments`, `brief` as its instructions, and Atlas's coding
    agent's coding skills (carried in the app) given it in the job's folder; the user's own coding
    agent on `model` when the user named one, Atlas's coding agent with the user's named `secrets`
    in its environment. Starting the same job again answers it as it stands. Refused as
    `not_found` when the user's own coding agent isn't installed on the Mac, saying so, and as
    `failed` when `folder` isn't a project the job may work in, saying why."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId
    agent: MacCodingAgent
    repo: Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")] | None
    folder: ProjectFolderPath | None = None
    starting_ref: StartingRef | None = None
    work_branch: Annotated[str, Field(pattern=r"^atlas/job-[0-9a-f]{8,64}$")]
    title: Annotated[str, Field(min_length=1)]
    prompt: Annotated[str, Field(min_length=1)]
    brief: str
    draft: bool = Field(default=False, description="Its pull request opened as a draft.")
    relay: CodingRelay | None = Field(
        default=None, description="Atlas's coding agent's only: none for the user's own."
    )
    attachments: list[CodingAttachment] = Field(default_factory=list[CodingAttachment])
    model: CodingModel | None = Field(
        default=None,
        description=(
            "The user's own coding agent's only: Atlas's coding agent is on the relay's model."
        ),
    )
    secrets: NamedSecrets = Field(
        default_factory=dict[str, str],
        repr=False,
        description="Atlas's coding agent's only: the user's own runs under their own sign-in.",
    )
    harness: CodingHarnessSpec | None = Field(
        default=None,
        description="Required when agent is 'acp'; forbidden for built-in coding agents.",
    )
    mode: CodingExecutionMode | None = None
    workspace_mode: CodingWorkspaceMode | None = None
    skills: list[str] = Field(default_factory=list[str], max_length=20)
    mcp: CodingMcpBridge | None = None

    @model_validator(mode="after")
    def _one_place(self) -> "CodingStartParams":
        if self.folder is not None and self.repo is not None:
            raise ValueError("a job works in a Repository or a Project folder, not both")
        if self.starting_ref is not None and self.folder is None and self.repo is None:
            raise ValueError(
                "starting_ref names where a Repository's clone or a Project folder's side copy"
                " starts, and a new project has neither"
            )
        if self.agent == "acp" and self.harness is None:
            raise ValueError("an ACP coding job requires a harness specification")
        if self.agent != "acp" and self.harness is not None:
            raise ValueError("only an ACP coding job accepts a harness specification")
        return self


class CodingReplyParams(BaseModel):
    """More work for the job, with its `attachments`, as `mode` says: after its coding agent's
    current reply (`queue`), at its next step so the turn changes course without starting again
    (`steer`), or ending that turn first (`interrupt`); a job whose turn ended starts again, with
    the named `secrets` again. Refused as `not_found` for a job the Mac doesn't have."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId
    prompt: Annotated[str, Field(min_length=1)]
    mode: MacReplyMode = "queue"
    relay: CodingRelay | None = Field(
        default=None,
        description=(
            "A fresh token for Atlas's coding agent's model calls; none for the user's own."
        ),
    )
    attachments: list[CodingAttachment] = Field(default_factory=list[CodingAttachment])
    secrets: NamedSecrets = Field(default_factory=dict[str, str], repr=False)
    mcp: CodingMcpBridge | None = None


class CodingStopParams(BaseModel):
    """End the job: its coding agent's whole process group is killed. Refused as `not_found` for
    a job the Mac doesn't have."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId


class CodingStatusParams(BaseModel):
    """How the job stands now: while it works, its change counts and every screenshot and
    recording saved so far, as the cloud computer's `/coding/status` says; once its turn ended,
    how it ended. Refused as `not_found` for a job the Mac doesn't have."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId


class CodingDumpParams(BaseModel):
    """Write the job's full transcript, as it stands, to a file in its folder."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId


class CodingRemoveParams(BaseModel):
    """Remove the job's folder on the Mac, its record and its repository or side copy with it, a
    job still working stopped first; a Project folder's git is told the side copy is gone, and its
    Work branch stays in the project. A job the Mac doesn't have is already removed."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId


class CodingRemoveResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: JobId
    removed: bool = Field(description="Whether the Mac had the job's folder to remove.")


class CodingTranscriptParams(BaseModel):
    """The job's messages and steps as they stand, for its view (the card's Open). Refused as
    `not_found` for a job the Mac doesn't have."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId


class CodingToolStep(BaseModel):
    """One tool the coding agent ran: its own name for it, how it went, and what it was for."""

    model_config = ConfigDict(extra="forbid")

    tool: str
    status: str
    title: str
    output: str | None = None


class CodingTranscriptEntry(BaseModel):
    """One message of the job's: what it was asked (`user`) or what the coding agent said, with
    the tools it ran then."""

    model_config = ConfigDict(extra="forbid")

    role: CodingJobRole
    text: str
    tools: list[CodingToolStep] = Field(default_factory=list[CodingToolStep])


class CodingTranscriptResult(BaseModel):
    """What was said and done in the job, oldest first, as the cloud computer's
    `/coding/transcript` answers it: the newest entries kept (`cut` when older ones were left
    out). Atlas's coding agent's are read from OpenCode while it works and as kept after; the user's
    Claude Code's and Codex's from their events."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId
    entries: list[CodingTranscriptEntry]
    cut: bool = False
    diff: str | None = None


class CodingCommit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sha: str
    subject: str


class CodingChangesOnTheMac(BaseModel):
    """What the job changed since it started, as git counts it against where it started (its
    commits and the edits not yet committed, in files git tracks): lines added and removed, and
    files changed."""

    model_config = ConfigDict(extra="forbid")

    added: int
    removed: int
    files: int


type MacCodingArtifactKind = Literal["image", "video"]


class CodingArtifactOnTheMac(BaseModel):
    """A screenshot or recording the job's coding agent saved in its repository's
    `atlas-artifacts/`: where it is on the Mac (`~/…`), an image or a video, and its size."""

    model_config = ConfigDict(extra="forbid")

    path: str
    kind: MacCodingArtifactKind
    bytes: int


class CodingJobOnTheMac(BaseModel):
    """How a coding job on the Mac stands: its folder there, its change counts and the
    screenshots and recordings it saved (every one while it works, those its summary names once
    its turn ended), and once its turn ended, its branch, the commits it made since it started
    (oldest first), its coding agent's summary, why it failed (and the `trouble` behind that),
    its pull request's page or why nothing was pushed or opened (`not_pushed`), how many of the
    user's own commits its push carried to the remote for the first time
    (`pushed_users_commits`), and where its transcript is on the Mac."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId
    state: MacCodingState
    folder: str
    branch: str | None = None
    commits: list[CodingCommit] = Field(default_factory=list[CodingCommit])
    summary: str = ""
    error: str | None = None
    trouble: MacCodingTrouble | None = None
    pr_url: str | None = None
    not_pushed: str | None = None
    pushed_users_commits: int = Field(
        default=0,
        ge=0,
        description=(
            "The commits under where its side copy started that the project's git didn't "
            "know on its origin, which its Work branch's first push took there too. "
            "Information only."
        ),
    )
    transcript: str | None = None
    changes: CodingChangesOnTheMac | None = None
    artifacts: list[CodingArtifactOnTheMac] = Field(default_factory=list[CodingArtifactOnTheMac])
    restarted: bool = Field(
        default=False, description="A follow-up found its turn ended and started it again."
    )


class CodingDumpResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(
        description="Where the transcript was written on the Mac (`~/…`), and its size."
    )
    bytes: int


class CodingPullRequestParams(BaseModel):
    """What is on the pull request the job's last push opened, read with the user's own `gh` on
    the Mac, outside the job's box: for a pull request whose GitHub news doesn't reach Atlas (a
    Repository the user didn't pick). Refused as `not_found` for a job the Mac doesn't have or one
    that opened no pull request, and as `failed` when `gh` can't read it now (not there, signed
    out, GitHub not answering)."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId


# How a pull request stands, as GitHub says.
type PullRequestState = Literal["open", "draft", "merged", "closed"]
# How a submitted review went; a review still pending is the reviewer's own and isn't read.
type PullRequestReviewState = Literal["approved", "changes_requested", "commented", "dismissed"]
# How a check ended when it failed, as a check run's conclusion names it; a commit status that
# failed or errored is a `failure`.
type FailedCheckConclusion = Literal["failure", "timed_out", "startup_failure"]
# What GitHub calls each thing on a pull request, stable across reads: a comment's or review's
# own id, a check's name and the commit it ran on.
type PullRequestItemId = Annotated[str, Field(min_length=1, max_length=300)]
# When GitHub says it happened, as GitHub gives it (ISO 8601): a comment written, a review
# submitted, a check completed (a commit status, when it was set); None when GitHub gave none.
type PullRequestItemAt = AwareDatetime | None


class PullRequestComment(BaseModel):
    """A comment on the pull request's conversation."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["comment"]
    id: PullRequestItemId
    login: str
    body: str
    url: str | None = None
    at: PullRequestItemAt = None


class PullRequestReview(BaseModel):
    """A review submitted on the pull request, with its words (none for a review that only
    carries comments on lines)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["review"]
    id: PullRequestItemId
    login: str
    state: PullRequestReviewState
    body: str
    url: str | None = None
    at: PullRequestItemAt = None


class PullRequestReviewComment(BaseModel):
    """A comment on a line of the pull request's changes."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["review_comment"]
    id: PullRequestItemId
    login: str
    path: str
    line: int | None = None
    body: str
    url: str | None = None
    at: PullRequestItemAt = None


class PullRequestFailedCheck(BaseModel):
    """A check that failed on the pull request's head commit (`head_sha`)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["failed_check"]
    id: PullRequestItemId
    name: str
    conclusion: FailedCheckConclusion
    head_sha: str
    url: str | None = None
    at: PullRequestItemAt = None


type PullRequestItem = Annotated[
    PullRequestComment | PullRequestReview | PullRequestReviewComment | PullRequestFailedCheck,
    Field(discriminator="kind"),
]


class CodingCheckParams(BaseModel):
    """Check which coding harness commands are installed on the user's computer."""

    model_config = ConfigDict(extra="forbid")

    commands: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(
        default_factory=list[str], max_length=25
    )


class CodingCheckResult(BaseModel):
    """Whether each checked command is installed on the user's computer."""

    model_config = ConfigDict(extra="forbid")

    installed: dict[str, bool] = Field(default_factory=dict[str, bool])


class CodingDiffParams(BaseModel):
    """Read the changed files and bounded unified diff of a local coding job."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId


class CodingDiffFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    added: int = 0
    removed: int = 0
    binary: bool = False


class CodingDiffResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: JobId
    files: list[CodingDiffFile] = Field(default_factory=list[CodingDiffFile])
    patch: str = ""
    truncated: bool = False


class CodingOpenFolderParams(BaseModel):
    """Open the coding job's repository folder in the user's file manager."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId


class CodingOpenFolderResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: JobId
    opened: bool


class CodingProgressOnTheMac(BaseModel):
    """Real-time progress snapshot pushed by the desktop while a local coding job runs."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId
    entries: list[CodingTranscriptEntry] = Field(default_factory=list[CodingTranscriptEntry])
    cut: bool = False
    changes: CodingChangesOnTheMac | None = None
    pending_permission: CodingPendingPermission | None = None


class CodingFilesParams(BaseModel):
    """List tracked repository files in a local project folder or coding job."""

    model_config = ConfigDict(extra="forbid")

    folder: ProjectFolderPath | None = None
    job_id: JobId | None = None
    query: str = ""
    limit: int = Field(default=60, ge=1, le=200)


class CodingFilesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    files: list[str] = Field(default_factory=list[str])


class CodingPermissionReplyParams(BaseModel):
    """Forward the user's permission decision to a running interactive coding harness."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId
    request_id: Annotated[str, Field(min_length=1, max_length=200)]
    decision: CodingJobPermissionDecision
    option_id: str | None = None


class CodingPermissionReplyResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: JobId
    accepted: bool


class CodingGitActionParams(BaseModel):
    """Run commit, push+PR, or open-in-editor on a local coding job."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId
    action: CodingJobGitActionKind
    message: str | None = Field(default=None, max_length=500)
    editor: str | None = Field(default=None, max_length=64)


class CodingGitActionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: JobId
    ok: bool
    detail: str
    pr_url: str | None = None


class CodingPullRequestResult(BaseModel):
    """The job's pull request as `gh` read it: its state, and everything on it now, oldest first,
    as plain words with no sign-in in them."""

    model_config = ConfigDict(extra="forbid")

    job_id: JobId
    state: PullRequestState
    items: list[PullRequestItem] = Field(default_factory=list[PullRequestItem])


class DeviceCodingJobEnded(BaseModel):
    """A coding job on this Mac ended a turn: how it stands now. Sent again after each hello until
    the engine answers it with `coding_job_heard`
    (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md)."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["coding_job_ended"]
    job: CodingJobOnTheMac


class DeviceCodingJobProgress(BaseModel):
    """A running coding job on this computer pushed live steps, diff counts or a permission ask."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["coding_job_progress"]
    progress: CodingProgressOnTheMac


class DeviceCodingJobHeard(BaseModel):
    """The engine kept how the coding job `job_id` ended: the Mac stops telling it."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["coding_job_heard"] = "coding_job_heard"
    job_id: str
