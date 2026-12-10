"""Settings › Models › Embeddings on the wire: local ONNX embedding models with their downloads,
cloud embedding providers with whether their key is present, and the active choice (`"off"` or
unset when using the built-in static skill list). A key crosses the wire only into the engine on
the user's save and never goes out."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed

type LocalEmbeddingState = Literal["installed", "downloading", "missing", "failed"]
type EmbeddingProviderId = Literal["openai"]
type EmbeddingKeyFrom = Literal["key_file", "environment"]
type EmbeddingActiveMode = Literal["local", "cloud", "static"]


class LocalEmbeddingModelView(BaseModel):
    """A quantized ONNX embedding model that runs on this computer, free and private."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    summary: str
    bytes: int
    ram_mb: int
    state: LocalEmbeddingState
    received: int | None = None
    total: int | None = None


class EmbeddingProviderView(BaseModel):
    """A cloud provider that computes embeddings on its own servers with the user's key."""

    model_config = ConfigDict(extra="forbid")

    id: EmbeddingProviderId
    name: str
    keys_at: str
    key_from: EmbeddingKeyFrom | None


class CloudEmbeddingModelView(BaseModel):
    """One cloud provider's embedding model the user can pick once its key is saved."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    provider: EmbeddingProviderView
    model: str = ""
    models: list[str] = Field(default_factory=list)


class EmbeddingsView(BaseModel):
    """Every embedding model Atlas supports, the active choice (`"off"` or None when static), and
    which mode is active right now (`local`, `cloud`, or `static`)."""

    model_config = ConfigDict(extra="forbid")

    chosen: str | None
    active_mode: EmbeddingActiveMode
    local: list[LocalEmbeddingModelView]
    cloud: list[CloudEmbeddingModelView]


class EmbeddingsGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmbeddingModelParams(Keyed):
    """The embedding model a choice, download, cancel, or delete targets (`"off"` uses static)."""

    model: Annotated[str, Field(min_length=1, max_length=200)]


class EmbeddingSaveKeyParams(Keyed):
    """The key pasted for `provider`, checked on a short embedding before keeping. When `key` is
    omitted, keeps the saved key and switches `model`."""

    provider: EmbeddingProviderId
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None
    model: Annotated[str, Field(max_length=200)] | None = None


class EmbeddingProviderParams(Keyed):
    provider: EmbeddingProviderId


class EmbeddingKeyResult(BaseModel):
    """Whether the key passed a live embedding check, said plainly, and the updated view."""

    model_config = ConfigDict(extra="forbid")

    works: bool
    said: str
    embeddings: EmbeddingsView
