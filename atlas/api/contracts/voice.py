"""WS /voice/dictate and /voice/compose: one take's frames, desktop → server and back. A Compose
press uses the same frames, its id as `take_id`, and sends no outcome."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# How long the desktop waits for TranscriptFinal after `stop`, longer than a speech model takes to
# finish a take: Deepgram within 3 s, the model on this computer within 30 s of its last part.
FINAL_TEXT_WITHIN_MS = 40_000


class DictateStart(BaseModel):
    """First frame of a take; binary PCM16 mono 16 kHz audio frames follow."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["start"]
    take_id: str
    app: str | None = None


class DictateStop(BaseModel):
    """The user let go: flush and answer TranscriptFinal."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["stop"]


class DictateCancel(BaseModel):
    """Drop the take: nothing is answered, typed or saved."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["cancel"]


type TakeOutcome = Literal["typed", "pasted", "left_on_clipboard", "empty"]


class DictateOutcome(BaseModel):
    """What happened to the text after TranscriptFinal; the take is saved with it."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["outcome"]
    outcome: TakeOutcome


type DictateFrame = Annotated[
    DictateStart | DictateStop | DictateCancel | DictateOutcome, Field(discriminator="type")
]


class TranscriptPartial(BaseModel):
    """The take's running text so far."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["transcript.partial"] = "transcript.partial"
    text: str


class TranscriptFinal(BaseModel):
    """The text to type."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["transcript.final"] = "transcript.final"
    take_id: str
    text: str


# `stt_preparing`: the local model that hears the take is still downloading.
type VoiceErrorCode = Literal["bad_request", "stt_unavailable", "stt_preparing"]


class VoiceError(BaseModel):
    """The take can't go on; the server closes the socket after sending it."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["error"] = "error"
    code: VoiceErrorCode


type DictateEvent = TranscriptPartial | TranscriptFinal | VoiceError
