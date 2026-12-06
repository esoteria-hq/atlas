"""The coding job card on the wire: under the latest message
of Atlas's that lists the job
(SendToUser `coding_jobs`), never in place of its words. It names the coding agent and where it
runs, how the job stands, the Repository or "New project", a branch that reads as words (never
Atlas's own `atlas/job-<id>`), its change counts, its pull request and that request's state, and
the screenshots, recordings and files it saved; "Open" shows the job's own work as it goes
(`coding_job.work`). It needs nothing from the user and carries no Grow, Save or Answer tag. It
changes as the job moves (`coding_job.card`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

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
    # Its size in bytes; 0 when unknown.
    bytes: int
    path: str
    file_id: str | None = None


class CodingJobCard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The job's id, which a message lists to show this card.
    id: str
    session_id: str
    title: str
    # The coding agent as the user reads it: "Atlas's coding agent", "Claude Code" or "Codex".
    agent: str
    where: CodingJobPlace
    # The user's computer it runs on, by its platform; null on the cloud computer.
    computer: CodingJobComputer | None = None
    # The Repository as owner/name, the user's Project folder by its name, or "New project" for
    # one not on GitHub (never a folder's path).
    project: str
    state: CodingJobState
    # The branch it works on, when it reads as words; null for Atlas's own `atlas/job-<id>`.
    branch: str | None = None
    changes: CodingJobChanges | None = None
    pull_request: CodingJobPullRequest | None = None
    artifacts: list[CodingJobArtifact] = Field(default_factory=list[CodingJobArtifact])
    started_at: float


class CodingJobCardPayload(BaseModel):
    """A coding job started (during its CodingAgent launch step) or moved on: working, ended, or
    stopped. Sent to the chat that launched it and each chat watching it."""

    model_config = ConfigDict(extra="forbid")
    card: CodingJobCard


class CodingJobListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str


class CodingJobListResult(BaseModel):
    """The chat's jobs (launched there or watched from there), oldest first."""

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


type CodingJobRole = Literal["user", "assistant"]


class CodingJobEntry(BaseModel):
    """One message of the job's conversation: what it was asked (`user`, Atlas's brief or a
    follow-up) or what the coding agent said, with the steps it took then."""

    model_config = ConfigDict(extra="forbid")
    role: CodingJobRole
    text: str
    steps: list[CodingJobStep] = Field(default_factory=list[CodingJobStep])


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
