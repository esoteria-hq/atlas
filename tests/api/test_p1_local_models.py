"""Auto-detection of running local model servers (Ollama and LM Studio) on self-hosted Atlas."""

import httpx2
import pytest

from atlas import config
from atlas.harness import own_model
from tests.api.rpc import Rpc


def test_local_servers_detects_ollama_and_lm_studio_and_filters_embeddings(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if url == "http://127.0.0.1:11434/v1/models":
            return httpx2.Response(
                200,
                json={"data": [{"id": "qwen3:8b"}, {"id": "nomic-embed-text"}]},
            )
        if url == "http://127.0.0.1:11434/api/version":
            return httpx2.Response(200, json={"version": "0.14.0"})
        if url == "http://127.0.0.1:11434/api/show":
            body = request.content.decode()
            caps = ["tools"] if "qwen3:8b" in body else ["embedding"]
            return httpx2.Response(200, json={"capabilities": caps})
        if url == "http://127.0.0.1:1234/v1/models":
            return httpx2.Response(
                200,
                json={"data": [{"id": "llama-3.3-70b"}, {"id": "text-embedding-3"}]},
            )
        return httpx2.Response(404)

    monkeypatch.setattr(own_model, "http", lambda: httpx2.MockTransport(handle))
    found = rpc.call("model_key.local_servers")["servers"]
    assert found == [
        {
            "name": "Ollama",
            "address": "http://127.0.0.1:11434",
            "models": ["qwen3:8b"],
            "needs_key": False,
        },
        {
            "name": "LM Studio",
            "address": "http://127.0.0.1:1234",
            "models": ["llama-3.3-70b"],
            "needs_key": False,
        },
    ]


def test_local_servers_marks_key_required_and_stays_empty_on_hosted_atlas(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        if str(request.url) == "http://127.0.0.1:1234/v1/models":
            return httpx2.Response(401)
        raise httpx2.ConnectError("connection refused")

    monkeypatch.setattr(own_model, "http", lambda: httpx2.MockTransport(handle))
    found = rpc.call("model_key.local_servers")["servers"]
    assert found == [
        {
            "name": "LM Studio",
            "address": "http://127.0.0.1:1234",
            "models": [],
            "needs_key": True,
        }
    ]

    config.serve_as("hosted")
    assert rpc.call("model_key.local_servers")["servers"] == []
