"""Read-only Writer/Reviewer advisor service and loop-breaker escalation for Atlas Code."""

import logging
import sqlite3
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from atlas.config import Effort
from atlas.harness.openai_transport import ModelError, ModelRequest, OpenAITransport
from atlas.store import code_sessions
from atlas.store.sessions import Message, StoredMessage, active_history
from atlas.store.usage import record_usage
from atlas.text_security import redact

logger = logging.getLogger(__name__)

ADVISOR_ANSWER_TOKENS = 4_096
MAX_TRANSCRIPT_CHARS = 32_000
MAX_MESSAGE_CHARS = 2_400
MAX_TOOL_ARGS_CHARS = 600
MAX_TOOL_RESULT_CHARS = 1_600

LOOP_ADVISOR_ESCALATION_NOTE = (
    "Repeated no-progress calls were detected. Pause and call `CodeAdvisor` with the current "
    "blocker, error output, and what you already tried so the reviewer can suggest a new path "
    "before you retry."
)

ADVISOR_INSTRUCTIONS = (
    "You are the senior engineering reviewer advising Atlas Code on an active coding session.\n"
    "You are read-only and have no tools. Give direct, high-signal, concrete guidance based "
    "strictly on the session digest and question provided.\n"
    "Focus on:\n"
    "1. Root causes, subtle bugs, and missed edge cases.\n"
    "2. Clean, minimal architecture that fits the existing codebase.\n"
    "3. Concrete verification steps and failure modes to test.\n"
    "Be concise and actionable. Never fabricate file contents or test results that do not "
    "appear in the digest."
)


class CodeAdvisorCallable(Protocol):
    """Structural match for `atlas.tools.tool_context.CodeAdvisorPort` without importing tools."""

    def __call__(self, question: str, *, context_note: str = "") -> Awaitable[str]: ...


@dataclass(frozen=True)
class AdvisorRuntime:
    """Runtime handles for read-only Atlas Code advisor calls."""

    connection: sqlite3.Connection
    transport_for: Callable[[str], OpenAITransport]
    fallback_transport: OpenAITransport
    clock: Callable[[], datetime]
    effort: Effort = "high"


def _truncate(text: str, limit: int) -> str:
    cleaned = redact(text).strip()
    if len(cleaned) <= limit:
        return cleaned
    head = limit * 2 // 3
    tail = max(0, limit - head - 32)
    omitted = len(cleaned) - head - tail
    return f"{cleaned[:head]}\n...[omitted {omitted:,} chars]...\n{cleaned[-tail:]}"


def _format_message(message: Message) -> str:
    content = message.content if message.api_content is None else message.api_content
    if message.role == "user":
        return f"[USER]: {_truncate(content, MAX_MESSAGE_CHARS)}"
    if message.role == "assistant":
        parts: list[str] = []
        if content.strip():
            parts.append(f"[ASSISTANT]: {_truncate(content, MAX_MESSAGE_CHARS)}")
        if message.tool_calls:
            calls = "\n".join(
                f"  - {call.name}({_truncate(call.arguments, MAX_TOOL_ARGS_CHARS)})"
                for call in message.tool_calls
            )
            parts.append(f"[TOOL CALLS]:\n{calls}")
        return "\n".join(parts) if parts else "[ASSISTANT]: (empty)"
    status = "ok" if message.display_metadata.ok is not False else "error"
    tool_label = message.tool_name or message.tool_call_id or "tool"
    return f"[TOOL {tool_label} ({status})]: {_truncate(content, MAX_TOOL_RESULT_CHARS)}"


def _build_transcript_digest(
    history: Sequence[StoredMessage], *, max_chars: int = MAX_TRANSCRIPT_CHARS
) -> str:
    """Build a compact, bounded transcript digest preserving initial goal and recent steps."""
    if not history:
        return "(no session history yet)"
    entries = [_format_message(stored.message) for stored in history]
    full = "\n\n".join(entries)
    if len(full) <= max_chars:
        return full
    # Keep the opening user goal plus as many of the most recent turns as fit the budget.
    first_user = next(
        (
            entry
            for stored, entry in zip(history, entries, strict=True)
            if stored.message.role == "user"
        ),
        entries[0],
    )
    opening = _truncate(first_user, max_chars // 4)
    marker = "\n\n...[earlier turns omitted]...\n\n"
    remaining = max_chars - len(opening) - len(marker)
    recent: list[str] = []
    used = 0
    for entry in reversed(entries):
        if entry == first_user and len(entries) == 1:
            continue
        cost = len(entry) + (2 if recent else 0)
        if used + cost > remaining:
            if not recent and remaining > 100:
                recent.append(_truncate(entry, remaining))
            break
        recent.append(entry)
        used += cost
    recent.reverse()
    if not recent:
        return _truncate(full, max_chars)
    return f"{opening}{marker}" + "\n\n".join(recent)


async def ask_code_advisor(
    runtime: AdvisorRuntime,
    session_id: str,
    question: str,
    *,
    context_note: str = "",
) -> str:
    """Consult the configured reviewer model in read-only mode (no tools) on `session_id`."""
    code_session = code_sessions.get(runtime.connection, session_id)
    transport = runtime.fallback_transport
    if code_session is not None and code_session.advisor_model:
        try:
            transport = runtime.transport_for(code_session.advisor_model)
        except (ValueError, KeyError) as error:
            logger.warning(
                "code advisor model unavailable session=%s model=%s error=%s",
                session_id,
                code_session.advisor_model,
                error,
            )
            return (
                f"CodeAdvisor could not load advisor model {code_session.advisor_model!r}: {error}"
            )

    history = active_history(runtime.connection, session_id)
    digest = _build_transcript_digest(history)
    sections: list[str] = []
    if code_session is not None:
        meta = [f"workspace_root={code_session.workspace_root}"]
        if code_session.repo:
            meta.append(f"repo={code_session.repo}")
        if code_session.branch:
            meta.append(f"branch={code_session.branch}")
        meta.append(f"approval_mode={code_session.approval_mode}")
        sections.append("## Workspace\n" + ", ".join(meta))
    sections.append(f"## Session digest\n{digest}")
    if context_note.strip():
        sections.append(f"## Additional context\n{redact(context_note.strip())}")
    sections.append(f"## Question for reviewer\n{redact(question.strip())}")

    request = ModelRequest(
        ADVISOR_INSTRUCTIONS,
        [Message("user", "\n\n".join(sections))],
        runtime.effort,
        ADVISOR_ANSWER_TOKENS,
        tools=(),
        cache_scope=f"code_advisor:{session_id}",
        runs_own=False,
        calls_allowed=False,
    )
    try:
        reply = await transport.reply(request)
    except (ModelError, ValueError) as error:
        logger.warning("code advisor call failed session=%s error=%s", session_id, error)
        return f"CodeAdvisor is currently unavailable: {error}"

    record_usage(
        runtime.connection,
        session_id,
        task="coding_job",
        model=reply.model,
        usage=reply.usage,
        call_id=reply.call_id,
        now=runtime.clock().timestamp(),
    )
    text = reply.text.strip()
    return text or "CodeAdvisor returned no guidance."


def advisor_port(runtime: AdvisorRuntime, session_id: str) -> CodeAdvisorCallable:
    """Bind `ask_code_advisor` to a session for `ServiceContext.ask_advisor`."""

    async def _ask(question: str, *, context_note: str = "") -> str:
        return await ask_code_advisor(runtime, session_id, question, context_note=context_note)

    return _ask
