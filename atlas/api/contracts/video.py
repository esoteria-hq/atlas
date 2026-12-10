"""Settings › Models › Video on the wire: cloud video providers (native and composite) plus a
local model server, the active model, and key/server setup (`video.get`, `.choose`, `.save_key`,
`.test_key`, `.remove_key`, `.save_server`, `.remove_server`). Keys cross the wire only into the
engine and never come back."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed

type CloudVideoProviderId = Literal[
    "gemini", "openai", "anthropic", "openrouter", "deepseek", "kimi"
]
type VideoMode = Literal["native", "composite"]
type VideoKeyFrom = Literal["key_file", "environment"]


class VideoProviderView(BaseModel):
    """A cloud video provider: where the user gets a key, and whether Atlas already holds one."""

    model_config = ConfigDict(extra="forbid")

    id: CloudVideoProviderId
    name: str
    keys_at: str
    key_from: VideoKeyFrom | None


class VideoModelView(BaseModel):
    """One cloud provider's video model entry in Settings › Models › Video."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    provider: VideoProviderView
    mode: VideoMode
    cannot: str
    model: str = ""
    models: list[str] = Field(default_factory=list)


class LocalVideoServerView(BaseModel):
    """The user's local vision model server for offline video understanding."""

    model_config = ConfigDict(extra="forbid")

    address: str | None
    model: str | None
    key_from: VideoKeyFrom | None
    models: list[str] = Field(default_factory=list)


class VideoView(BaseModel):
    """Every cloud video provider, the optional local model server, and the active model id."""

    model_config = ConfigDict(extra="forbid")

    chosen: str | None
    models: list[VideoModelView]
    server: LocalVideoServerView


class VideoGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VideoModelParams(Keyed):
    """The video model id to activate (`gemini-3.1-pro`, `anthropic:claude-opus-5-5`, or
    `model-server:<model>`)."""

    model: Annotated[str, Field(min_length=1, max_length=200)]


class VideoSaveKeyParams(Keyed):
    """A cloud video provider's key (optional when already saved) and selected model."""

    provider: CloudVideoProviderId
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None
    model: Annotated[str, Field(max_length=200)] | None = None


class VideoTestKeyParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: CloudVideoProviderId
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None


class VideoProviderParams(Keyed):
    provider: CloudVideoProviderId


class VideoSaveServerParams(Keyed):
    """Local OpenAI-compatible model server address, model ID, and optional API key."""

    address: Annotated[str, Field(min_length=1, max_length=500)]
    model: Annotated[str, Field(min_length=1, max_length=200)]
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None


class VideoRemoveServerParams(Keyed):
    pass


class VideoKeyCheckView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    works: bool
    said: str


class VideoKeyResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    works: bool
    said: str
    video: VideoView
