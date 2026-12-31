"""RunEvent: what a run reports while it works, for whoever is listening."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from atlas.store.ai_changes import AiChange
from atlas.store.model_keys import SubscriptionName
from atlas.store.usage import Usage
from atlas.tools.registry import SentMessage

type RunStatus = Literal["complete", "interrupted", "error", "yielded"]
type RunFailure = Literal[
    "model_off", "allowance_used", "your_key", "model_busy", "too_slow", "other"
]


@dataclass(frozen=True)
class MessageDelta:
    """The next piece of the reply's text."""

    text: str


@dataclass(frozen=True)
class MessageRetract:
    """The reply's last words, `text`, are taken back: the model call that wrote them was given up
    and none of it kept (it stopped at its output limit and is asked again, or it failed and is
    tried later). They are the end of the words streamed since the last step."""

    text: str


@dataclass(frozen=True)
class MessageSentDelta:
    """The next streamed piece of a SendToUser text call before the call finishes."""

    call_id: str
    text: str


@dataclass(frozen=True)
class MessageSentRetract:
    """Drop an in-progress streamed SendToUser bubble (cancelled, failed, or non-text send)."""

    call_id: str


@dataclass(frozen=True)
class MessageSent:
    """A message Atlas sent the user, whole: a SendToUser call that worked (`call_id`), or the
    words a run that talks through SendToUser ended on without sending anything since its last
    step (`call_id` None), sent for it
    (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md)."""

    call_id: str | None
    message: SentMessage


@dataclass(frozen=True)
class Reacted:
    """Atlas's reaction on the user's message `message_id` is now `emoji`; None: taken off."""

    message_id: int
    emoji: str | None


@dataclass(frozen=True)
class ToolStart:
    """A tool call is about to run, or a stop kept it from running and its ToolComplete follows at
    once. `arguments` is empty when the model sent no JSON object."""

    call_id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict[str, Any])
    # When, in Unix seconds on the run's clock.
    at: float | None = None


@dataclass(frozen=True)
class ToolComplete:
    """A tool call finished: whether it worked, and one short line saying what happened."""

    call_id: str
    name: str
    ok: bool
    summary: str
    ends_run: bool = False
    # When, in Unix seconds on the run's clock.
    at: float | None = None
    parks: bool = False
    # An Atlas Code step's structured outcome (`code_step_detail.extract_code_detail`): its diff,
    # exit code, output or review, in the shape of the API's CodeStepDetail; None for any other.
    detail: dict[str, Any] | None = None
    # Tool-owned info cards surfaced directly by a non-SendToUser chat step (e.g. Direct Chat
    # GetWeather); empty when SendToUser cards own presentation.
    cards: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class ToolOutputDelta:
    """The next piece of what the running step `call_id` prints (an Atlas Code shell command's
    output), live only: the step's ToolComplete and its stored result carry the whole outcome.
    Only between the step's ToolStart and ToolComplete."""

    call_id: str
    chunk: str
    stream: Literal["stdout", "stderr"] = "stdout"
    # When, in Unix seconds on the run's clock.
    at: float | None = None


@dataclass(frozen=True)
class ProviderWait:
    """Atlas waiting before it tries a busy provider again: the provider as the user knows it
    ("Slack"), why in the user's words ("it's busy"), and for how many seconds."""

    provider: str
    reason: str
    seconds: float
    permission: Mapping[str, str] | None = None


@dataclass(frozen=True)
class Thinking:
    """What the model is thinking about before its next step: one part of the reasoning summary
    OpenAI streams, as OpenAI wrote it ("**Heading**\n\nDetail"), for the API to word for the
    user. Live only, never stored."""

    text: str
    # When, in Unix seconds on the run's clock.
    at: float | None = None


@dataclass(frozen=True)
class ToolWaiting:
    """The step `call_id` is waiting on a busy provider (`wait`, the latest of its waits still
    going), or no longer is (None). Only between the step's ToolStart and ToolComplete, and a wait
    always ends (None) before the ToolComplete."""

    call_id: str
    wait: ProviderWait | None


@dataclass(frozen=True)
class Compacting:
    """The session's history is being compressed before the run's next model call."""


@dataclass(frozen=True)
class Compacted:
    """Compression is done: every message the user sees up to `through` (an id) is compacted."""

    through: int


@dataclass(frozen=True)
class SubscriptionFallback:
    """The primary subscription is at its usage limit, so Atlas switched to the backup $0
    subscription automatically."""

    primary: SubscriptionName
    active: SubscriptionName
    resets_at: float | None = None


@dataclass(frozen=True)
class AiChanged:
    """Another AI answers from here on than the last to answer in the chat; the chat keeps it."""

    change: AiChange


@dataclass(frozen=True)
class CorrectionTaken:
    """The run took a message the user sent while it worked: it is stored under `message_id`
    and the model reads it from the next call on."""

    message_id: int
    text: str


@dataclass(frozen=True)
class MessageComplete:
    """A run's last event: how it ended, the reply's text, and what failed when status is error."""

    status: RunStatus
    text: str
    error: str | None = None
    usage: Usage = Usage()
    instruction_revision: str | None = None
    retry_after: float | None = None
    restarting: bool = False
    parked: bool = False
    held: str = ""
    checked_in: bool = False
    stalled: bool = False
    before_steps: bool = False
    told: Literal["sent", "private"] | None = None
    reason: RunFailure | None = None
    model_held: bool = False
    to_type: bool | None = None


type RunEvent = (
    MessageDelta
    | MessageRetract
    | MessageSentDelta
    | MessageSentRetract
    | MessageSent
    | Reacted
    | ToolStart
    | ToolComplete
    | ToolWaiting
    | ToolOutputDelta
    | Thinking
    | Compacting
    | Compacted
    | SubscriptionFallback
    | AiChanged
    | CorrectionTaken
    | MessageComplete
)
