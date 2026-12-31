"""chat_initiative.run_case resolves API key and base URL from --model, not default config."""

import argparse
import sys
from pathlib import Path
from typing import Any

import pytest

from evals import bounded_model
from evals.chat_initiative import run_case

ROOT = Path(__file__).resolve().parents[2]


def test_run_case_resolves_api_from_requested_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setenv("OPENAI_API_KEY", "openai-test-key")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-test-key")
    monkeypatch.setenv("MOONSHOT_API_KEY", "kimi-test-key")

    captured: list[tuple[str, str | None]] = []

    class _StopAfterClient(Exception):
        pass

    def fake_bounded_client(api_key: str, _budget: Any, *, base_url: str | None = None) -> Any:
        captured.append((api_key, base_url))
        raise _StopAfterClient

    monkeypatch.setattr(bounded_model, "bounded_client", fake_bounded_client)

    args = argparse.Namespace(
        source=ROOT,
        case="jobs",
        label="test",
        public_web=False,
        model="kimi-k3.1-pro",
        max_calls=1,
        max_usd="1",
    )
    with pytest.raises(_StopAfterClient):
        run_case(args)

    assert captured == [("kimi-test-key", "https://api.moonshot.ai/v1")]
