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


type VoiceStatusKind = Literal["warming", "listening"]


class VoiceStatus(BaseModel):
    """Startup readiness update sent when opening speech recognition takes noticeable time."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["status"] = "status"
    status: VoiceStatusKind


class TranscriptPartial(BaseModel):
    """The take's running text so far."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["transcript.partial"] = "transcript.partial"
    text: str
    heard_ms: int | None = Field(
        default=None,
        description="Set, with `text` empty, while no words have come from an engine that hears "
        "the take on its own computer: how far into the take it has heard, first 0 as the take "
        "opens. The desktop counts a tapped press's silence by it.",
    )
    voice_checked: bool | None = Field(
        default=None,
        description="True with `heard_ms` from an engine that hears only the voice its detector "
        "finds: `heard_ms` is then how far it heard with nothing left to make out, 0.7 s behind "
        "the detector, and stops where a voice it hasn't made out begins, or one that ended under "
        "a second ago, so the desktop ends a tapped press on it alone, with no loudness check of "
        "its own. Older engines, and an engine whose detector is missing or won't load, leave it "
        "out.",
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
    "stt_key_refused",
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
        "download try failed (no connection, a host down); the next comes soon. "
        "`stt_key_refused`: the cloud service the user chose refused their key, or there is none; "
        "Settings › Speech fixes it."
    )


type DictateEvent = VoiceStatus | TranscriptPartial | TranscriptFinal | VoiceError
