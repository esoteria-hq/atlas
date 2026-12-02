"""The evaluator fences actual HTTP attempts independently of Atlas's task accounting."""

import asyncio
import json
from decimal import Decimal

import httpx2 as httpx

from evals.bounded_model import BoundedTransport, EvaluationBudget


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
