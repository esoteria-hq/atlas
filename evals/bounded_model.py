"""Evaluator-owned HTTP call and conservative spend bounds, including every side call/retry."""

import json
import threading
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import httpx2 as httpx
from openai import AsyncOpenAI

from atlas.harness.pricing import price_of


@dataclass
class EvaluationBudget:
    """Reserve the worst allowed bill before dispatch; never release uncertain reservations."""

    max_calls: int
    max_usd: Decimal
    calls: int = 0
    reserved_usd: Decimal = Decimal(0)
    requests: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    blocked: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def admit(self, body: bytes) -> bool:
        """Reserve one priced Responses request before network dispatch, or refuse it."""
        request: dict[str, Any] = json.loads(body)
        price = price_of(request["model"])
        output = request.get("max_output_tokens")
        if not isinstance(output, int) or isinstance(output, bool) or output <= 0:
            return False
        # UTF-8 bytes bound input tokens; reserve the higher context and cache-write rates too.
        reserved = (
            len(body) * max(price.input, price.cache_write) * price.long_context_input
            + output * price.output * price.long_context_output
        ) / 1_000_000
        with self._lock:
            if self.calls >= self.max_calls or self.reserved_usd + reserved > self.max_usd:
                self.blocked += 1
                return False
            self.calls += 1
            self.reserved_usd += reserved
            self.requests.append(request)
            return True


DEFAULT_BASE_URL = "https://api.openai.com/v1"


class BoundedTransport(httpx.AsyncBaseTransport):
    """Fence SDK retries at HTTP dispatch; all providers in the eval remain synthetic."""

    def __init__(
        self,
        budget: EvaluationBudget,
        upstream: httpx.AsyncBaseTransport,
        *,
        base_url: str = DEFAULT_BASE_URL,
    ) -> None:
        self.budget, self.upstream = budget, upstream
        parsed = httpx.URL(base_url)
        self._allowed_scheme = parsed.scheme
        self._allowed_host = parsed.host
        self._allowed_port = parsed.port
        self._allowed_path = f"{parsed.path.rstrip('/')}/responses"

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if (
            request.method != "POST"
            or request.url.scheme != self._allowed_scheme
            or request.url.host != self._allowed_host
            or request.url.port != self._allowed_port
            or request.url.path != self._allowed_path
        ):
            return httpx.Response(
                403, json={"error": {"message": "Evaluation only allows Responses."}}
            )
        body = await request.aread()
        if not self.budget.admit(body):
            return httpx.Response(402, json={"error": {"message": "Evaluation budget exhausted."}})
        return await self.upstream.handle_async_request(request)

    async def aclose(self) -> None:
        await self.upstream.aclose()


def bounded_client(key: str, budget: EvaluationBudget, *, base_url: str) -> AsyncOpenAI:
    """A real client on the model's API whose calls, retries and side calls share one ceiling."""
    return AsyncOpenAI(
        api_key=key,
        base_url=base_url,
        max_retries=0,
        http_client=httpx.AsyncClient(
            transport=BoundedTransport(
                budget,
                httpx.AsyncHTTPTransport(limits=httpx.Limits(max_keepalive_connections=0)),
                base_url=base_url,
            ),
            timeout=90,
        ),
    )
