"""WS /voice/dictate and /voice/compose: one take's frames, desktop → server and back. A Compose
press uses the same frames, its id as `take_id`, and sends no outcome."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.voice import stt
from atlas.voice.stt import FINISH_WITHIN

# How long the desktop waits for TranscriptFinal after `stop`: the engine's own deadline for the
# take's text, then 10 s for its answer to arrive.
FINAL_TEXT_WITHIN_MS = round(FINISH_WITHIN * 1000) + 10_000

# A word that is only filler ("Uh", "Um", "Hmm"), as a pattern, any case: alone it is no words,
# for the engine's first look and the desktop's tapped press and take alike.
FILLER = stt.FILLER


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
    heard_ms: int | None = Field(
        default=None,
        description="Set, with `text` empty, while no words have come from an engine that hears "
        "the take on its own computer: how far into the take it has heard, first 0 as the take "
        "opens, then after each look. The desktop counts a tapped press's silence by it.",
    )


class TranscriptFinal(BaseModel):
    """The text to type."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["transcript.final"] = "transcript.final"
    take_id: str
    text: str


type VoiceErrorCode = Literal[
    "bad_request",
    "stt_unavailable",
    "stt_unsupported",
    "stt_preparing",
    "stt_download_broken",
    "stt_download_failed",
]


class VoiceError(BaseModel):
    """The take can't go on; the server closes the socket after sending it."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["error"] = "error"
    code: VoiceErrorCode = Field(
        description="`bad_request`: a frame the server can't read. `stt_unavailable`: speech "
        "can't be heard now, or the take's text couldn't be heard whole. `stt_unsupported`: local "
        "speech has no runtime on this computer and no cloud speech key is set. `stt_preparing`: "
        "the local model that hears the take is still downloading. `stt_download_broken`: its "
        "download came out wrong twice; it is tried again later. `stt_download_failed`: its last "
        "download try failed (no connection, a host down); the next comes soon."
    )


type DictateEvent = TranscriptPartial | TranscriptFinal | VoiceError
