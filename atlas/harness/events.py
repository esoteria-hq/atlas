"""RunEvent: what a run reports while it works, for whoever is listening."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from atlas.store.usage import Usage
from atlas.tools.registry import SentMessage

type RunStatus = Literal["complete", "interrupted", "error", "yielded"]
# Why a run ended `error`, as the user can act on it: Atlas's model can't be called for anyone (its
# key missing or refused, out of credit), a free week's Model allowance is used up, the user's own
# key is wanted on the Own-key plan, the model is busy, took too long, or something else went
# wrong.
type RunFailure = Literal[
    "model_off", "allowance_used", "your_key", "model_busy", "too_slow", "other"
]


@dataclass(frozen=True)
class MessageDelta:
    """The next piece of the reply's text."""

    text: str


@dataclass(frozen=True)
class MessageRetract:
    """The reply's last words, `text`, are taken back: the model call that wrote them was given
    up and none of it kept (it stopped at its output limit and is asked again, or it failed and
    is tried later). They are the end of the words streamed since the last step."""

    text: str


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
class StatusLine:
    """The Status line beside the orb changed: `text` is what Atlas is doing in a few words, in
    the third person ("is checking your calendar"), from its own SetStatus or else the phrase for
    the step it runs; None clears it, as the run's end does (GLOSSARY: Status line).
    `on_cloud_computer` is whether a step on the cloud computer runs now (its own screen step, or
    a hand-off to a helper there), whatever the words say."""

    text: str | None
    on_cloud_computer: bool = False


@dataclass(frozen=True)
class ToolStart:
    """A tool call is about to run, or a stop kept it from running and its ToolComplete follows
    at once. `arguments` is empty when the model sent no JSON object."""

    call_id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict[str, Any])
    # When, in Unix seconds on the run's clock.
    at: float | None = None


@dataclass(frozen=True)
class ToolComplete:
    """A tool call finished: whether it worked, and one short line saying what happened.
    `ends_run`: its tool ends the run once the round's calls are done (a question). `parks`: it
    didn't run, other work being at work on an Open item it names, so the run gives its task back
    ready at once (`ToolOutcome.parks`)."""

    call_id: str
    name: str
    ok: bool
    summary: str
    ends_run: bool = False
    # When, in Unix seconds on the run's clock.
    at: float | None = None
    parks: bool = False


@dataclass(frozen=True)
class ProviderWait:
    """Atlas waiting before it tries a busy provider again: the provider as the rep knows it
    ("Slack"), why in the rep's words ("it's busy"), and for how many seconds."""

    provider: str
    reason: str
    seconds: float
    # A Mac tool waiting for macOS to let Atlas in: which Mac ("device_id", "device_name"), the
    # connector and the permission (`atlas.tools.on_the_mac`); None for a busy provider.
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
    going), or no longer is (None). Only between the step's ToolStart and ToolComplete, and a
    wait always ends (None) before the ToolComplete."""

    call_id: str
    wait: ProviderWait | None


@dataclass(frozen=True)
class Compacting:
    """The session's history is being compressed before the run's next model call."""


@dataclass(frozen=True)
class Compacted:
    """Compression is done: every message the rep sees up to `through` (an id) is compacted."""

    through: int


@dataclass(frozen=True)
class CorrectionTaken:
    """The run took a message the rep sent while it worked: it is stored under `message_id`
    and the model reads it from the next call on."""

    message_id: int
    text: str


@dataclass(frozen=True)
class MessageComplete:
    """A run's last event: how it ended, the reply's text, and what failed when status is error.

    `text` is what the run's last model call wrote: the answer, after any tool steps; when a
    stop cut that call short, what it wrote before the stop. After a to-do reminder, `held` is
    the answer the reminder followed, and `text` is `held` when the last call wrote nothing.
    `usage` totals the run's model calls that finished; a failed or cut-short call reports none.
    Internal yielded text may hold a checkpoint for the harness; the public yielded event always
    has empty text.
    """

    status: RunStatus
    text: str
    error: str | None = None
    usage: Usage = Usage()
    instruction_revision: str | None = None
    retry_after: float | None = None
    # A yield because the engine is stopping (`RunControl.yield_for_restart`): the task goes back
    # to ready for the next engine, with no checkpoint.
    restarting: bool = False
    # A yield because a call named an Open item other work is at work on (`ToolComplete.parks`):
    # the task goes back to ready, as for a restart, and pickup holds it until that work ends.
    parked: bool = False
    # The answer a to-do reminder followed, kept as written; empty without a reminder.
    held: str = ""
    # The answer is a Check-in: Atlas asking the rep whether to keep going.
    checked_in: bool = False
    # The answer is the engine's notice that the task paused, stalled on repeated steps.
    stalled: bool = False
    # The run ended on steps its last call made after writing `text` (a question asked in the
    # same call): the words already stand before those steps, never after them.
    before_steps: bool = False
    # The run was told its words after a message reached nobody (`undelivered_reply`): "sent",
    # it still ended on words and they are sent for it; "private", the words it ends on stay
    # private, as do those before the reminder when it ends on none (`undelivered_reply.Due`).
    told: Literal["sent", "private"] | None = None
    # Why a model call ended the run `error` (`ModelError.failure`); None for any other ending.
    reason: RunFailure | None = None
    # The run ended `error` because its task waits for a model nobody can call (`model_holds.hold`)
    # and goes on by itself once the model works, so its reply is late, not lost.
    model_held: bool = False
    # A Compose press's answer said it is text to type (True) or words to read (False) on its
    # opening line (`compose_instructions.declared_kind`); None when it said neither, and on every
    # other run.
    to_type: bool | None = None


type RunEvent = (
    MessageDelta
    | MessageRetract
    | MessageSent
    | StatusLine
    | Reacted
    | ToolStart
    | ToolComplete
    | ToolWaiting
    | Thinking
    | Compacting
    | Compacted
    | CorrectionTaken
    | MessageComplete
)
