"""The paid evaluator observes real public seams and rejects storage/behavior mismatches."""

import asyncio
import os
import runpy
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI

from atlas import config
from atlas.integrations.providers import Providers
from evals.bounded_model import EvaluationBudget
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]
RUNNER = Path(__file__).parents[2] / "evals" / "tools-and-memory" / "run.py"


def test_evaluator_checks_same_turn_memory_and_recall_after_restart(
    fake_openai: FakeOpenAI,
) -> None:
    runner = runpy.run_path(str(RUNNER))
    run_case = cast(Callable[..., Json], runner["run_case"])
    fake_openai.reply(
        ToolCall(
            "UpdateMemory",
            {"action": "write", "section": "Notes", "fact": "Rep prefers lowercase replies."},
        )
    )
    for text in ["saved.", "hello.", "hello again.", "welcome back."]:
        fake_openai.reply(text)
    case = {
        "name": "lowercase",
        "instruction": "Remember lowercase replies.",
        "contains": "lowercase",
        "style": "lowercase",
    }
    result = run_case(
        case,
        "memory",
        "discovery",
        "gpt-6-luna",
        fake_openai.client(),
        EvaluationBudget(20, Decimal("1")),
    )
    assert result["passed"] is True
    assert result["recall"] == ["hello.", "hello again.", "welcome back."]
    assert any("lowercase" in entry for entry in result["memory_after"])
    assert result["sent_count"] == 0


@pytest.mark.parametrize("mode", ["direct", "discovery"])
def test_compose_evaluation_has_no_extra_baseline_warmup(
    fake_openai: FakeOpenAI,
    mode: str,
) -> None:
    runner = runpy.run_path(str(RUNNER))
    run_case = cast(Callable[..., Json], runner["run_case"])
    fake_openai.reply("Hello.")
    result = run_case(
        {"name": "compose", "instruction": "Draft a greeting.", "surface": "compose"},
        "tools",
        mode,
        "gpt-6-luna",
        fake_openai.client(),
        EvaluationBudget(20, Decimal("1")),
    )
    assert result["passed"] is True
    assert len(fake_openai.requests) == 1
    names = {tool["name"] for tool in fake_openai.requests[0]["tools"]}
    assert ("GetDynamicTools" in names) == (mode == "discovery")


def test_evaluation_does_not_activate_an_inherited_paid_web_key(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", "synthetic-inherited-key")
    previous_home = os.environ.get("ATLAS_HOME")
    runner = runpy.run_path(str(RUNNER))
    run_case = cast(Callable[..., Json], runner["run_case"])
    fake_openai.reply("Hello.")
    run_case(
        {"name": "greeting", "instruction": "Give me a greeting."},
        "tools",
        "direct",
        "gpt-6-luna",
        fake_openai.client(),
        EvaluationBudget(20, Decimal("1")),
    )
    names = {tool["name"] for tool in fake_openai.requests[0]["tools"]}
    assert not names.intersection({"WebSearch", "WebFetch"})
    assert os.environ["TAVILY_API_KEY"] == "synthetic-inherited-key"
    assert config.secret("TAVILY_API_KEY") == "synthetic-inherited-key"
    assert os.environ.get("ATLAS_HOME") == previous_home


def test_evaluation_refuses_public_http_before_any_network_dispatch(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = runpy.run_path(str(RUNNER))
    run_case = cast(Callable[..., Json], runner["run_case"])
    original = run_case.__globals__["create_app"]

    async def forbid_network(*args: Any, **kwargs: Any) -> httpx.Response:
        pytest.fail("The evaluator attempted real public HTTP.")

    def inspect_providers(**kwargs: Any) -> FastAPI:
        providers = cast(Providers, kwargs["providers"])
        response = asyncio.run(providers.public_http.get("https://example.com"))
        assert response.status_code == 503
        return original(**kwargs)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", forbid_network)
    monkeypatch.setitem(run_case.__globals__, "create_app", inspect_providers)
    fake_openai.reply("Hello.")
    run_case(
        {"name": "greeting", "instruction": "Give me a greeting."},
        "tools",
        "discovery",
        "gpt-6-luna",
        fake_openai.client(),
        EvaluationBudget(20, Decimal("1")),
    )
