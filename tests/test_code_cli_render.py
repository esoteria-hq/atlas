"""Tests for friendly model names in `atlas code` CLI banners, `/status`, and `/reviewer`."""

from __future__ import annotations

import io
from typing import Any

import pytest

from atlas.code_cli.client import JsonObject
from atlas.code_cli.render import (
    TerminalRenderer,
    format_reviewer_label,
    format_writer_label,
    friendly_model_label,
)
from atlas.code_cli.slash import SlashContext, handle_slash

pytestmark = pytest.mark.anyio


class _StubWsClient:
    def __init__(self, responses: dict[str, JsonObject]) -> None:
        self.responses = responses

    async def call(
        self,
        method: str,
        params: JsonObject | None = None,
        *,
        keyed: bool = False,
        wait_seconds: float = 120.0,
    ) -> JsonObject:
        del params, keyed, wait_seconds
        return self.responses.get(method, {})


@pytest.mark.parametrize(
    ("raw_id", "expected"),
    [
        ("gpt-6-luna", "GPT-6 Luna"),
        ("gpt-5.6-luna", "GPT-5.6 Luna"),
        ("gpt-5.4", "GPT-5.4"),
        ("claude-opus-5-5", "Claude Opus 5.5"),
        ("claude-sonnet-5-5", "Claude Sonnet 5.5"),
        ("claude-haiku-5-5", "Claude Haiku 5.5"),
        ("anthropic/claude-opus-5.5", "Claude Opus 5.5"),
        ("anthropic/claude-sonnet-5.5", "Claude Sonnet 5.5"),
        ("gemini-4-hydrogen", "Gemini 4 Hydrogen"),
        ("gemini-3.8-flash", "Gemini 3.8 Flash"),
        ("gemini-3.5-flash-lite", "Gemini 3.5 Flash Lite"),
        ("gemini-3.1-pro", "Gemini 3.1 Pro"),
        ("deepseek-flash", "DeepSeek Flash"),
        ("deepseek-v4-pro", "DeepSeek V4 Pro"),
        ("kimi-k3.1-pro", "Kimi K3.1 Pro"),
        ("kimi-k3.1-pro-highspeed", "Kimi K3.1 Pro Fast"),
        ("kimi-k3", "Kimi K3"),
        ("  GPT-6-Luna  ", "GPT-6 Luna"),
        ("custom/local-model", "custom/local-model"),
        ("", ""),
    ],
)
def test_friendly_model_label_maps_known_models_and_falls_back(raw_id: str, expected: str) -> None:
    assert friendly_model_label(raw_id) == expected


def test_friendly_model_label_prefers_catalog_label_when_provided() -> None:
    models_info: JsonObject = {
        "models": [{"id": "future-model-x", "label": "Future Model X"}],
    }
    assert friendly_model_label("future-model-x", models_info) == "Future Model X"


def test_banner_renders_friendly_auto_fusion_and_explicit_model_names() -> None:
    buf = io.StringIO()
    ui = TerminalRenderer(out=buf, color=False)
    models_info: JsonObject = {
        "default_label": "Claude Opus 5.5",
        "default_source_label": "Claude plan",
        "suggested_advisor_model": "gpt-6-luna",
    }

    ui.banner(
        {
            "session_id": "s-banner-1",
            "repo": "acme/app",
            "branch": "main",
            "approval_mode": "ask",
            "advisor_model": "auto",
            "suggested_advisor_model": "gpt-6-luna",
        },
        models_info,
    )
    ui.banner(
        {
            "session_id": "s-banner-2",
            "repo": "acme/app",
            "branch": "feat",
            "approval_mode": "auto",
            "model_override": "claude-sonnet-5-5",
            "advisor_model": "gpt-5.6-luna",
        },
        models_info,
    )
    ui.banner(
        {
            "session_id": "s-banner-3",
            "repo": "acme/app",
            "branch": "custom",
            "approval_mode": "plan",
            "model_override": "custom/local-model",
            "advisor_model": "auto",
        },
        models_info,
    )

    out = buf.getvalue()
    assert "Writer: Claude Opus 5.5 (Claude plan)" in out
    assert "Reviewer: Auto Fusion (GPT-6 Luna)" in out
    assert "Auto Fusion (gpt-6-luna)" not in out
    assert "Writer: Claude Sonnet 5.5" in out
    assert "Reviewer: GPT-5.6 Luna" in out
    assert "Writer: custom/local-model" in out
    assert format_writer_label({"model_override": "deepseek-v4-pro"}) == "DeepSeek V4 Pro"
    assert format_reviewer_label({"advisor_model": None}) == "Off"


async def test_slash_status_renders_friendly_writer_and_reviewer_names() -> None:
    fake: Any = _StubWsClient({"code_git.status": {"branch": "main", "files": []}})

    async def _nobody(_prompt: str) -> str | None:
        return None

    buf = io.StringIO()
    ctx = SlashContext(
        client=fake,
        session={
            "session_id": "s-status-1",
            "workspace_root": "/repo/app",
            "approval_mode": "ask",
            "model_override": "gpt-6-luna",
            "advisor_model": "auto",
            "suggested_advisor_model": "claude-opus-5-5",
        },
        ui=TerminalRenderer(out=buf, color=False),
        read_line=_nobody,
    )
    assert await handle_slash("/status", ctx) == "continue"
    out = buf.getvalue()
    assert "Writer: GPT-6 Luna" in out
    assert "Reviewer: Auto Fusion (Claude Opus 5.5)" in out
    assert "gpt-6-luna" not in out
    assert "claude-opus-5-5" not in out

    buf_explicit = io.StringIO()
    ctx_explicit = SlashContext(
        client=fake,
        session={
            "session_id": "s-status-2",
            "workspace_root": "/repo/app",
            "approval_mode": "auto",
            "model_override": None,
            "advisor_model": "gemini-4-hydrogen",
        },
        ui=TerminalRenderer(out=buf_explicit, color=False),
        read_line=_nobody,
    )
    assert await handle_slash("/status", ctx_explicit) == "continue"
    out_explicit = buf_explicit.getvalue()
    assert "Writer: default" in out_explicit
    assert "Reviewer: Gemini 4 Hydrogen" in out_explicit
