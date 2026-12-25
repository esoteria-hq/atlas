"""Playing a voice memo Atlas sent: its stretches of words, then each stretch's speech, which the
engine has Deepgram make the first time it is asked for and keeps
(docs/adr/2026-11-04-atlas-speaks-voice-memos-with-deepgram-aura-2.md)."""

from pydantic import BaseModel, ConfigDict, Field


class VoiceMemoParams(BaseModel):
    """The memo the SendToUser call `tool_call_id` sent in chat `session_id`."""

    model_config = ConfigDict(extra="forbid")

    session_id: str
    tool_call_id: str


class VoiceMemoSegmentsResult(BaseModel):
    """The memo's words in the stretches it is spoken in, in order: a short first one, so it starts
    playing soon, then longer ones, cut between words. `truncated`: the memo ran past the last
    stretch, and the words after it aren't spoken."""

    model_config = ConfigDict(extra="forbid")

    segments: list[str]
    truncated: bool


class VoiceMemoAudioParams(VoiceMemoParams):
    """Stretch `segment` (from 0) of the memo."""

    segment: int = Field(ge=0)


class VoiceMemoAudioResult(BaseModel):
    """The stretch spoken: `data` is the audio, base64, of `media_type` (audio/mpeg)."""

    model_config = ConfigDict(extra="forbid")

    data: str
    media_type: str


class VoiceReadAloudParams(BaseModel):
    """One stretch of an assistant reply to synthesize on demand for Read aloud."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=20_000)
    segment: int = Field(default=0, ge=0)


class VoiceReadAloudResult(BaseModel):
    """One synthesized stretch for Read aloud, plus how many stretches the reply splits into."""

    model_config = ConfigDict(extra="forbid")

    data: str
    media_type: str
    segment: int
    total_segments: int
    truncated: bool
