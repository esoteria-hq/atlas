"""Outbound HTTP request body compression and keep-alive for LLM API transports."""

import gzip
import json
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import httpx2
import pytest
import zstandard
from pydantic import SecretStr

from atlas.harness import own_model
from atlas.harness.compressed_http import (
    KEEPALIVE_EXPIRY_SECONDS,
    RESPONSES_LIMITS,
    CompressingTransport,
    encoding_for_url,
    llm_http_client,
)
from atlas.harness.openai_transport import ModelReply, ModelRequest, OpenAITransport
from atlas.store import model_keys
from atlas.store.db import connect
from atlas.store.sessions import Message
from tests.fakes.fake_model_providers import FakeProviders
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ("url", "wire", "expected"),
    [
        ("https://api.openai.com/v1", "responses", "zstd"),
        ("https://api.anthropic.com", "messages", "gzip"),
        ("https://openrouter.ai/api", "messages", None),
        ("https://api.deepseek.com", "responses", None),
        ("https://api.moonshot.ai/v1", "responses", None),
        ("https://generativelanguage.googleapis.com/v1beta", "generate-content", None),
        ("http://localhost:11434/v1", "responses", None),
        ("http://127.0.0.1:1234/v1", "responses", None),
    ],
)
def test_encoding_for_url_only_enables_known_providers(
    url: str, wire: str, expected: str | None
) -> None:
    assert encoding_for_url(url, wire=wire) == expected


class _Recorder(httpx2.AsyncBaseTransport):
    def __init__(self, statuses: list[int] | None = None) -> None:
        self.requests: list[tuple[str | None, bytes]] = []
        self._statuses = list(statuses or [])
        self.closed = False

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        raw = await request.aread()
        self.requests.append((request.headers.get("content-encoding"), raw))
        status = self._statuses.pop(0) if self._statuses else 200
        return httpx2.Response(status, json={"ok": status < 400})

    async def aclose(self) -> None:
        self.closed = True


@pytest.mark.parametrize("encoding", ["zstd", "gzip"])
async def test_compressing_transport_compresses_large_json_and_skips_small(
    encoding: str,
) -> None:
    inner = _Recorder()
    transport = CompressingTransport(inner, encoding="zstd" if encoding == "zstd" else "gzip")
    large_payload = {"messages": [{"role": "user", "content": "Renewals in March. " * 200}]}
    small_payload = {"messages": [{"role": "user", "content": "Hi"}]}

    async with httpx2.AsyncClient(transport=transport) as client:
        small = await client.post("https://api.example.test/v1/responses", json=small_payload)
        large = await client.post("https://api.example.test/v1/responses", json=large_payload)
        fetched = await client.get("https://api.example.test/v1/models")

    assert small.status_code == 200 and large.status_code == 200 and fetched.status_code == 200
    assert inner.closed
    (small_enc, small_raw), (large_enc, large_raw), (get_enc, _) = inner.requests
    assert small_enc is None
    assert json.loads(small_raw) == small_payload
    assert get_enc is None
    assert large_enc == encoding
    uncompressed_len = len(json.dumps(large_payload).encode())
    assert len(large_raw) < uncompressed_len * 0.35
    decoded = (
        zstandard.ZstdDecompressor().decompress(large_raw)
        if encoding == "zstd"
        else gzip.decompress(large_raw)
    )
    assert json.loads(decoded) == large_payload


@pytest.mark.parametrize("reject_status", [400, 415])
async def test_compressing_transport_falls_back_uncompressed_and_remembers(
    reject_status: int,
) -> None:
    inner = _Recorder(statuses=[reject_status, 200, 200])
    transport = CompressingTransport(inner, encoding="zstd")
    payload = {"input": "A long prompt that compresses very well. " * 100}

    async with httpx2.AsyncClient(transport=transport) as client:
        first = await client.post("https://api.openai.com/v1/responses", json=payload)
        second = await client.post("https://api.openai.com/v1/responses", json=payload)

    assert first.status_code == 200 and second.status_code == 200
    assert not transport.compression_enabled
    encodings = [enc for enc, _ in inner.requests]
    assert encodings == ["zstd", None, None]
    assert json.loads(inner.requests[1][1]) == payload
    assert json.loads(inner.requests[2][1]) == payload


async def test_confirmed_transport_does_not_disable_compression_on_later_400() -> None:
    inner = _Recorder(statuses=[200, 400, 200])
    transport = CompressingTransport(inner, encoding="zstd")
    payload = {"input": "Context text repeated across turns. " * 100}

    async with httpx2.AsyncClient(transport=transport) as client:
        first = await client.post("https://api.openai.com/v1/responses", json=payload)
        overflow = await client.post("https://api.openai.com/v1/responses", json=payload)
        third = await client.post("https://api.openai.com/v1/responses", json=payload)

    assert (first.status_code, overflow.status_code, third.status_code) == (200, 400, 200)
    assert transport.compression_enabled
    assert [enc for enc, _ in inner.requests] == ["zstd", "zstd", "zstd"]


async def test_a_kept_connection_expires_sooner_on_the_responses_api() -> None:
    timeout = httpx2.Timeout(30.0, connect=5.0)
    openai_client = llm_http_client(
        base_url="https://api.openai.com/v1", wire="responses", timeout=timeout
    )
    deepseek_client = llm_http_client(
        base_url="https://api.deepseek.com", wire="responses", timeout=timeout
    )
    openrouter_client = llm_http_client(
        base_url="https://openrouter.ai/api", wire="messages", timeout=timeout
    )
    try:
        openai_transport: Any = openai_client._transport  # pyright: ignore[reportPrivateUsage] - checks configured transport and keepalive
        assert isinstance(openai_transport, CompressingTransport)
        inner: Any = openai_transport._inner  # pyright: ignore[reportPrivateUsage] - verifies wrapped pool keepalive expiry
        assert inner._pool._keepalive_expiry == RESPONSES_LIMITS.keepalive_expiry
        deepseek_transport: Any = deepseek_client._transport  # pyright: ignore[reportPrivateUsage] - checks configured transport and keepalive
        assert not isinstance(deepseek_transport, CompressingTransport)
        assert deepseek_transport._pool._keepalive_expiry == RESPONSES_LIMITS.keepalive_expiry
        openrouter_transport: Any = openrouter_client._transport  # pyright: ignore[reportPrivateUsage] - checks configured keepalive
        assert openrouter_transport._pool._keepalive_expiry == KEEPALIVE_EXPIRY_SECONDS
    finally:
        await openai_client.aclose()
        await deepseek_client.aclose()
        await openrouter_client.aclose()


@pytest.fixture
def _vault_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    import base64

    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    yield


async def test_own_model_compresses_openai_with_zstd_and_anthropic_with_gzip(
    _vault_key: None,
) -> None:
    openai_fake = FakeOpenAI()
    openai_fake.reply("OpenAI compressed reply.")
    providers = FakeProviders(keys={"sk-openai", "sk-anthropic"}, openai=openai_fake)
    providers.reply("Anthropic compressed reply.")
    seen_encodings: list[tuple[str, str | None]] = []

    class _Spy(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            seen_encodings.append((request.url.host, request.headers.get("content-encoding")))
            return await providers.handle_async_request(request)

    own_model.use_http(_Spy())
    long_message = "Detailed account renewal context and history. " * 80
    request = ModelRequest(
        "Help the user.",
        [Message("user", long_message)],
        "high",
        100,
        tools=[{"type": "function", "name": "Calendar", "parameters": {"type": "object"}}],
        cache_scope="chat",
        runs_own=False,
    )
    try:
        with closing(connect()) as db:
            model_keys.save(db, "openai", "gpt-6-luna", SecretStr("sk-openai"), now=1_800_000_000.0)
            transport = OpenAITransport(None, model="deepseek-flash", profile="dana", database=db)
            reply_openai = await transport.reply(request)
            assert isinstance(reply_openai, ModelReply)
            assert reply_openai.text == "OpenAI compressed reply."

            model_keys.save(
                db,
                "anthropic",
                "claude-sonnet-5-5",
                SecretStr("sk-anthropic"),
                now=1_800_000_001.0,
            )
            reply_anthropic = await transport.reply(request)
            assert isinstance(reply_anthropic, ModelReply)
            assert reply_anthropic.text == "Anthropic compressed reply."
    finally:
        own_model.use_http(None)

    assert seen_encodings == [
        ("api.openai.com", "zstd"),
        ("api.anthropic.com", "gzip"),
    ]
