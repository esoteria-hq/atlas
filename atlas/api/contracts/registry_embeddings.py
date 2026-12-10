"""Settings › Models › Embeddings: the RPC descriptors that list embedding models, choose one (or
`"off"` for the built-in static skill list), download/cancel/delete a local ONNX model, and save,
test, or remove a cloud provider's key."""

from atlas.api.contracts.embeddings import (
    EmbeddingKeyResult,
    EmbeddingModelParams,
    EmbeddingProviderParams,
    EmbeddingSaveKeyParams,
    EmbeddingsGetParams,
    EmbeddingsView,
)
from atlas.api.contracts.registry_types import MethodContract

EMBEDDINGS_GET = MethodContract(
    "embeddings.get",
    EmbeddingsGetParams,
    EmbeddingsView,
    "Every embedding model Atlas supports, local ONNX download states, cloud provider key status, "
    "and which mode is active (`local`, `cloud`, or `static`). Never returns a key.",
)
EMBEDDINGS_CHOOSE = MethodContract(
    "embeddings.choose",
    EmbeddingModelParams,
    EmbeddingsView,
    "Use this embedding model from the next chat on, or `off` to stay on the built-in static "
    "skill list. Refused (invalid params) for an unknown model, a local model not on disk yet, "
    "or a cloud model whose provider has no key.",
)
EMBEDDINGS_DOWNLOAD = MethodContract(
    "embeddings.download",
    EmbeddingModelParams,
    EmbeddingsView,
    "Start downloading a local ONNX embedding model in the background; embeddings.get reports "
    "its progress. Refused (invalid params) for an id that isn't a local embedding model.",
)
EMBEDDINGS_CANCEL = MethodContract(
    "embeddings.cancel",
    EmbeddingModelParams,
    EmbeddingsView,
    "Stop an in-progress local embedding model download; nothing partial stays on disk.",
)
EMBEDDINGS_DELETE = MethodContract(
    "embeddings.delete",
    EmbeddingModelParams,
    EmbeddingsView,
    "Delete a downloaded local embedding model from this computer. Refused (invalid params) "
    "while that model is active.",
)
EMBEDDINGS_SAVE_KEY = MethodContract(
    "embeddings.save_key",
    EmbeddingSaveKeyParams,
    EmbeddingKeyResult,
    "Try the pasted key with a short embedding call and save it to the key file only if it works.",
)
EMBEDDINGS_TEST_KEY = MethodContract(
    "embeddings.test_key",
    EmbeddingProviderParams,
    EmbeddingKeyResult,
    "Try the provider's saved key on a short embedding call and report plainly whether it works.",
)
EMBEDDINGS_REMOVE_KEY = MethodContract(
    "embeddings.remove_key",
    EmbeddingProviderParams,
    EmbeddingsView,
    "Remove the provider's key from the key file. If Atlas used that cloud model, falls back to "
    "an installed local model or the built-in static skill list.",
)

EMBEDDING_METHODS = (
    EMBEDDINGS_GET,
    EMBEDDINGS_CHOOSE,
    EMBEDDINGS_DOWNLOAD,
    EMBEDDINGS_CANCEL,
    EMBEDDINGS_DELETE,
    EMBEDDINGS_SAVE_KEY,
    EMBEDDINGS_TEST_KEY,
    EMBEDDINGS_REMOVE_KEY,
)
