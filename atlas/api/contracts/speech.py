"""Settings › Voice and keys speech-to-text configuration over /ws."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SpeechGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SpeechSaveDeepgramKeyParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=512)


class SpeechRemoveDeepgramKeyParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SpeechView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active_id: str
    active_name: str
    local_supported: bool
    deepgram_source: Literal["env", "saved"] | None
    openai_available: bool
