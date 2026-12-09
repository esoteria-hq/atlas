"""Cloud embedding client for OpenAI's `/v1/embeddings` endpoint and the key check Settings ›
Models › Embeddings runs before saving a key. Keys never appear in logs or returned messages."""

from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any, cast

import httpx
import numpy as np

from atlas.embedding_models import CloudEmbeddingModel

_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
_OPENAI_URL = "https://api.openai.com/v1/embeddings"
_BATCH_SIZE = 100


class CloudEmbeddingError(RuntimeError):
    """A cloud embedding request failed."""


@dataclass(frozen=True)
class KeyCheck:
    works: bool
    said: str


async def embed_cloud(
    model: CloudEmbeddingModel,
    key: str,
    texts: list[str],
    *,
    http: httpx.AsyncClient | None = None,
) -> np.ndarray[Any, Any]:
    """Embed `texts` into L2-normalized float32 vectors using `model`'s cloud API."""
    if not texts:
        return np.zeros((0, model.dimensions), dtype=np.float32)
    client_cm = nullcontext(http) if http is not None else httpx.AsyncClient(timeout=_TIMEOUT)
    chunks: list[np.ndarray[Any, Any]] = []
    async with client_cm as client:
        for offset in range(0, len(texts), _BATCH_SIZE):
            batch = texts[offset : offset + _BATCH_SIZE]
            response = await client.post(
                _OPENAI_URL,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"model": model.model, "input": batch},
            )
            if response.status_code != 200:
                raise CloudEmbeddingError(
                    f"{model.provider.name} embeddings returned HTTP {response.status_code}."
                )
            payload = cast(dict[str, Any], response.json())
            items = sorted(
                cast(list[dict[str, Any]], payload.get("data", [])),
                key=lambda item: int(item.get("index", 0)),
            )
            if len(items) != len(batch):
                raise CloudEmbeddingError(
                    f"{model.provider.name} returned {len(items)} embeddings "
                    f"for {len(batch)} texts."
                )
            arr = np.asarray([item["embedding"] for item in items], dtype=np.float32)
            norms = np.linalg.norm(arr, axis=1, keepdims=True)
            chunks.append((arr / np.clip(norms, 1e-12, None)).astype(np.float32))
    return np.vstack(chunks)


async def check_key(
    model: CloudEmbeddingModel,
    key: str,
    *,
    http: httpx.AsyncClient | None = None,
) -> KeyCheck:
    """Try `key` on a single short embedding request and report plainly whether it works."""
    client_cm = nullcontext(http) if http is not None else httpx.AsyncClient(timeout=_TIMEOUT)
    try:
        async with client_cm as client:
            response = await client.post(
                _OPENAI_URL,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"model": model.model, "input": ["hello"]},
            )
    except httpx.HTTPError:
        return KeyCheck(
            works=False,
            said=(
                f"Atlas couldn't reach {model.provider.name}. Check your connection and try again."
            ),
        )
    if response.status_code == 200:
        return KeyCheck(works=True, said=f"Your {model.provider.name} key works.")
    if response.status_code in (401, 403):
        return KeyCheck(
            works=False,
            said=f"{model.provider.name} refused that key. Check it and paste it again.",
        )
    if response.status_code == 429:
        return KeyCheck(
            works=False,
            said=f"{model.provider.name} rate-limited or ran out of credit on that key.",
        )
    return KeyCheck(
        works=False,
        said=f"{model.provider.name} returned HTTP {response.status_code}. Try again in a moment.",
    )
