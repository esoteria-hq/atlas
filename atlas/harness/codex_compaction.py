"""Codex-aware compaction caps, proactive shrinking before `turn/start` hits Codex's 1 MiB wire
input ceiling, and bounded overflow recovery when Codex refuses `turn/start` for length."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, cast

from atlas.harness import codex_wire, conversation_notes
from atlas.harness import subscription_turn_common as sub_common
from atlas.harness.async_compaction import compress, compress_due
from atlas.harness.claude_history import first_message
from atlas.harness.codex_app_server import CodexBroke
from atlas.harness.compression import CompressionPlan
from atlas.harness.corrections import sync_instruction_revision, take_corrections
from atlas.harness.events import Compacted, Compacting, MessageComplete, RunEvent
from atlas.harness.loop import refresh_turn_skills
from atlas.harness.openai_transport import ModelError, ModelRequest
from atlas.store import tasks
from atlas.store.sessions import JsonObject
from atlas.store.usage import Usage

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

logger = logging.getLogger(__name__)

# Codex app-server refuses `turn/start` above 1,048,576 serialized characters (1 MiB).
# Compact proactively well below that ceiling on both estimated tokens and serialized length.
CODEX_COMPACTION_CAP_TOKENS = 175_000
CODEX_MAX_INPUT_CHARS = 750_000
CODEX_CONTEXT_LIMIT_ERROR = (
    "This conversation reached the model's context limit, so Atlas stopped cleanly. "
    "Start a new chat, or ask about a smaller part of it."
)
_INPUT_LENGTH_MARKERS = (
    "exceeds the maximum length",
    "input_too_large",
    "context_length_exceeded",
    "input is too long",
    "prompt is too long",
)


def is_input_length_error(error: CodexBroke) -> bool:
    """True when `error` is Codex refusing `turn/start` because the input exceeds its length cap."""
    lower = str(error).lower()
    return any(marker in lower for marker in _INPUT_LENGTH_MARKERS)


def _first_message_chars(items: Sequence[JsonObject], opening: str) -> int:
    return len(
        json.dumps(codex_wire.turn_inputs(first_message(items, opening)), ensure_ascii=False)
    )


def _evict_warm(run: RunContext) -> None:
    if run.warm_chats is not None:
        run.warm_chats.evict(run.session_id)


def _oversized_summary_plan(
    run: RunContext,
    request: Callable[[], ModelRequest],
    *,
    token_cap: int,
    char_limit: int,
) -> CompressionPlan | None:
    opening = sub_common.codex_opening(run)

    def current_chars() -> tuple[ModelRequest, int]:
        req = request()
        items = cast(list[JsonObject], run.transport.responses_body(req)["input"])
        return req, _first_message_chars(items, opening)

    req, chars = current_chars()
    if chars <= char_limit:
        return None
    plan = run.compressor.plan(run.session_id, overflowed=True, request=req, cap=token_cap)
    if plan is None:
        return None
    if run.compressor.try_prune(run.session_id, replace(plan, trigger="threshold")):
        _evict_warm(run)
        req, chars = current_chars()
        if chars <= char_limit:
            return None
        return run.compressor.plan(run.session_id, overflowed=True, request=req, cap=token_cap)
    return plan


async def _compact_if_oversized(
    run: RunContext,
    request: Callable[[], ModelRequest],
    *,
    cap: int | None = None,
    max_chars: int | None = None,
) -> AsyncIterator[Compacting | Compacted]:
    plan = _oversized_summary_plan(
        run,
        request,
        token_cap=CODEX_COMPACTION_CAP_TOKENS if cap is None else cap,
        char_limit=CODEX_MAX_INPUT_CHARS if max_chars is None else max_chars,
    )
    if plan is None:
        return
    _evict_warm(run)
    try:
        async for event in compress(run, plan):
            yield event
    except ModelError as error:
        logger.warning(
            "codex char-cap compaction failed session=%s status=%s", run.session_id, error.status
        )


async def _compact_on_overflow(
    run: RunContext,
    request: Callable[[], ModelRequest],
    *,
    cap: int | None = None,
) -> AsyncIterator[Compacting | Compacted]:
    _evict_warm(run)
    token_cap = CODEX_COMPACTION_CAP_TOKENS if cap is None else cap
    plan = run.compressor.plan(run.session_id, overflowed=True, request=request(), cap=token_cap)
    if plan is None:
        return
    try:
        async for event in compress(run, plan):
            yield event
    except ModelError as error:
        logger.warning(
            "codex overflow compaction failed session=%s status=%s", run.session_id, error.status
        )


def overflow_failed(run: RunContext, total: Usage) -> MessageComplete:
    """Clean non-retryable failure when overflow compaction cannot shrink a Codex turn."""
    if task := run.tool_context.run_state.task:
        tasks.pause(run.connection, task, "context")
    return MessageComplete("error", "", CODEX_CONTEXT_LIMIT_ERROR, usage=total, reason="other")


async def recover_overflow(
    run: RunContext,
    request: Callable[[], ModelRequest],
    total: Usage,
) -> AsyncGenerator[RunEvent]:
    """Compact after a Codex `turn/start` length refusal; yields `Compacting`/`Compacted` when
    history shrank, or a terminal error `MessageComplete` when it cannot shrink further."""
    recovered = False
    async for event in _compact_on_overflow(run, request):
        recovered = recovered or isinstance(event, Compacted)
        yield event
    if not recovered:
        yield overflow_failed(run, total)


async def prepare_turn(
    run: RunContext,
    offered: frozenset[str],
    request: Callable[[], ModelRequest],
    *,
    check_oversized: bool = True,
) -> AsyncGenerator[RunEvent]:
    """Prepare the session for a Codex turn: enforce Codex's token cap, write turn notes, and
    compact if serialized `first_message` still exceeds Codex's safe char ceiling."""
    async for compacted in compress_due(run, cap=CODEX_COMPACTION_CAP_TOKENS):
        yield compacted
    for taken in await take_corrections(run, cut=None):
        yield taken
    await refresh_turn_skills(run, offered=offered)
    conversation_notes.write(run, grace=False)
    run.relevant_skills = ""
    sync_instruction_revision(run)
    if not check_oversized:
        return
    compacted_now = False
    async for event in _compact_if_oversized(run, request):
        compacted_now = compacted_now or isinstance(event, Compacted)
        yield event
    if compacted_now:
        await refresh_turn_skills(run, offered=offered)
        conversation_notes.write(run, grace=False)
        run.relevant_skills = ""
        sync_instruction_revision(run)
