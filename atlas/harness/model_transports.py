"""Resolve a Subagent type's configured model and build the Responses/Gemini/media transport."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from openai import AsyncOpenAI

from atlas.config import Effort, ReasoningSummary, secret, subagent_models
from atlas.harness.audio_transport import audio_model_for, audio_transport_for
from atlas.harness.gemini_transport import GeminiTransport
from atlas.harness.model_apis import GEMINI, api_of
from atlas.harness.openai_transport import OpenAITransport, client_from_config
from atlas.harness.own_model import TransportContext
from atlas.harness.video_composite import video_model_for, video_transport_for
from atlas.store import tasks
from atlas.store.sessions import ChatOptions, find_session
from atlas.tools.registry import Transcriber


def resolve_chat_options(
    database: sqlite3.Connection,
    session_id: str,
    *,
    is_top_level: bool,
    chat_options: ChatOptions | None,
) -> ChatOptions | None:
    """Resolve top-level session model/effort overrides from `chat_options` or the stored row."""
    if not is_top_level:
        return None
    existing = find_session(database, session_id)
    if chat_options is None:
        return existing.chat_options if existing is not None else None
    if existing is None:
        return chat_options
    return ChatOptions(
        chat_mode=existing.chat_mode,
        model_override=(
            chat_options.model_override
            if chat_options.model_override is not None
            else existing.model_override
        ),
        effort_override=(
            chat_options.effort_override
            if chat_options.effort_override is not None
            else existing.effort_override
        ),
    )


def reasoning_summary_for(
    task: tasks.Task, effort: Effort, default: ReasoningSummary
) -> ReasoningSummary:
    """Direct chats stream reasoning summaries whenever reasoning effort is enabled."""
    if task.parent_id is None and task.toolset == "direct_chat":
        return "none" if effort == "none" else "auto"
    return default


def resolve_turn_effort(
    task: tasks.Task,
    chat_options: ChatOptions | None,
    fallback: Callable[[], Effort],
) -> tuple[str | None, Effort]:
    """Return `(model_override, effort)` for a turn, honoring top-level session overrides."""
    model_override = chat_options.model_override if chat_options else None
    effort_override = chat_options.effort_override if chat_options else None
    effort = (
        effort_override if task.parent_id is None and effort_override is not None else fallback()
    )
    return model_override, effort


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
    context: TransportContext,
) -> OpenAITransport:
    """Create the transport serving `model` (GeminiTransport for Gemini, else OpenAITransport)."""
    override = context.model_override
    try:
        api = api_of(model)
    except ValueError:
        if override is None:
            raise
        api = None
    if api is GEMINI and override is None:
        return GeminiTransport(
            secret(GEMINI.key_name),
            model=model,
            profile=context.profile,
            database=context.database,
            clock=context.clock,
        )
    client = (client_from_config(model) if api is not None else None) or openai
    return OpenAITransport(
        client,
        model=model,
        profile=context.profile,
        database=context.database,
        clock=context.clock,
        model_override=override,
    )
