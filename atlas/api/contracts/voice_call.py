"""WS /voice/call: full-duplex live voice call frames, desktop/web -> server and back.

Binary WebSocket frames carry raw mono Int16 PCM:
- Client -> server: 16 kHz PCM from the microphone.
- Server -> client: 24 kHz PCM synthesized speech output.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

VOICE_CALL_INPUT_SAMPLE_RATE = 16_000
VOICE_CALL_OUTPUT_SAMPLE_RATE = 24_000

type VoiceCallStateKind = Literal[
    "connecting", "listening", "thinking", "speaking", "muted", "ended"
]
type VoiceCallRole = Literal["user", "assistant"]
type VoiceCallWorkStatus = Literal["started", "landed"]
type VoiceCallErrorCode = Literal[
    "bad_request",
    "session_not_found",
    "call_already_active",
    "stt_unavailable",
    "tts_unavailable",
    "model_error",
]


class VoiceCallStart(BaseModel):
    """First frame of a live voice call; binds the call to a Teammate or Normal Chat session."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["start"]
    call_id: str
    session_id: str
    voice: str | None = None
    speed: float | None = Field(default=None, ge=0.5, le=2.0)
    language: str | None = None
    greet: bool = True


class VoiceCallMute(BaseModel):
    """Mute or unmute microphone audio; muting mid-utterance flushes pending speech."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["mute"]
    muted: bool


class VoiceCallBargeIn(BaseModel):
    """Caller interrupted Atlas while speaking; carries how many ms of audio actually played."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["barge_in"]
    heard_ms: int = Field(ge=0)


class VoiceCallText(BaseModel):
    """Text sent during an active call (either a typed chat line or a spoken turn)."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["text"]
    text: str
    as_spoken: bool = True


class VoiceCallUpdateSettings(BaseModel):
    """Update call voice, playback speed, or spoken language while the call is live."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["settings"]
    voice: str | None = None
    speed: float | None = Field(default=None, ge=0.5, le=2.0)
    language: str | None = None


class VoiceCallEnd(BaseModel):
    """Hang up cleanly, save the call transcript, and notify the main agent if work is owed."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["end"]


type VoiceCallClientFrame = Annotated[
    VoiceCallStart
    | VoiceCallMute
    | VoiceCallBargeIn
    | VoiceCallText
    | VoiceCallUpdateSettings
    | VoiceCallEnd,
    Field(discriminator="type"),
]


class VoiceCallReady(BaseModel):
    """Call opened and registered; binary audio frames may flow in both directions."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["ready"] = "ready"
    call_id: str
    session_id: str
    teammate_id: str | None = None
    agent_name: str
    sample_rate_in: int = VOICE_CALL_INPUT_SAMPLE_RATE
    sample_rate_out: int = VOICE_CALL_OUTPUT_SAMPLE_RATE
    tts_backend: str
    voice: str
    speed: float


class VoiceCallState(BaseModel):
    """Current live phase of the voice call."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["state"] = "state"
    state: VoiceCallStateKind


class VoiceCallTranscript(BaseModel):
    """Incremental or final spoken transcript line for the caller or Atlas."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["transcript"] = "transcript"
    role: VoiceCallRole
    text: str
    final: bool
    item_id: str
    replaced: bool = False


class VoiceCallInterrupted(BaseModel):
    """Atlas stopped speaking on barge-in and recorded the heard prefix."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["interrupted"] = "interrupted"
    item_id: str
    heard_ms: int
    heard_text: str


class VoiceCallWork(BaseModel):
    """Status of background work relayed between the voice agent and the main agent."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["work"] = "work"
    status: VoiceCallWorkStatus
    summary: str


class VoiceCallError(BaseModel):
    """Recoverable or fatal error reported on the live voice call socket."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["error"] = "error"
    code: VoiceCallErrorCode
    message: str


class VoiceCallEnded(BaseModel):
    """Final receipt emitted right before the server closes the call socket."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["ended"] = "ended"
    call_id: str
    duration_ms: int
    turns_count: int


type VoiceCallServerEvent = Annotated[
    VoiceCallReady
    | VoiceCallState
    | VoiceCallTranscript
    | VoiceCallInterrupted
    | VoiceCallWork
    | VoiceCallError
    | VoiceCallEnded,
    Field(discriminator="type"),
]
