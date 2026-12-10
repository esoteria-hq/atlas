"""Langfuse OTLP trace uploads are gzip-compressed and trace_copy reuses one HTTP client."""

import gzip
import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from atlas import paths
from atlas.connections.reach import Using
from atlas.integrations.langfuse import Langfuse
from atlas.integrations.providers import Providers
from atlas.langfuse_config import LangfuseSettings
from atlas.proactive import trace_copy
from atlas.store.db import connect
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse

pytestmark = pytest.mark.anyio


async def test_send_spans_compresses_compact_otlp_json_with_gzip() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    spans: dict[str, Any] = {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [{"key": "service.name", "value": {"stringValue": "atlas"}}]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "atlas.traces"},
                        "spans": [
                            {
                                "traceId": "a" * 32,
                                "spanId": f"{idx:016x}",
                                "name": "run",
                                "attributes": [
                                    {
                                        "key": "langfuse.observation.input",
                                        "value": {"stringValue": "Repeated prompt context. " * 80},
                                    }
                                ],
                            }
                            for idx in range(5)
                        ],
                    }
                ],
            }
        ]
    }
    plain_len = len(json.dumps(spans).encode("utf-8"))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        await Langfuse(LangfuseSettings(ADDRESS, PUBLIC_KEY, SECRET_KEY), http).send_spans(spans)

    (request,) = seen
    assert request.headers["content-encoding"] == "gzip"
    assert request.headers["content-type"] == "application/json"
    assert request.headers["x-langfuse-ingestion-version"] == "4"
    assert len(request.content) < plain_len * 0.15
    decoded = gzip.decompress(request.content)
    assert b": " not in decoded
    assert json.loads(decoded) == spans


async def test_fake_langfuse_decompresses_gzip_exports() -> None:
    fake = FakeLangfuse()
    payload: dict[str, Any] = {"resourceSpans": []}

    async with fake.client() as http:
        await Langfuse(LangfuseSettings(ADDRESS, PUBLIC_KEY, SECRET_KEY), http).send_spans(payload)

    assert fake.exports == [payload]
    assert fake.export_encodings == ["gzip"]


async def test_trace_copy_reuses_persistent_client_across_cycles_and_closes_when_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    fake = FakeLangfuse()
    created: list[httpx.AsyncClient] = []

    def make_client() -> httpx.AsyncClient:
        client = fake.client()
        created.append(client)
        return client

    copy = trace_copy.copier(http=make_client)
    with closing(connect()) as db:
        using = Using(db, Providers(), lambda: datetime(2026, 10, 10, 9, 0, tzinfo=UTC))
        await copy(using)
        await copy(using)
        assert len(created) == 1
        assert not created[0].is_closed

        paths.config_file().write_text("profile: dana\n")
        await copy(using)
        assert created[0].is_closed
