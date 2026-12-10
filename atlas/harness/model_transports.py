"""Resolve a Subagent type's configured model and build the Responses/Gemini transport for it."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import datetime

from openai import AsyncOpenAI

from atlas.config import secret, subagent_models
from atlas.harness.gemini_transport import GeminiTransport
from atlas.harness.model_apis import GEMINI, api_of
from atlas.harness.openai_transport import OpenAITransport, client_from_config


def model_of(default: str, subagent_type: str | None) -> str:
    """The model `subagent_type` runs on, falling back to `default` when its API key is absent."""
    model = subagent_models().get(subagent_type, default) if subagent_type else default
    api = api_of(model)
    if api is GEMINI or api == api_of(default) or secret(api.key_name):
        return model
    return default


def build_transport(
    model: str,
    *,
    openai: AsyncOpenAI | None,
    profile: str,
    database: sqlite3.Connection,
    clock: Callable[[], datetime],
) -> OpenAITransport:
    """Create the transport serving `model` (GeminiTransport for Gemini, else OpenAITransport)."""
    if api_of(model) is GEMINI:
        return GeminiTransport(
            secret(GEMINI.key_name),
            model=model,
            profile=profile,
            database=database,
            clock=clock,
        )
    return OpenAITransport(
        client_from_config(model) or openai,
        model=model,
        profile=profile,
        database=database,
        clock=clock,
    )
