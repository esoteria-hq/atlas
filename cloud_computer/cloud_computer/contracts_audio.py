"""Audio capture request contract for the cloud computer service."""

from pydantic import Field

from cloud_computer.audio_capture import (
    DEFAULT_AUDIO_SECONDS,
    DEFAULT_MAX_AUDIO_BYTES,
    MAX_AUDIO_BYTES,
    MAX_AUDIO_SECONDS,
    MIN_AUDIO_BYTES,
    AudioFormat,
)
from cloud_computer.contracts_base import SessionRequest


class AudioCaptureRequest(SessionRequest):
    """A bounded virtual-sink audio capture saved to the task's downloads folder."""

    recording_id: str = Field(min_length=1, max_length=128)
    seconds: int = Field(default=DEFAULT_AUDIO_SECONDS, ge=1, le=MAX_AUDIO_SECONDS)
    format: AudioFormat = "mp3"
    silence_seconds: float | None = Field(default=None, gt=0, le=60)
    max_bytes: int = Field(default=DEFAULT_MAX_AUDIO_BYTES, ge=MIN_AUDIO_BYTES, le=MAX_AUDIO_BYTES)
