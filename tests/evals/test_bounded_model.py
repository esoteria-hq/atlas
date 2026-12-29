"""The evaluator fences actual HTTP attempts independently of Atlas's task accounting."""

import asyncio
import json
from decimal import Decimal

import httpx2 as httpx
import pytest

from evals import bounded_model
from evals.bounded_model import BoundedTransport, EvaluationBudget, bounded_client


def test_call_and_spend_bounds_refuse_before_network_dispatch() -> None:
    dispatched: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        dispatched.append(request)
        return httpx.Response(200, json={})

    async def send(budget: EvaluationBudget) -> list[int]:
        async with httpx.AsyncClient(
            transport=BoundedTransport(budget, httpx.MockTransport(answer))
        ) as client:
            body = {"model": "gpt-6-luna", "max_output_tokens": 100, "input": "hello"}
            return [
                (await client.post("https://api.openai.com/v1/responses", json=body)).status_code
                for _ in range(2)
            ]

    budget = EvaluationBudget(1, Decimal("1"))
    assert asyncio.run(send(budget)) == [200, 402]
    assert len(dispatched) == 1
    assert budget.calls == 1 and budget.blocked == 1
    assert asyncio.run(send(EvaluationBudget(10, Decimal("0")))) == [402, 402]
    assert len(dispatched) == 1


def test_budget_does_not_allow_an_unbounded_output_request() -> None:
    budget = EvaluationBudget(5, Decimal("1"))
    assert not budget.admit(json.dumps({"model": "gpt-6-luna", "input": "hello"}).encode())
    assert budget.calls == 0


@pytest.mark.parametrize(
    ("base_url", "expected_url"),
    [
        ("https://api.deepseek.com", "https://api.deepseek.com/responses"),
        ("https://api.moonshot.ai/v1", "https://api.moonshot.ai/v1/responses"),
        ("https://api.openai.com/v1/", "https://api.openai.com/v1/responses"),
    ],
)
def test_bounded_client_allows_configured_base_url_responses_and_rejects_others(
    monkeypatch: pytest.MonkeyPatch, base_url: str, expected_url: str
) -> None:
    dispatched: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        dispatched.append(str(request.url))
        return httpx.Response(200, json={"id": "resp-1"})

    def make_upstream(**_kwargs: object) -> httpx.AsyncBaseTransport:
        return httpx.MockTransport(answer)

    monkeypatch.setattr(bounded_model.httpx, "AsyncHTTPTransport", make_upstream)

    async def exercise() -> tuple[object, int, int]:
        budget = EvaluationBudget(5, Decimal("1"))
        client = bounded_client("test-key", budget, base_url=base_url)
        try:
            body = {"model": "gpt-6-luna", "max_output_tokens": 100, "input": "hello"}
            ok = await client.post("/responses", cast_to=object, body=body)
            wrong_path = await client._client.post(  # pyright: ignore[reportPrivateUsage] - check HTTP status on disallowed path
                f"{base_url.rstrip('/')}/chat/completions", json=body
            )
            wrong_host = await client._client.post(  # pyright: ignore[reportPrivateUsage] - check HTTP status on disallowed host
                "https://evil.example/v1/responses", json=body
            )
            return ok, wrong_path.status_code, wrong_host.status_code
        finally:
            await client.close()

    ok, wrong_path_status, wrong_host_status = asyncio.run(exercise())
    assert ok == {"id": "resp-1"}
    assert dispatched == [expected_url]
    assert wrong_path_status == 403
    assert wrong_host_status == 403
