"""Codex one-shot rate-limit reset normalization and filtering."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

from atlas.harness import codex_once, codex_program
from atlas.harness.model_errors import PlanLimitHit
from atlas.harness.openai_transport import ModelRequest
from atlas.store.sessions import Message


def _request() -> ModelRequest:
    return ModelRequest(
        instructions="Be helpful",
        history=[Message("user", "Hello")],
        effort="low",
        answer_tokens=256,
        cache_scope="test",
        runs_own=True,
    )


def _run_rate_limit_scenario(
    monkeypatch: pytest.MonkeyPatch, notifications: list[dict[str, Any]]
) -> PlanLimitHit:
    messages: list[dict[str, Any]] = [
        *notifications,
        {
            "method": "turn/completed",
            "params": {
                "threadId": "th-1",
                "turn": {
                    "id": "t-1",
                    "status": "failed",
                    "error": {"codexErrorInfo": "usageLimitExceeded"},
                },
            },
        },
    ]

    class _ScriptedConn:
        async def request(self, _method: str, _params: Any) -> dict[str, Any]:
            return {"turn": {"id": "t-1"}}

        async def next(self) -> dict[str, Any] | None:
            return messages.pop(0) if messages else None

    class _Opened:
        account = "chatgpt"
        plan = "pro"
        version = "0.172.0"
        connection = _ScriptedConn()

    @asynccontextmanager
    async def fake_open(*_args: Any, **_kwargs: Any) -> AsyncGenerator[_Opened]:
        yield _Opened()

    async def fake_start_thread(*_args: Any, **_kwargs: Any) -> tuple[str, str]:
        return ("th-1", "gpt-5.4")

    monkeypatch.setattr(codex_program, "opened", fake_open)
    monkeypatch.setattr(codex_program, "start_thread", fake_start_thread)
    with pytest.raises(PlanLimitHit) as raised:
        asyncio.run(
            codex_once.reply(
                _request(),
                {"instructions": "hi", "input": []},
                Path("/usr/bin/codex"),
                "program",
            )
        )
    return raised.value


def test_codex_once_normalizes_snake_case_ms_rate_limit_reset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    future_s = int(time.time()) + 3600
    hit = _run_rate_limit_scenario(
        monkeypatch,
        [
            {
                "method": "account/rateLimits/updated",
                "params": {
                    "rate_limits": {
                        "primary": {"usedPercent": 100, "resetsAt": future_s * 1000},
                    }
                },
            }
        ],
    )
    assert hit.resets_at == float(future_s)


def test_codex_once_ignores_past_rate_limit_reset_and_preserves_future_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now_s = int(time.time())
    future_s = now_s + 3600
    past_s = now_s - 600
    hit = _run_rate_limit_scenario(
        monkeypatch,
        [
            {
                "method": "account/rateLimits/updated",
                "params": {
                    "rateLimits": {
                        "primary": {"usedPercent": 100, "resetsAt": future_s},
                    }
                },
            },
            {
                "method": "account/rateLimits/updated",
                "params": {
                    "rateLimits": {
                        "primary": {"usedPercent": 100, "resetsAt": past_s},
                    }
                },
            },
        ],
    )
    assert hit.resets_at == float(future_s)

    only_past = _run_rate_limit_scenario(
        monkeypatch,
        [
            {
                "method": "account/rateLimits/updated",
                "params": {
                    "rateLimits": {
                        "primary": {"usedPercent": 100, "resetsAt": past_s},
                    }
                },
            }
        ],
    )
    assert only_past.resets_at is None
