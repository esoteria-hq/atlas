"""Settings › Models › Audio (Audio understanding) on the wire: cloud native audio providers plus
a local audio model server (`audio.get`, `.choose`, `.save_key`, `.test_key`, `.remove_key`,
`.save_server`, `.remove_server`)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed

type CloudAudioProviderId = Literal["gemini", "openai", "mistral", "openrouter"]
type AudioKeyFrom = Literal["key_file", "environment"]


class AudioProviderView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: CloudAudioProviderId
    name: str
    keys_at: str
    key_from: AudioKeyFrom | None


class AudioModelView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    provider: AudioProviderView
    cannot: str
    model: str = ""
    models: list[str] = Field(default_factory=list)


class LocalAudioServerView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str | None
    model: str | None
    key_from: AudioKeyFrom | None
    models: list[str] = Field(default_factory=list)


class AudioView(BaseModel):
    """Native audio understanding providers, optional local server, and the active model id."""

    model_config = ConfigDict(extra="forbid")

    chosen: str | None
    models: list[AudioModelView]
    server: LocalAudioServerView


class AudioGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AudioModelParams(Keyed):
    model: Annotated[str, Field(min_length=1, max_length=200)]


class AudioSaveKeyParams(Keyed):
    provider: CloudAudioProviderId
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None
    model: Annotated[str, Field(max_length=200)] | None = None


class AudioTestKeyParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: CloudAudioProviderId
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None


class AudioProviderParams(Keyed):
    provider: CloudAudioProviderId


class AudioSaveServerParams(Keyed):
    address: Annotated[str, Field(min_length=1, max_length=500)]
    model: Annotated[str, Field(min_length=1, max_length=200)]
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None


class AudioRemoveServerParams(Keyed):
    pass


class AudioKeyCheckView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    works: bool
    said: str


class AudioKeyResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    works: bool
    said: str
    audio: AudioView
