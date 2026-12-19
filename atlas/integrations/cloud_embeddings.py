"""Cloud embedding client for OpenAI's `/v1/embeddings` endpoint and the key check Settings ›
Models › Embeddings runs before saving a key. Keys never appear in logs or returned messages."""

import asyncio
import base64
from dataclasses import dataclass
from typing import Any, cast
from weakref import WeakKeyDictionary

import httpx
import numpy as np

from atlas.embedding_models import CloudEmbeddingModel

_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
_LIMITS = httpx.Limits(max_connections=20, max_keepalive_connections=5, keepalive_expiry=60.0)
_OPENAI_URL = "https://api.openai.com/v1/embeddings"
# OpenAI accepts up to 2048 inputs / 300k tokens per call; Atlas caps texts at 2000 chars.
_BATCH_SIZE = 256
_MAX_CONCURRENT_BATCHES = 4
_clients: WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = WeakKeyDictionary()


def _network() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=_TIMEOUT, limits=_LIMITS)


def _shared_client() -> httpx.AsyncClient:
    """Persistent client per running event loop so embedding batches reuse TLS connections."""
    loop = asyncio.get_running_loop()
    client = _clients.get(loop)
    if client is None or client.is_closed:
        client = _network()
        _clients[loop] = client
    return client


def _decode_embedding(raw: object) -> np.ndarray[Any, Any]:
    if isinstance(raw, str):
        return np.frombuffer(base64.b64decode(raw), dtype="<f4").astype(np.float32, copy=False)
    return np.asarray(raw, dtype=np.float32)


class CloudEmbeddingError(RuntimeError):
    """A cloud embedding request failed."""


@dataclass(frozen=True)
class KeyCheck:
    works: bool
    said: str


def _parse_response(
    model: CloudEmbeddingModel, response: httpx.Response, expected: int
) -> np.ndarray[Any, Any]:
    if response.status_code != 200:
        raise CloudEmbeddingError(
            f"{model.provider.name} embeddings returned HTTP {response.status_code}."
        )
    payload = cast(dict[str, Any], response.json())
    items = sorted(
        cast(list[dict[str, Any]], payload.get("data", [])),
        key=lambda item: int(item.get("index", 0)),
    )
    if len(items) != expected:
        raise CloudEmbeddingError(
            f"{model.provider.name} returned {len(items)} embeddings for {expected} texts."
        )
    arr = np.vstack([_decode_embedding(item["embedding"]) for item in items]).astype(
        np.float32, copy=False
    )
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    return (arr / np.clip(norms, 1e-12, None)).astype(np.float32)


async def _embed_batch(
    client: httpx.AsyncClient,
    model: CloudEmbeddingModel,
    key: str,
    batch: list[str],
) -> np.ndarray[Any, Any]:
    response = await client.post(
        _OPENAI_URL,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={"model": model.model, "input": batch, "encoding_format": "base64"},
    )
    return _parse_response(model, response, len(batch))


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
    client = http if http is not None else _shared_client()
    batches = [texts[offset : offset + _BATCH_SIZE] for offset in range(0, len(texts), _BATCH_SIZE)]
    if len(batches) == 1:
        return await _embed_batch(client, model, key, batches[0])
    gate = asyncio.Semaphore(_MAX_CONCURRENT_BATCHES)

    async def run(batch: list[str]) -> np.ndarray[Any, Any]:
        async with gate:
            return await _embed_batch(client, model, key, batch)

    chunks = await asyncio.gather(*(run(batch) for batch in batches))
    return np.vstack(chunks)


def embed_cloud_sync(
    model: CloudEmbeddingModel,
    key: str,
    texts: list[str],
    *,
    http: httpx.Client | None = None,
) -> np.ndarray[Any, Any]:
    """Synchronous cloud embedding for store search/dedup callers outside an async loop."""
    if not texts:
        return np.zeros((0, model.dimensions), dtype=np.float32)
    chunks: list[np.ndarray[Any, Any]] = []
    if http is not None:
        for offset in range(0, len(texts), _BATCH_SIZE):
            batch = texts[offset : offset + _BATCH_SIZE]
            response = http.post(
                _OPENAI_URL,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"model": model.model, "input": batch, "encoding_format": "base64"},
            )
            chunks.append(_parse_response(model, response, len(batch)))
        return np.vstack(chunks)
    with httpx.Client(timeout=_TIMEOUT, limits=_LIMITS) as client:
        return embed_cloud_sync(model, key, texts, http=client)


async def check_key(
    model: CloudEmbeddingModel,
    key: str,
    *,
    http: httpx.AsyncClient | None = None,
) -> KeyCheck:
    """Try `key` on a single short embedding request and report plainly whether it works."""
    client = http if http is not None else _shared_client()
    try:
        response = await client.post(
            _OPENAI_URL,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={"model": model.model, "input": ["hello"], "encoding_format": "base64"},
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
