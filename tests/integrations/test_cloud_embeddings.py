"""Cloud embeddings use compact base64 float32 wire responses and reuse HTTP clients."""

import base64
import json

import httpx
import numpy as np
import pytest

from atlas.embedding_models import OPENAI_SMALL
from atlas.integrations import cloud_embeddings

pytestmark = pytest.mark.anyio


async def test_embed_cloud_requests_base64_and_decodes_float32_vectors() -> None:
    raw_vecs = [
        np.array([3.0, 4.0, 0.0], dtype="<f4"),
        np.array([0.0, 5.0, 12.0], dtype="<f4"),
    ]
    seen_payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen_payloads.append(body)
        data = [
            {
                "index": idx,
                "embedding": base64.b64encode(vec.tobytes()).decode("ascii"),
            }
            for idx, vec in enumerate(raw_vecs)
        ]
        return httpx.Response(200, json={"data": data})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await cloud_embeddings.embed_cloud(
            OPENAI_SMALL, "sk-test", ["first", "second"], http=client
        )

    assert seen_payloads == [
        {"model": OPENAI_SMALL.model, "input": ["first", "second"], "encoding_format": "base64"}
    ]
    assert result.dtype == np.float32
    assert result.shape == (2, 3)
    assert np.allclose(result[0], [0.6, 0.8, 0.0])
    assert np.allclose(result[1], [0.0, 5.0 / 13.0, 12.0 / 13.0])


async def test_embed_cloud_base64_cuts_wire_size_over_float_json_and_keeps_list_compat() -> None:
    rng = np.random.default_rng(7)
    vec = rng.standard_normal(1536).astype("<f4")
    b64_body = json.dumps(
        {"data": [{"index": 0, "embedding": base64.b64encode(vec.tobytes()).decode()}]}
    ).encode()
    float_body = json.dumps({"data": [{"index": 0, "embedding": vec.tolist()}]}).encode()
    assert len(b64_body) < len(float_body) * 0.45

    def list_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=float_body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(list_handler)) as client:
        decoded_list = await cloud_embeddings.embed_cloud(
            OPENAI_SMALL, "sk-test", ["compat"], http=client
        )

    def b64_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b64_body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(b64_handler)) as client:
        decoded_b64 = await cloud_embeddings.embed_cloud(
            OPENAI_SMALL, "sk-test", ["compat"], http=client
        )

    assert np.allclose(decoded_b64, decoded_list, atol=1e-6)


async def test_embed_cloud_reuses_shared_client_on_same_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_client = httpx.AsyncClient
    created: list[httpx.AsyncClient] = []

    def make_client(*_args: object, **_kwargs: object) -> httpx.AsyncClient:
        client = real_client(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    200,
                    json={
                        "data": [
                            {
                                "index": 0,
                                "embedding": base64.b64encode(
                                    np.array([1.0, 0.0], dtype="<f4").tobytes()
                                ).decode(),
                            }
                        ]
                    },
                )
            )
        )
        created.append(client)
        return client

    monkeypatch.setattr(httpx, "AsyncClient", make_client)
    try:
        await cloud_embeddings.embed_cloud(OPENAI_SMALL, "sk-test", ["one"])
        await cloud_embeddings.embed_cloud(OPENAI_SMALL, "sk-test", ["two"])
        assert len(created) == 1
    finally:
        for client in created:
            await client.aclose()
