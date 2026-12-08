"""Settings › Voice and keys speech-to-text configuration over /ws."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed

type DeepgramSource = Literal["env", "saved"]


class SpeechGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SpeechSaveDeepgramKeyParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    key: SecretStr = Field(min_length=1, max_length=512)


class SpeechRemoveDeepgramKeyParams(Keyed):
    model_config = ConfigDict(extra="forbid")


class SpeechView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active_id: str
    active_name: str
    local_supported: bool
    deepgram_source: DeepgramSource | None
    openai_available: bool
