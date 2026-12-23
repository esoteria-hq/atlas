"""WebSocket methods for live sessions: session.create, .resume, .interrupt and prompt.submit."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from atlas.api.contracts.compose import OnScreen
from atlas.api.contracts.events import ReasoningThoughtPayload, ToolWaitingPayload
from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.stored_sessions import (
    ChatMode,
    Effort,
    HistoryAiChange,
    HistoryComeback,
    HistoryPart,
)
from atlas.work_areas import WorkArea


class SessionCreateParams(Keyed):
    """A new chat; one started from an area page says the `area`, and the `starter` (its skill's
    id) when a start began it. The chat keeps them from its first message, never changed after."""

    model_config = ConfigDict(extra="forbid")

    area: WorkArea | None = None
    starter: str | None = Field(default=None, min_length=1, max_length=200)
    chat_mode: ChatMode | None = None
    model_override: str | None = Field(default=None, min_length=1, max_length=200)
    effort_override: Effort | None = None


class SessionCreateResult(BaseModel):
    """The session's events are numbered from 1 in `epoch`, its numbering.

    The numbering goes on across engine restarts.
    """

    model_config = ConfigDict(extra="forbid")

    session_id: str
    epoch: str


class SessionResumeParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str


class InflightComeback(HistoryComeback):
    """The run going is a Comeback's: what it came back for, and when.

    What it came back for, as `session.history` will show it; `reply_id`, the id its reply has
    there (its hidden wake's), so a client shows the run as that reply and never as more of the
    reply before it; and `at`, when it came (Unix seconds), the `created_at` that reply will
    have."""

    reply_id: int
    at: float


class InflightRun(BaseModel):
    """A run in progress: the user's message that started it and the reply so far.

    `text` is every word it streamed; `parts` are those words and its tool steps in order, as
    `session.history` shows a reply. `waiting` is the step waiting on a busy provider now, as
    tool.waiting last said, and null when none is.
    """

    model_config = ConfigDict(extra="forbid")

    prompt: str
    text: str
    parts: list[HistoryPart]
    waiting: ToolWaitingPayload | None
    ai_changes: list[HistoryAiChange] = Field(
        default_factory=list[HistoryAiChange],
        exclude_if=lambda changes: not changes,
        description="Where another AI took over in it; left out when none did.",
    )
    call_ids: list[str] = Field(
        default_factory=list[str],
        description="Its tool calls it shows no step for, by id, as session.history's `call_ids`.",
    )
    status_line: str | None = Field(
        default=None,
        description=(
            "What the Status line says now, as status_line.set last said; null when it "
            "says nothing."
        ),
    )
    on_cloud_computer: bool = Field(
        default=False,
        description="Whether a step on the cloud computer runs now, as status_line.set last said.",
    )
    comeback: InflightComeback | None = Field(
        default=None, description="The run is a Comeback's; null for any other run."
    )
    thoughts: list[ReasoningThoughtPayload] = Field(
        default_factory=list[ReasoningThoughtPayload],
        description="Reasoning summaries streamed so far in the current in-flight run.",
    )
    thought_seconds: float | None = Field(
        default=None,
        description="Elapsed reasoning duration in seconds so far; null when none.",
    )


class SessionResumeResult(BaseModel):
    """This client is attached and receives every event after `latest_seq` of `epoch`.

    `inflight` is the run going now as of `latest_seq` (null when none is), so a client shows it
    and then applies the events that follow.
    """

    model_config = ConfigDict(extra="forbid")

    running: bool
    inflight: InflightRun | None
    epoch: str
    latest_seq: int
    status_line: str | None = Field(
        default=None,
        description=(
            "What the Status line says now for this session, including while waiting on "
            "background work; null when it says nothing."
        ),
    )
    on_cloud_computer: bool = Field(
        default=False,
        description="Whether a step on the cloud computer runs now for this session.",
    )


class CanvasSelection(BaseModel):
    """The part of an open Canvas the user clicked before typing
    (`canvas_selection`): the Canvas's file, the kit block's place in its
    source (`line:column`), its name, a row of it when they clicked one, and the words it showed."""

    model_config = ConfigDict(extra="forbid")

    file_id: str = Field(min_length=1, max_length=100)
    at: str = Field(pattern=r"^\d{1,6}:\d{1,6}$")
    block: str = Field(min_length=1, max_length=60)
    row: int | None = Field(default=None, ge=0)
    text: str = Field(default="", max_length=500)


class DocReviewComment(BaseModel):
    """One pinned user comment on an open Doc, submitted as part of a batch revision."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["doc"] = "doc"
    file_id: str = Field(min_length=1, max_length=100)
    quote: str = Field(min_length=1, max_length=500)
    note: str = Field(min_length=1, max_length=1000)
    version: int | None = Field(default=None, ge=1)


class CanvasReviewComment(BaseModel):
    """One pinned user comment on a block or row of an open Canvas, for a batch revision."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["canvas"] = "canvas"
    file_id: str = Field(min_length=1, max_length=100)
    at: str = Field(pattern=r"^\d{1,6}:\d{1,6}$")
    block: str = Field(min_length=1, max_length=60)
    row: int | None = Field(default=None, ge=0)
    text: str = Field(default="", max_length=500)
    note: str = Field(min_length=1, max_length=1000)


class PictureReviewComment(BaseModel):
    """One pinned user comment on a picture, for a batch revision: where they clicked, as shares of
    its width and height, and what is there, when Atlas drew it and named its parts."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["picture"] = "picture"
    file_id: str = Field(min_length=1, max_length=100)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    part: str = Field(default="", max_length=60)
    note: str = Field(min_length=1, max_length=1000)


type ReviewComment = DocReviewComment | CanvasReviewComment | PictureReviewComment


class PromptSubmitParams(BaseModel):
    """The user's message. Edit and regenerate send it in place of one of the user's messages."""

    model_config = ConfigDict(extra="forbid")

    session_id: str
    text: str
    client_message_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description=(
            "The desktop's own id for this message: sent again under it (after a dropped "
            "connection), the message is not run again and the answer is the first one; "
            "prompt.status asks by it."
        ),
    )
    truncate_before_message_id: int | None = Field(
        default=None,
        description=(
            "An id from session.history: that user message and every message after it "
            "leave the conversation (kept, never sent or shown again) before the text is "
            "submitted."
        ),
    )
    confirm_truncate: bool = Field(
        default=False,
        description=(
            "Must be true with truncate_before_message_id, so no send drops history by accident."
        ),
    )
    file_ids: list[str] = Field(
        default_factory=list[str],
        max_length=20,
        description=(
            "Files sent with the message (message_file.finish's ids), this session's, at "
            "most 20 (`store.message_files.PER_MESSAGE`); an edit names the edited "
            "message's again to keep them. A correction carries them too."
        ),
    )
    on_screen: OnScreen | None = Field(
        default=None,
        description=(
            "Said over Atlas's window, not typed: what the window showed (a correction "
            "carries it too)."
        ),
    )
    canvas_selection: CanvasSelection | None = Field(
        default=None,
        description=(
            "The part of a Canvas the user clicked before typing, which the message is about."
        ),
    )
    review_comments: list[ReviewComment] = Field(
        default_factory=list[ReviewComment],
        max_length=25,
        description="Pinned comments on an open Doc, Canvas or picture to apply in one pass.",
    )
    execution_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description=(
            "The result card the user attached to this message (Ask Atlas on a card): its "
            "evidence and files reach the model and the card links to this chat."
        ),
    )
    model_override: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description=("Optional model override to save on this session before starting the turn."),
    )
    effort_override: Effort | None = Field(
        default=None,
        description=(
            "Optional reasoning effort override to save on this session before starting the turn."
        ),
    )

    @model_validator(mode="after")
    def _truncation_is_confirmed(self) -> Self:
        if not self.text.strip() and not self.file_ids and not self.review_comments:
            raise ValueError("Enter a message or attach a file.")
        if self.truncate_before_message_id is not None and not self.confirm_truncate:
            raise ValueError("truncate_before_message_id needs confirm_truncate: true")
        return self


# "streaming": a run started on the message. While a run is going the message is a correction:
# "steered", it waited for the step going (a model call, a compression, a tool) to finish;
# "redirected", the model call going was stuck without a word from the model
# (`control.STUCK_SECONDS`) and was cut short for it. Either way the run has stored it by this
# answer.
type SubmitStatus = Literal["streaming", "redirected", "steered"]


class PromptSubmitResult(BaseModel):
    """The user's message is stored; the run's events follow this answer."""

    model_config = ConfigDict(extra="forbid")

    status: SubmitStatus
    message_id: int = Field(
        description=(
            "The user's message as stored, under the id session.history lists it by; "
            "messages before it keep their ids."
        )
    )


class PromptStatusParams(BaseModel):
    """Did the message the desktop sent under `client_message_id` land in the session?"""

    model_config = ConfigDict(extra="forbid")

    session_id: str
    client_message_id: str = Field(min_length=1, max_length=100)


class PromptStatusResult(BaseModel):
    """Whether the message landed, answered once it has or never will.

    `received` comes with its stored id; not received means nothing of it will run.
    """

    model_config = ConfigDict(extra="forbid")

    received: bool
    message_id: int | None


class SessionInterruptParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    session_id: str


# "interrupted": the run is stopping, and its message.complete (status interrupted) follows this
# answer. "not_running": no run was going, so nothing changed.
type InterruptStatus = Literal["interrupted", "not_running"]


class SessionInterruptResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: InterruptStatus
