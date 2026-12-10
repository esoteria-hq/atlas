"""The embedding models Atlas can use for semantic skill retrieval, each declared once: the local
quantized ONNX models it downloads and runs on this computer through ONNX Runtime, and the cloud
ones it reaches with the user's own key. config.yaml's `embeddings: model:` names one of `CHOICES`
by its id, or `"off"` to stay on the static skill list."""

from dataclasses import dataclass
from typing import Literal

OFF = "off"

type Pooling = Literal["cls", "mean"]
type EmbeddingProviderId = Literal["openai"]


@dataclass(frozen=True)
class PinnedFile:
    """A file Atlas downloads, kept only when it has exactly this size and SHA-256."""

    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class LocalEmbeddingModel:
    """A quantized ONNX embedding model Atlas downloads and runs on this computer."""

    id: str
    name: str
    summary: str
    weights: PinnedFile
    vocab: PinnedFile
    dimensions: int
    pooling: Pooling
    query_prefix: str
    floor: float
    ram_mb: int

    @property
    def total_bytes(self) -> int:
        return self.weights.size + self.vocab.size


@dataclass(frozen=True)
class EmbeddingProvider:
    """A company that computes embeddings on its own servers with the user's own key."""

    id: EmbeddingProviderId
    name: str
    key: str
    keys_at: str
    models: tuple[str, ...] = ()


@dataclass(frozen=True)
class CloudEmbeddingModel:
    """One provider's embedding model the user can pick once its key is present."""

    id: str
    name: str
    provider: EmbeddingProvider
    model: str
    dimensions: int
    floor: float

    @property
    def key(self) -> str:
        return self.provider.key


type EmbeddingModel = LocalEmbeddingModel | CloudEmbeddingModel

_BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
_BGE_BASE_SHA = "4d6cd88e18e51a5e020c2c305726d76ada9c03cf"
_BGE_SMALL_SHA = "ea104dacec62c0de699686887e3f920caeb4f3e3"

BGE_BASE = LocalEmbeddingModel(
    id="bge-base-en-v1.5",
    name="BGE Base (recommended)",
    summary="Best local accuracy · ~210 MB RAM · ~5 ms",
    weights=PinnedFile(
        name="model.onnx",
        url=f"https://huggingface.co/Xenova/bge-base-en-v1.5/resolve/{_BGE_BASE_SHA}/onnx/model_quantized.onnx",
        size=110_083_337,
        sha256="c9729cc84cbd0e9fecc759505d2be65916c9fe05222d7ea26c65fcb3382af38d",
    ),
    vocab=PinnedFile(
        name="vocab.txt",
        url=f"https://huggingface.co/Xenova/bge-base-en-v1.5/resolve/{_BGE_BASE_SHA}/vocab.txt",
        size=231_508,
        sha256="07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
    ),
    dimensions=768,
    pooling="cls",
    query_prefix=_BGE_QUERY_PREFIX,
    floor=0.47,
    ram_mb=210,
)

BGE_SMALL = LocalEmbeddingModel(
    id="bge-small-en-v1.5",
    name="BGE Small (lightweight)",
    summary="Smaller footprint · ~70 MB RAM · ~2 ms",
    weights=PinnedFile(
        name="model.onnx",
        url=f"https://huggingface.co/Xenova/bge-small-en-v1.5/resolve/{_BGE_SMALL_SHA}/onnx/model_quantized.onnx",
        size=34_014_426,
        sha256="6c9c6101a956d62dfb5e7190c538226c0c5bb9cb27b651234b6df063ee7dbfe4",
    ),
    vocab=PinnedFile(
        name="vocab.txt",
        url=f"https://huggingface.co/Xenova/bge-small-en-v1.5/resolve/{_BGE_SMALL_SHA}/vocab.txt",
        size=231_508,
        sha256="07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
    ),
    dimensions=384,
    pooling="cls",
    query_prefix=_BGE_QUERY_PREFIX,
    floor=0.51,
    ram_mb=70,
)

OPENAI_PROVIDER = EmbeddingProvider(
    id="openai",
    name="OpenAI",
    key="OPENAI_API_KEY",
    keys_at="https://platform.openai.com/api-keys",
    models=("text-embedding-3-small", "text-embedding-3-large"),
)

OPENAI_SMALL = CloudEmbeddingModel(
    id="openai:text-embedding-3-small",
    name="OpenAI text-embedding-3-small",
    provider=OPENAI_PROVIDER,
    model="text-embedding-3-small",
    dimensions=1536,
    floor=0.25,
)

DEFAULT_LOCAL = BGE_BASE
LOCAL: tuple[LocalEmbeddingModel, ...] = (BGE_BASE, BGE_SMALL)
CLOUD: tuple[CloudEmbeddingModel, ...] = (OPENAI_SMALL,)
PROVIDERS: tuple[EmbeddingProvider, ...] = (OPENAI_PROVIDER,)
CHOICES: tuple[EmbeddingModel, ...] = (*LOCAL, *CLOUD)

_BY_ID: dict[str, EmbeddingModel] = {model.id: model for model in CHOICES}
_CLOUD_BY_PROVIDER: dict[EmbeddingProviderId, CloudEmbeddingModel] = {
    model.provider.id: model for model in CLOUD
}


def for_provider(provider_id: EmbeddingProviderId, model_name: str | None) -> CloudEmbeddingModel:
    """`provider_id`'s default cloud embedding model, or the same provider with a custom model."""
    base = _CLOUD_BY_PROVIDER[provider_id]
    chosen = (model_name or "").strip()
    if not chosen or chosen == base.model:
        return base
    dims = 3072 if chosen == "text-embedding-3-large" else base.dimensions
    return CloudEmbeddingModel(
        id=f"{provider_id}:{chosen}",
        name=f"{base.provider.name} {chosen}",
        provider=base.provider,
        model=chosen,
        dimensions=dims,
        floor=base.floor,
    )


def choice(model_id: str) -> EmbeddingModel | None:
    """The declared embedding model `model_id` names, including `openai:<model>` variants."""
    if model_id in _BY_ID:
        return _BY_ID[model_id]
    provider_id, sep, custom = model_id.partition(":")
    if sep and provider_id == "openai" and custom.strip():
        return for_provider("openai", custom)
    return None
