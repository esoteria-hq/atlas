"""Settings › Voice and keys: speech-to-text model status and Vault-sealed Deepgram key."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed

type LocalSpeechState = Literal["ready", "missing", "downloading", "failed", "unsupported"]


class SpeechGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SpeechSaveKeyParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    key: SecretStr = Field(min_length=1, max_length=512)


class SpeechRemoveKeyParams(Keyed):
    model_config = ConfigDict(extra="forbid")


class SpeechSettingsView(BaseModel):
    """Current speech-to-text configuration and local model availability; never returns keys."""

    model_config = ConfigDict(extra="forbid")

    hosted: bool
    model: str
    deepgram_key_set: bool
    local_supported: bool
    local_state: LocalSpeechState
