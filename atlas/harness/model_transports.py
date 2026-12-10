"""Resolve a Subagent type's configured model and build the Responses/Gemini/media transport."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import datetime

from openai import AsyncOpenAI

from atlas.config import secret, subagent_models
from atlas.harness.audio_transport import audio_model_for, audio_transport_for
from atlas.harness.gemini_transport import GeminiTransport
from atlas.harness.model_apis import GEMINI, api_of
from atlas.harness.openai_transport import OpenAITransport, client_from_config
from atlas.harness.own_model import TransportContext
from atlas.harness.video_composite import video_model_for, video_transport_for
from atlas.tools.registry import Transcriber


def model_of(default: str, subagent_type: str | None) -> str:
    """The model `subagent_type` runs on, falling back to `default` when its API key is absent."""
    if (media := video_model_for(subagent_type) or audio_model_for(subagent_type)) is not None:
        return media
    model = subagent_models().get(subagent_type, default) if subagent_type else default
    api = api_of(model)
    if api is GEMINI or api == api_of(default) or secret(api.key_name):
        return model
    return default


def resolve_turn_transport(
    subagent_type: str | None,
    fallback: Callable[[], OpenAITransport],
    *,
    context: TransportContext,
    transcriber: Transcriber | None,
) -> OpenAITransport:
    """Resolve a media-specific transport for video/audio subagents, else call `fallback`."""
    video = (
        video_transport_for(
            subagent_type,
            profile=context.profile,
            database=context.database,
            clock=context.clock,
            transcriber=transcriber,
        )
        if context.database is not None
        else None
    )
    return (
        video
        or audio_transport_for(
            subagent_type,
            fallback,
            transcriber=transcriber,
            context=context,
        )
        or fallback()
    )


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
