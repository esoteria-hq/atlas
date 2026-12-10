"""Typed routine execution results, evidence and scoped discussion over the engine socket."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from atlas.api.contracts.approvals import ApprovalCard, CardAbout, CardEnd, CardUrgency
from atlas.api.contracts.artifacts import ArtifactView
from atlas.api.contracts.compose import AskedQuestion
from atlas.api.contracts.financial import FinancialView
from atlas.api.contracts.message_files import MessageFileView
from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.secure_forms import SecureForm
from atlas.api.contracts.stored_sessions import HistoryMessage
from atlas.api.contracts.tasks import TaskView
from atlas.api.contracts.worth import ProductivityCategory, Worth, WorthEstimate
from atlas.work_areas import WorkArea


def _is_unset(value: object) -> bool:
    return value is None or value is False or value == "" or value == []


def _empty_about(value: CardAbout) -> bool:
    return value.routine is None and value.item is None


class ExecutionAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    question_id: str
    questions: list[AskedQuestion]
    answer: str
    answered_at: float
    files: list[MessageFileView] = Field(
        default_factory=list[MessageFileView], exclude_if=_is_unset
    )


# What started the work: the user's routine, something in their apps, a connection's review, an
# Open item's check run, something Atlas follows with no run of its own (an offer, a promise, a
# job), or the user's ask (`rep`).
type ExecutionOriginKind = Literal["routine", "event", "connection", "check", "follow", "rep"]


class ExecutionOrigin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: ExecutionOriginKind
    id: str


# Connect opens `stuck_connector` on the Connectors page, and once the user connects it the work
# carries on by itself; Take over hands the user the cloud computer (screen.take_over on the card's
# session), and Hand back with continue_session carries the work on; Try again is task.continue
# on the card. Stop is task.stop.
type StuckFix = Literal["connect", "take_over", "try_again"]
# An open Open item's tracking (its `monitoring`).
type OpenItemTracking = Literal["active", "paused", "stopped"]


class ExecutionCard(BaseModel):
    """The work behind Atlas cards: its result card's heading (`title`)
    and message (`communication`), its stuck reason and fix, and the approval cards and questions
    it prepared, each its own card. Atlas writes nearly all of it; the engine checks it."""

    financial: FinancialView | None = None
    model_config = ConfigDict(extra="forbid")
    area: WorkArea | None = Field(
        default=None, description="The work area of the chat its work runs in; null for none."
    )
    needs_you: bool = False
    urgency: CardUrgency | None = Field(
        default=None,
        exclude_if=_is_unset,
        description=(
            "How soon a card that needs the user does: now (its item's deadline within hours, or "
            "a stated urgent reason), today, or whenever; null when it needs nothing."
        ),
    )
    ends: CardEnd | None = Field(
        default=None,
        exclude_if=_is_unset,
        description=(
            "When the card leaves Needs you if the user does nothing, only when the time is real "
            "(its work's own moment or its Open item's deadline, `CardEnd`); null when it needs "
            "nothing."
        ),
    )
    open_item_id: str | None = Field(
        default=None,
        description=(
            "The Open item the card follows, by id; null for a card no item owns (Pause and Stop "
            "act on it)."
        ),
    )
    tracking: OpenItemTracking | None = Field(
        default=None,
        exclude_if=_is_unset,
        description=(
            "How Atlas follows that item while it is open: active (Pause and Stop), paused or "
            "stopped (Resume); null for a card no open item owns, or whose item closed: nothing "
            "to follow."
        ),
    )
    own_work: bool = Field(
        default=False,
        exclude_if=_is_unset,
        description=(
            "Work Atlas started itself, nobody asking: Dismiss asks the user why for a few "
            "seconds (trail.dismiss_reason), and Stop bringing these is offered. False for a "
            "chat's work, a routine the user made, and work they asked for."
        ),
    )
    stuck_reason: str | None = Field(
        default=None,
        description=(
            "Why the work can't go on, in Atlas's words, while it is stuck (it then needs the "
            "user), and the one fix the engine can carry out, which every stuck card has; both "
            "null while it isn't."
        ),
    )
    stuck_fix: StuckFix | None = None
    stuck_connector: str | None = Field(
        default=None,
        description=(
            "The connector Connect opens (a provider id, such as hubspot); null for any other fix."
        ),
    )
    stuck_need: str | None = Field(
        default=None,
        description=(
            "The card's first line while it is stuck: one plain sentence of what Atlas "
            "needs from the user and why, which its main key does "
            "(`store.stuck_needs.need`), with `stuck_reason` and `communication` folded "
            "under Details; null while it isn't stuck."
        ),
    )
    stuck_by_atlas: bool = Field(
        default=False,
        exclude_if=_is_unset,
        description=(
            "Atlas wrote the stuck card, so `communication` is what happened before it "
            "got stuck; false when the engine raised it, whose `communication` may be an "
            "earlier result."
        ),
    )
    about: CardAbout = Field(default_factory=CardAbout, exclude_if=_empty_about)
    worth: Worth | None = Field(
        default=None,
        description=(
            "The open deal the work reaches, worked out by the engine from the Rolodex: an "
            "approval card it prepared reaches it, or someone on its app item is on it; null "
            "when it reaches none."
        ),
    )
    estimate: WorthEstimate | None = Field(
        default=None,
        description=(
            "Atlas's estimate of the work's worth, with no open deal behind it; null when it "
            "gave none."
        ),
    )
    id: str
    routine_id: str | None
    origin: ExecutionOrigin
    status_card: bool = Field(
        default=False,
        exclude_if=_is_unset,
        description=(
            "A status card: it only says how Atlas's own work went (a routine's missed "
            "run, work that ended early, the Open-items move, a login card). It is no "
            "Finding, so Home's Today's output leaves it out; What Atlas did keeps it, "
            "and one that needs the user still shows where Home lists what holds Atlas "
            "up."
        ),
    )
    category: ProductivityCategory = Field(
        default="answer", description="Grow, Save or Answer, as Atlas chose it, with its reason."
    )
    category_reason: str = ""
    evidence: list[str] = Field(default_factory=list[str], max_length=16, exclude_if=_is_unset)
    communication: str | None = Field(
        default=None,
        description=(
            "What happened, in Atlas's words: what changed and what it did or prepared; "
            "null while the work has told the user nothing."
        ),
    )
    your_move: str = Field(
        default="",
        description=(
            "What Atlas suggests the user do next, on a result card's Your move line "
            "under what happened; '' when there is nothing. Never a wait: what waits on "
            "the user is a card of its own."
        ),
    )
    prepared_files: list[str] = Field(
        default_factory=list[str],
        max_length=8,
        exclude_if=_is_unset,
        description="The published files the communication links, all this card's own work.",
    )
    reviews: list[ApprovalCard] = Field(
        default_factory=list[ApprovalCard],
        description=(
            "Every action card this card's own work prepared (its occurrence, follow-ups "
            "and helpers), oldest first, exactly as Approvals has it: same id, payload "
            "and state. The user reviews, edits and decides each one here, and the work "
            "that prepared it carries on."
        ),
    )
    secure_forms: list[SecureForm] = Field(
        default_factory=list[SecureForm],
        description=(
            "Every Secure Form this card's own work asked for, oldest first: one still "
            "waiting is filled, dismissed or done on the screen here, and the work that "
            "asked carries on."
        ),
    )
    set_aside_until: float | None = Field(
        default=None,
        description=(
            "Set aside by the user's Not now until this moment (the next 8am in their "
            "time zone), when it comes back as it was (sooner, and told, when its work "
            "needs them afresh); null while it isn't."
        ),
    )
    dismissed: bool = Field(
        default=False,
        description=(
            "Removed for good by the user's Dismiss, or withdrawn by Atlas; What Atlas "
            "did can bring it back (trail.bring_back)."
        ),
    )
    withdrawn_reason: str | None = Field(
        default=None,
        description=(
            "Why Atlas withdrew the card itself, in Atlas's words (its ask was already "
            "done or no longer applied); null when the user dismissed it or it isn't "
            "dismissed."
        ),
    )
    title: str = Field(
        description=(
            "The card's heading: Atlas's for its result, else its question's, else the "
            "routine's name."
        )
    )
    scheduled_at: float
    task: TaskView
    files: list[ArtifactView] = Field(default_factory=list[ArtifactView], exclude_if=_is_unset)
    followups: list[TaskView] = Field(default_factory=list[TaskView])
    answers: list[ExecutionAnswer] = Field(
        default_factory=list[ExecutionAnswer], exclude_if=_is_unset
    )
    discussion: list[HistoryMessage] = Field(
        default_factory=list[HistoryMessage],
        description=(
            "The user's discussion of the card, who said what; in `execution.list` each "
            "message's `parts` are empty, its reply's steps and cards kept for "
            "`execution.get`."
        ),
    )
    discussion_left_out: int = Field(
        default=0,
        description=(
            "How many of the discussion's earliest messages a list asked for its newest "
            "exchange left out, which `execution.get` carries; 0 when it carries them "
            "all."
        ),
    )
    followups_left_out: int = Field(
        default=0,
        description=(
            "How many finished follow-ups a list asked for the live ones left out (all "
            "but the newest), which `execution.get` carries; 0 when it carries them all."
        ),
    )
    chat_session_id: str | None = Field(
        default=None,
        description=(
            "The chat session started from this card (Ask Atlas), when it is a real chat; "
            "null before the user asks or for a legacy inline discussion."
        ),
    )

    @model_validator(mode="after")
    def stuck_with_its_fix(self) -> Self:
        if (self.stuck_reason is None) != (self.stuck_fix is None):
            raise ValueError("A stuck card has its reason and its fix together.")
        return self


# How much of each card's discussion a list carries: all of it, or its newest exchange (the
# user's last message and everything after it, Atlas's answer), the rest read with
# `execution.get` when the card opens.
type ExecutionDiscussion = Literal["all", "newest"]


# Which of each card's follow-ups a list carries: all of them, or the live ones (each still going,
# and the newest, whose answer the card waits on), which is all a card draws of them; the finished
# ones are read with `execution.get`.
type ExecutionFollowups = Literal["all", "live"]


class ExecutionListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    set_aside: bool = Field(
        default=False,
        description=(
            "Only the cards the user set aside with Not now, for Approvals' Set aside list."
        ),
    )
    discussion: ExecutionDiscussion = Field(
        default="all",
        description="A desktop that doesn't ask draws the whole discussion from the list.",
    )
    followups: ExecutionFollowups = Field(
        default="all", description="A desktop that doesn't ask lists every follow-up."
    )


class ExecutionListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cards: list[ExecutionCard]


class ExecutionParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str


class ExecutionGetResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    card: ExecutionCard


class ExecutionAskParams(Keyed, ExecutionParams):
    text: str = Field(min_length=1, max_length=10000)


class ExecutionAskResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    session_id: str


# The user's word on a card's attention: Not now sets it aside until 8am the next morning in their
# time zone (the engine works it out), Dismiss removes it for good.
# Not now hides the card while work goes on; Dismiss takes it off; Pause and Stop tracking stop its
# Open item's checks until the user resumes it, which Resume does (its check runs now); Stop
# bringing these, on a card of Atlas's own work, keeps a rule in Preferences in the user's name.
type CardAttentionAction = Literal[
    "not_now",
    "dismiss",
    "back_now",
    "pause_tracking",
    "stop_tracking",
    "resume_tracking",
    "stop_bringing",
]


class ExecutionAttentionParams(Keyed, ExecutionParams):
    """The user's Not now or Dismiss on an Atlas card, or Bring it back now on one set aside.
    Dismiss takes the approval cards its work prepared with it, and on a card that is stuck or
    whose work waits for an answer it is their Stop of that work too."""

    action: CardAttentionAction
    question_id: str | None = Field(
        default=None,
        description="A question control must name the exact ask and the task that asked it.",
    )
    question_task_id: str | None = None


class ExecutionAttentionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool
    until_at: float | None = Field(
        default=None, description="When a card set aside comes back; null for Dismiss."
    )
