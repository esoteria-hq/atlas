"""Persistent task inspection and explicit continuation over the engine socket."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.approvals import DecisionBy
from atlas.api.contracts.campaigns import CampaignView
from atlas.api.contracts.compose import AskedQuestion
from atlas.api.contracts.computer import HumanControlRequest
from atlas.api.contracts.message_files import MessageFileView
from atlas.api.contracts.request_keys import Keyed
from atlas.work_areas import WorkArea

type TaskState = Literal["ready", "running", "waiting", "completed", "failed", "stopped"]
type TaskStepStatus = Literal["started", "completed", "uncertain"]


class TaskStepView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    call_id: str
    name: str
    doing: str = Field(
        description=(
            "The step in plain words, never the tool's name: while it runs (\"Checking "
            'your calendar") and once it ran ("Checked your calendar"); '
            "`atlas.tools.step_words`."
        )
    )
    did: str
    status: TaskStepStatus
    summary: str


type TaskTodoStatus = Literal["pending", "in_progress", "blocked", "completed", "cancelled"]


class TaskTodoItemView(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    id: str
    text: str
    status: TaskTodoStatus
    note: str = ""


class TaskTodoPageView(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    revision: int
    total: int
    counts: dict[str, int]
    items: list[TaskTodoItemView]
    offset: int
    next_offset: int | None


class TaskTodosParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=50)


class PlanLimitWaitView(BaseModel):
    """A plan's limit the task waits out: the plan as the user knows it ("Claude", "Codex"), what
    was said of it, when it resets (None: it never said) and when the task goes on by itself
    (None: not until the user says)."""

    model_config = ConfigDict(extra="forbid")

    plan: str
    said: str
    resets_at: float | None
    goes_on_at: float | None


class TaskView(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    campaigns: list[CampaignView] = Field(default_factory=list[CampaignView])
    todos: TaskTodoPageView | None = None
    optional_question_id: str | None = None
    human_control: HumanControlRequest | None = None
    checkpoint: str = ""
    checkpoint_generation: int = 0
    steps: list[TaskStepView] = Field(default_factory=list[TaskStepView])
    compose_message_id: int | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="The latest compose.submit message_id for this root task in task.list.",
    )
    pending_approval_ids: list[str] = Field(
        default_factory=list[str],
        exclude_if=lambda value: not value,
        description="Pending cards this Compose task is waiting on, omitted when empty.",
    )
    id: str
    session_id: str
    area: WorkArea | None = Field(
        default=None,
        description=(
            "The work area of the chat it works in, a Subagent's its chat's; null for none."
        ),
    )
    instruction: str
    parent_id: str | None
    subagent_type: str | None = Field(
        default=None,
        description=(
            "A Subagent's type and the short title its parent gave it; a root task has neither."
        ),
    )
    description: str = ""
    started_by: str | None = Field(
        default=None,
        description=(
            "The call of a run in the chat this Subagent works for (its top-level task's "
            "session) that started it, or the Subagent it works under: the reply holding "
            "that call is where its cards sit. None for a top-level task."
        ),
    )
    superseded: bool = False
    status: TaskState
    wait_reason: str | None
    held_line: str | None = Field(
        default=None,
        description=(
            "What its chat is told while Forget everything holds this ready task back; "
            "None when nothing holds it "
            "(docs/adr/2026-11-09-forget-everything-holds-new-work.md)."
        ),
    )
    plan_limit: PlanLimitWaitView | None = Field(
        default=None,
        exclude_if=lambda limit: limit is None,
        description="Sent only while the task waits out a plan's limit.",
    )
    status_line: str | None = Field(
        default=None,
        description=(
            "What the Status line says for this task while it waits on background work; "
            "null when it says nothing."
        ),
    )
    result: str
    stop_requested: bool
    iterations: int
    reserved_usd: float = 0
    spent_usd: float
    created_at: float
    updated_at: float


class TaskListParams(BaseModel):
    """Every task; a session's (`session_id`); with `latest`, only the session's newest task the
    user or a routine started and its subagents; with `hand_overs`, every Subagent of any of the
    session's turns that asked the user to Take over, oldest first, whatever its status; or one
    task and its subagents (`task_id`)."""

    model_config = ConfigDict(extra="forbid")
    session_id: str | None = None
    latest: bool = False
    hand_overs: bool = False
    task_id: str | None = None


class TaskListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tasks: list[TaskView]


class SessionMarksParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


# "working": the session's latest task is going or waiting on its subagents, a command or room to
# run. "needs_you": it waits on the user's answer, sign-in, allowance, a check-in or check of an
# uncertain step.
type SessionMark = Literal["working", "needs_you"]


class SessionMarksResult(BaseModel):
    """Each marked session's mark, by session id; a session with none is left out."""

    model_config = ConfigDict(extra="forbid")
    marks: dict[str, SessionMark]


class TaskContinueParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str


class TaskContinueChangeParams(Keyed, TaskContinueParams):
    """TaskContinueParams for a method that changes something: with its request key."""


class TaskContinueResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool


class TaskGoOnAtResetParams(Keyed):
    """The chat's turn waiting on a plan's limit goes on by itself once it resets."""

    model_config = ConfigDict(extra="forbid")
    task_id: str


type TaskResolveOutcome = Literal["completed", "failed"]


class TaskResolveParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    call_id: str
    outcome: TaskResolveOutcome
    receipt: str = Field(min_length=1, max_length=4000)


class TaskAnswerParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    by: DecisionBy = Field(
        default="pressed",
        exclude_if=lambda value: value == "pressed",
        description=(
            "Keep the released default request's fingerprint: a replay must recover its "
            "first receipt."
        ),
    )
    question_id: str | None = None
    text: str = Field(min_length=1, max_length=10000)
    file_ids: list[str] = Field(default_factory=list[str], max_length=10)
    answers: list[Annotated[str, Field(max_length=10000)]] = Field(
        default_factory=list[str],
        max_length=10,
        description=(
            "A chat question's answer to each of its questions, as its settled line says "
            "it (picks one per line, Skipped as the card sends it); none when `text` is "
            "the one answer (said aloud)."
        ),
    )


class TaskAnsweredParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str


class ChatQuestionAnswer(BaseModel):
    """A chat's question the user answered: what it asked and their answer to each question."""

    model_config = ConfigDict(extra="forbid")
    task_id: str
    question_id: str
    questions: list[AskedQuestion]
    answers: list[str]
    answered_at: float


class TaskAnsweredResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answered: list[ChatQuestionAnswer] = Field(description="Oldest first.")


class TaskDismissQuestionParams(Keyed):
    """The user dismissed the question a chat's task waits on: Atlas carries
    on without an answer, told so once on its next turn."""

    model_config = ConfigDict(extra="forbid")
    task_id: str
    question_id: str


class TaskQuestionsResult(BaseModel):
    blocking: bool = True
    files: list[MessageFileView] = Field(default_factory=list[MessageFileView], max_length=10)
    accepts_files: bool = False
    model_config = ConfigDict(extra="forbid")
    question_id: str | None = None
    questions: list[AskedQuestion]
    happened: str = Field(
        default="",
        description=(
            "What happened, in Atlas's words, shown above the questions on an Atlas card: "
            "what changed and what is already prepared; '' for none, and always in a chat "
            "or the user's discussion of a card."
        ),
    )
    set_aside_until: float | None = Field(
        default=None,
        description=(
            "A chat's question the user set aside with Not now: when it comes back (8am "
            "in their zone)."
        ),
    )
