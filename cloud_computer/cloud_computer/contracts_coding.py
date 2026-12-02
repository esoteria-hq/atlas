"""A coding job's requests and answers (`coding_jobs.py`): Atlas's coding agent started in a
repository in the home folder, read, followed up and stopped by the job's id, and the receipt that
says how it ended."""

from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from cloud_computer import command_secrets
from cloud_computer.contracts_base import Contract, SessionRequest

type CodingJobState = Literal[
    "waiting", "starting", "working", "done", "failed", "stopped", "unknown"
]
# The coding agents a job may be done by: Atlas's coding agent, or the user's Claude Code or Codex.
type CodingAgentName = Literal["atlas", "claude_code", "codex"]
# Why the user's own coding agent couldn't work: not installed, not signed in, or a refused key.
type CodingTrouble = Literal["not_installed", "not_signed_in", "bad_key"]
# How a follow-up reaches a working job (`CodingJobReply`).
type ReplyMode = Literal["queue", "steer", "interrupt"]


class ModelRelay(Contract):
    """Where the coding agent's model calls go: the engine's model relay, reached through the
    server's gateway (`base_url`, to which the client adds `/responses`), and the job's own
    token, revoked when the job ends. The machine keeps the token nowhere at rest."""

    base_url: str = Field(min_length=8, max_length=500, pattern=r"^https?://[^\s]+$")
    token: str = Field(min_length=16, max_length=512, pattern=r"^[A-Za-z0-9._~+/=-]+$", repr=False)


class CodingJobRequest(SessionRequest):
    """A coding job of the asking task, by its id."""

    job_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._-]+$")


class CodingJobFile(CodingJobRequest):
    """The job's Work branch bundle (`CodingWork`) or one of its artifacts (`CodingArtifact`), by
    the `path` and `digest` its receipt gave: answered as bytes, refused once it changed."""

    path: str = Field(min_length=1, max_length=1000)
    expected_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


# An attachment: a file in the home folder, named as the file routes name one (`~/…`, or its full
# path, as is or as a file:// URL).
type AttachmentPath = Annotated[str, Field(min_length=1, max_length=1000)]


class Attaching(Contract):
    """What a launch or a follow-up hands the coding agent (`coding_files.py`): `images` it is
    shown, and `files` saved for it; both copied into the repository's `uploads/`."""

    images: list[AttachmentPath] = Field(default_factory=list[AttachmentPath], max_length=20)
    files: list[AttachmentPath] = Field(default_factory=list[AttachmentPath], max_length=20)


class _Secrets(Contract):
    # The user's command secrets for the job's runs (`command_secrets.py`), kept nowhere at rest:
    # Claude Code's key, with its start and each follow-up.
    secrets: dict[str, str] = Field(default_factory=dict[str, str], repr=False)

    @field_validator("secrets")
    @classmethod
    def _secrets(cls, secrets: dict[str, str]) -> dict[str, str]:
        return command_secrets.checked(secrets)


class CodingJobStart(CodingJobRequest, Attaching, _Secrets):
    """Start the job: `agent` (Atlas's coding agent, on the engine's `model_relay`; the user's
    Claude Code, with their Claude API key among `secrets`; or the user's Codex, under the sign-in
    kept on the machine or an OpenAI API key among `secrets`) in `directory` (a repository, named
    as the file routes name a path: relative to the task folder, or `~/...`), told `prompt`, with
    `brief` as its job's own instructions, on `work_branch` (made from where the repository
    stands, or taken up again)."""

    agent: CodingAgentName = "atlas"

    directory: str = Field(min_length=1, max_length=500)
    prompt: str = Field(min_length=1, max_length=100_000)
    brief: str = Field(default="", max_length=50_000)
    work_branch: str | None = Field(
        default=None, max_length=200, pattern=r"^atlas/[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$"
    )
    model_relay: ModelRelay | None = None
    # The model the user asked for, for their own coding agent alone (Atlas's is the relay's).
    model: str | None = Field(default=None, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

    @model_validator(mode="after")
    def _relayed(self) -> "CodingJobStart":
        if self.agent == "atlas" and self.model_relay is None:
            raise ValueError("Atlas's coding agent needs the model relay.")
        if self.agent == "atlas" and self.model is not None:
            raise ValueError("Atlas's coding agent works on the model relay's model alone.")
        return self


class CodingSignIn(SessionRequest):
    """Start the device sign-in of the user's own coding agent (`agent`; Codex alone signs in on
    the machine) as the asking task's command `command_id`, read with `/terminal/status` like any
    command: its output shows the address to open and a one-time code, and it ends once the user
    has entered the code there, its sign-in kept with the command-line logins."""

    agent: Literal["codex"]
    command_id: str = Field(min_length=1, max_length=256)


class CodingJobReply(CodingJobRequest, Attaching, _Secrets):
    """A follow-up, as `mode` says: told after the coding agent's current reply (`queue`), at its
    next step so the turn changes course without starting again (`steer`), or after stopping the
    turn (`interrupt`); told an idle job at once. A job that has ended starts again on the same
    session, and needs a `model_relay` with a live token for it. A later task of the job's chat
    takes over a job whose turn ended by naming the task it belongs to (`from_task_id`): the job is
    the asking task's from then on, its next turn a command of that task. A routine's next run
    takes over the job an earlier run of it launched the same way, naming that run's session too
    (`from_session_id`), as each run of a routine is a session of its own; the engine decides
    which task may."""

    text: str = Field(min_length=1, max_length=100_000)
    mode: ReplyMode = "queue"
    model_relay: ModelRelay | None = None
    from_task_id: str | None = Field(default=None, min_length=1, max_length=128)
    from_session_id: str | None = Field(default=None, min_length=1, max_length=128)


class Commit(Contract):
    sha: str
    subject: str


class CodingWork(Contract):
    """What the job's Work branch holds since it started, as it ended: a git bundle of that branch
    alone, from the commit it started at, kept in the home folder at `path` (read by the job's
    owner, `/coding/file`, pinned by `digest`, its SHA-256), with the branch's commit (`tip`). The
    engine checks it and pushes it; the machine pushes nothing."""

    path: str
    digest: str
    tip: str


class CodingArtifact(Contract):
    """A screenshot or recording the job's coding agent saved (`coding_files.artifacts`): while
    it works every one saved so far, once it ended those its summary names. Kept in the home
    folder at `path`, read by the job's owner (`/coding/file`), pinned by `digest`, its SHA-256; an
    image or a video of `bytes`."""

    path: str
    digest: str
    kind: Literal["image", "video"]
    bytes: int


class CodingChanges(Contract):
    """What the job changed in its repository since it started, as git counts it against where
    it started (its commits and the edits not yet committed, in files git tracks): lines added and
    removed, and files changed."""

    added: int
    removed: int
    files: int


class CodingJob(Contract):
    """A coding job's receipt: waiting its turn while its coding agent runs as many jobs as it may,
    starting, working, or how it ended (done, failed, stopped, or unknown when the service lost
    sight of it), its branch and the commits it made there since it started, the coding agent's
    own summary of its last turn, why it failed, its Work branch's work once it ended with commits
    there, its change counts (`changes`, taken as it works and at its end), its screenshots and
    recordings (`artifacts`), and where its full transcript was written when it ended
    (`~/coding-jobs/<job id>.transcript.jsonl`)."""

    job_id: str
    state: CodingJobState
    branch: str | None = None
    commits: list[Commit] = Field(default_factory=list[Commit])
    summary: str = ""
    error: str | None = None
    started_at: float
    ended_at: float | None = None
    work: CodingWork | None = None
    changes: CodingChanges | None = None
    artifacts: list[CodingArtifact] = Field(default_factory=list[CodingArtifact])
    transcript: str | None = None
    # Why the user's own coding agent couldn't work, when that is how it failed.
    trouble: CodingTrouble | None = None


class CodingDump(Contract):
    """The job's full transcript as it stands, written to the home folder (`coding_files.py`):
    its path, which Atlas reads with its file tools, and its size."""

    job_id: str
    path: str
    bytes: int


class ToolStep(Contract):
    tool: str
    status: str
    title: str


class TranscriptEntry(Contract):
    role: Literal["user", "assistant"]
    text: str
    tools: list[ToolStep] = Field(default_factory=list[ToolStep])


class CodingTranscript(Contract):
    """What was said and done in the job, oldest first: each message's words and the tools the
    coding agent ran, the newest kept when there are more than `MOST_ENTRIES`."""

    job_id: str
    entries: list[TranscriptEntry]
    cut: bool = False
