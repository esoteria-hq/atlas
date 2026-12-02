"""Observed model calls and canonical tool outputs for synthetic-provider event replays."""

import asyncio
import json
import time
from typing import Any

import httpx2 as httpx
from openai import AsyncOpenAI

from tests.fakes.side_calls import is_side_call


class AuditTransport(httpx.AsyncBaseTransport):
    """Observe actual calls and canonical tool outputs; never manufacture a model reply."""

    def __init__(
        self, upstream: httpx.AsyncBaseTransport, base_url: str = "https://api.openai.com/v1"
    ) -> None:
        """`base_url` is the Model API's (`atlas.harness.model_apis`): only its Responses
        endpoint is let through."""
        self.upstream = upstream
        self.base_url = base_url
        self._responses = httpx.URL(f"{base_url}/responses")
        self.records: list[dict[str, Any]] = []
        # Words a run's model call holds, and for how many seconds: each holds once, so that run
        # stays at work while other work arrives (verify-atlas's `hold-run`).
        self.holds: list[tuple[str, float]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if (
            request.method != "POST"
            or request.url.host != self._responses.host
            or request.url.path != self._responses.path
        ):
            return httpx.Response(403, json={"error": {"message": "Only Responses is permitted."}})
        value = json.loads(await request.aread())
        record: dict[str, Any] = {
            "side_call": is_side_call(value),
            "model": value["model"],
            "input": [item for item in value.get("input", []) if item.get("type") != "reasoning"],
            "instructions": value.get("instructions", ""),
            "calls": [],
            "usage": {},
        }
        self.records.append(record)
        said = json.dumps(record["input"])
        held = next((h for h in self.holds if h[0] in said and not record["side_call"]), None)
        if held is not None:
            self.holds.remove(held)
            record["held_seconds"] = held[1]
            await asyncio.sleep(held[1])
        started = time.monotonic()
        try:
            response = await self.upstream.handle_async_request(request)
            record["http_status"] = response.status_code
            body = await response.aread()
            if "text/event-stream" in response.headers.get("content-type", ""):
                for line in body.decode().splitlines():
                    if line.startswith("data:") and line[5:].strip() != "[DONE]":
                        self.observe(record, json.loads(line[5:]))
            else:
                result = json.loads(body)
                record["calls"] = [
                    item for item in result.get("output", []) if item.get("type") == "function_call"
                ]
                record["usage"] = result.get("usage", {})
            return response
        finally:
            record["latency_seconds"] = time.monotonic() - started

    @staticmethod
    def observe(record: dict[str, Any], event: dict[str, Any]) -> None:
        if (
            event.get("type") == "response.output_item.done"
            and event["item"].get("type") == "function_call"
        ):
            record["calls"].append(event["item"])
        elif event.get("type") == "response.completed":
            record["usage"] = event["response"].get("usage", {})

    async def aclose(self) -> None:
        await self.upstream.aclose()

    def client(self, key: str) -> AsyncOpenAI:
        return AsyncOpenAI(
            api_key=key,
            base_url=self.base_url,
            max_retries=0,
            http_client=httpx.AsyncClient(transport=self, timeout=90),
        )
