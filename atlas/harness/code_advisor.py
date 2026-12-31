"""Read-only Writer/Reviewer advisor service and loop-breaker escalation for Atlas Code.

Forwards full prefix-stable conversation context, workspace repository instructions, and the live
working-tree `git diff` to a read-only critic model (explicitly pinned or auto-resolved via
cross-family Fusion Pairing) at configurable reasoning effort (default `max`)."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol, cast

from atlas.config import Effort
from atlas.files_computer import ENGINE_MACHINE_ID
from atlas.harness import claude_subscription, codex_subscription, subscription_waterfall
from atlas.harness.code_advisor_pairing import (
    ResolvedFusionAdvisor,
    effective_writer_model,
    resolve_advisor_target,
)
from atlas.harness.model_errors import PlanLimitHit, YourKeyNeeded
from atlas.harness.openai_transport import ModelError, ModelReply, ModelRequest, OpenAITransport
from atlas.store import code_sessions
from atlas.store.code_sessions import DEFAULT_ADVISOR_EFFORT, CodeSession
from atlas.store.model_keys import SubscriptionName
from atlas.store.sessions import Message, StoredMessage, active_history
from atlas.store.usage import record_usage
from atlas.text_security import redact
from atlas.tools.registry import (
    CodeAdvisorPhase,
    CodeAdvisorReply,
    DeviceLine,
)
from atlas.tools.registry import (
    code_checkpoints as _code_checkpoints,
)

logger = logging.getLogger(__name__)

ADVISOR_ANSWER_TOKENS = 4_096
MAX_TRANSCRIPT_CHARS = 240_000
MAX_MESSAGE_CHARS = 16_000
MAX_TOOL_ARGS_CHARS = 4_000
MAX_TOOL_RESULT_CHARS = 12_000
MAX_DIFF_CHARS = 48_000
MAX_INSTRUCTION_BYTES = 12_000
_REMOTE_ADVISOR_TIMEOUT_S = 15.0
_INSTRUCTION_CANDIDATES: tuple[str, ...] = ("AGENTS.md", "CLAUDE.md", ".claude/CLAUDE.md")

LOOP_ADVISOR_ESCALATION_NOTE = (
    "Repeated no-progress calls were detected. Pause and call `CodeAdvisor` with "
    "`phase='working'`, the current blocker, error output, and what you already tried so the "
    "reviewer can suggest a new path before you retry."
)

ADVISOR_INSTRUCTIONS = (
    "You are the senior engineering critic advising Atlas Code on an active coding session.\n"
    "You are read-only and have no tools. You receive the session transcript, workspace "
    "instructions, and the live working-tree git diff.\n"
    "Respond cleanly for the requested checkpoint:\n"
    "- `plan`: critique the proposed architecture, identify edge cases, invariants, and the "
    "minimal file changes plus exact verification commands needed before edits begin.\n"
    "- `working`: diagnose the root cause of blockers or failing tests, break ties when observed "
    "evidence conflicts with earlier assumptions, and specify the next concrete action.\n"
    "- `verify`: audit the live git diff against every user requirement and test result; call "
    "out bugs, regressions, missing edge cases, or unverified claims directly. Confirm ready "
    "only when the diff and checks genuinely satisfy the task.\n"
    "Keep your response tight and scannable (under ~200 words in short bullets): list only real "
    "bugs, edge cases, or concrete edits. If the diff and checks satisfy every requirement, reply "
    "with 'LGTM' in 1-2 sentences instead of restating the diff. Cite exact files, symbols, and "
    "diff hunks; never fabricate file contents or test results."
)


class CodeAdvisorCallable(Protocol):
    """Structural match for `atlas.tools.tool_context.CodeAdvisorPort` without importing tools."""

    def __call__(
        self,
        question: str,
        *,
        context_note: str = "",
        phase: CodeAdvisorPhase | None = None,
    ) -> Awaitable[CodeAdvisorReply | str]: ...


@dataclass(frozen=True)
class AdvisorRuntime:
    """Runtime handles for read-only Atlas Code advisor calls."""

    connection: sqlite3.Connection
    transport_for: Callable[[str], OpenAITransport]
    fallback_transport: OpenAITransport
    clock: Callable[[], datetime]
    effort: Effort = DEFAULT_ADVISOR_EFFORT
    devices: DeviceLine | None = None


def _truncate(text: str, limit: int) -> str:
    cleaned = redact(text).strip()
    if len(cleaned) <= limit:
        return cleaned
    head = limit * 2 // 3
    tail = max(0, limit - head - 36)
    omitted = len(cleaned) - head - tail
    if tail == 0:
        marker = f"\n...[omitted {omitted:,} chars]..."
        if head + len(marker) > limit:
            return cleaned[: max(0, limit)]
        return f"{cleaned[:head]}{marker}"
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
    """Build a prefix-stable, high-capacity transcript preserving the opening goal and full work."""
    if not history:
        return "(no session history yet)"
    entries = [_format_message(stored.message) for stored in history]
    full = "\n\n".join(entries)
    if len(full) <= max_chars:
        return full
    first_user = next(
        (
            entry
            for stored, entry in zip(history, entries, strict=True)
            if stored.message.role == "user"
        ),
        entries[0],
    )
    opening = _truncate(first_user, max_chars // 6)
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


def _read_repo_instructions(workspace_root: str) -> str:
    try:
        root = Path(workspace_root).resolve()
    except OSError:
        return ""
    if not root.is_dir():
        return ""
    blocks: list[str] = []
    for rel_path in _INSTRUCTION_CANDIDATES:
        candidate = root / rel_path
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(root)
            if not resolved.is_file():
                continue
            raw = resolved.read_bytes()
        except (OSError, ValueError):
            continue
        text = redact(raw[:MAX_INSTRUCTION_BYTES].decode("utf-8", errors="replace")).strip()
        if not text:
            continue
        if len(raw) > MAX_INSTRUCTION_BYTES:
            text += "\n[truncated at 12 KiB]"
        blocks.append(f"### `{rel_path}`\n{text}")
    return "\n\n".join(blocks)


def _format_remote_instructions(raw: object) -> str:
    if not isinstance(raw, Mapping):
        return ""
    entries = {
        path: content
        for path, content in cast(Mapping[object, object], raw).items()
        if isinstance(path, str) and isinstance(content, str)
    }
    ordered = [
        (candidate, entries.pop(candidate))
        for candidate in _INSTRUCTION_CANDIDATES
        if candidate in entries
    ]
    ordered.extend((path, entries[path]) for path in sorted(entries))
    blocks: list[str] = []
    for rel_path, content in ordered:
        text = redact(content[:MAX_INSTRUCTION_BYTES]).strip()
        if not text:
            continue
        if len(content) > MAX_INSTRUCTION_BYTES:
            text += "\n[truncated at 12 KiB]"
        blocks.append(f"### `{rel_path}`\n{text}")
    return "\n\n".join(blocks)


def _diff_snapshot_from_remote(
    raw: Mapping[str, object] | None,
) -> _code_checkpoints.WorkspaceDiffSnapshot | None:
    if raw is None:
        return None
    branch = str(raw.get("branch") or "")
    status_short = str(raw.get("status_short") or "")
    diff = str(raw.get("diff") or "")
    truncated = bool(raw.get("truncated", False))
    if not (branch or status_short or diff):
        return None
    return _code_checkpoints.WorkspaceDiffSnapshot(
        branch=branch,
        status_short=status_short,
        diff=diff,
        truncated=truncated,
    )


async def _fetch_remote_workspace_state(
    devices: DeviceLine,
    code_session: CodeSession,
) -> tuple[str, _code_checkpoints.WorkspaceDiffSnapshot | None]:
    if code_session.device_id is None or code_session.device_id == ENGINE_MACHINE_ID:
        return "", None
    device_id = code_session.device_id
    workspace = code_session.workspace_root

    async def _ask_safe(method: str, params: dict[str, object]) -> Mapping[str, object] | None:
        try:
            answered = await devices.ask(
                "mac_commands",
                method,
                params,
                within_s=_REMOTE_ADVISOR_TIMEOUT_S,
                device_id=device_id,
            )
        except (TimeoutError, OSError, RuntimeError, ValueError):
            return None
        result = getattr(answered, "result", answered)
        return cast(Mapping[str, object], result) if isinstance(result, Mapping) else None

    diff_res, git_res = await asyncio.gather(
        _ask_safe(
            "code.diff_snapshot",
            {"workspace": workspace, "max_diff_chars": MAX_DIFF_CHARS},
        ),
        _ask_safe("code.git_context", {"workspace": workspace}),
    )
    instructions = _format_remote_instructions(
        git_res.get("instruction_files") if git_res else None
    )
    return instructions, _diff_snapshot_from_remote(diff_res)


def _format_live_diff(snapshot: _code_checkpoints.WorkspaceDiffSnapshot | None) -> str:
    if snapshot is None:
        return ""
    lines: list[str] = ["## Live workspace git state"]
    if snapshot.branch:
        lines.append(f"- Branch: `{snapshot.branch}`")
    if snapshot.status_short:
        lines.append(f"- Status:\n```text\n{redact(snapshot.status_short)}\n```")
    else:
        lines.append("- Status: clean working tree")
    if snapshot.diff:
        diff_body = redact(snapshot.diff)
        lines.append(f"- Unified diff:\n```diff\n{diff_body}\n```")
    return "\n".join(lines)


@dataclass(frozen=True)
class _AdvisorPromptParts:
    code_session: CodeSession | None
    repo_instructions: str
    transcript: str
    diff_block: str
    phase: CodeAdvisorPhase | None
    context_note: str
    question: str


def _build_request_messages(parts: _AdvisorPromptParts) -> list[Message]:
    """Arrange static workspace + growing transcript before the per-call diff/question so provider
    prompt caches reuse the earlier prefix across Planner -> Working -> Verifier calls."""
    code_session = parts.code_session
    prefix_sections: list[str] = []
    if code_session is not None:
        meta = [f"workspace_root={code_session.workspace_root}"]
        if code_session.repo:
            meta.append(f"repo={code_session.repo}")
        if code_session.branch:
            meta.append(f"branch={code_session.branch}")
        meta.append(f"approval_mode={code_session.approval_mode}")
        prefix_sections.append("## Workspace\n" + ", ".join(meta))
    if parts.repo_instructions:
        prefix_sections.append(f"## Repository instructions\n{parts.repo_instructions}")
    prefix_sections.append(f"## Session transcript\n{parts.transcript}")

    query_sections: list[str] = []
    if parts.phase is not None:
        query_sections.append(f"## Checkpoint phase\n`{parts.phase}`")
    if parts.diff_block:
        query_sections.append(parts.diff_block)
    if parts.context_note.strip():
        query_sections.append(f"## Additional context\n{redact(parts.context_note.strip())}")
    query_sections.append(f"## Question for reviewer\n{redact(parts.question.strip())}")

    return [
        Message("user", "\n\n".join(prefix_sections)),
        Message("assistant", "Understood. Send the current diff and review question."),
        Message("user", "\n\n".join(query_sections)),
    ]


def _subscription_for_advisor(
    connection: sqlite3.Connection,
    resolved: ResolvedFusionAdvisor,
) -> SubscriptionName | None:
    if resolved.source == "subscription:claude":
        return "claude"
    if resolved.source == "subscription:chatgpt":
        return "chatgpt"
    if not resolved.model:
        return None
    connected = subscription_waterfall.connected_subscriptions(connection)
    if resolved.family == "claude" and "claude" in connected:
        return "claude"
    if resolved.family == "openai" and "chatgpt" in connected:
        return "chatgpt"
    return None


async def _reply_via_subscription(
    runtime: AdvisorRuntime,
    subscription: SubscriptionName,
    request: ModelRequest,
    model_name: str,
) -> ModelReply | None:
    body = runtime.fallback_transport.responses_body(request)
    if subscription == "claude":
        return await claude_subscription.once(
            request, body, runtime.connection, model_override=model_name
        )
    return await codex_subscription.once(
        request, body, runtime.connection, model_override=model_name
    )


@dataclass(frozen=True)
class _ResolvedRoute:
    transport: OpenAITransport | None
    subscription: SubscriptionName | None
    load_error: str | None
    cross_family: bool
    target_model: str
    auto_selected: bool


def _resolve_route(
    runtime: AdvisorRuntime,
    session_id: str,
    code_session: CodeSession | None,
) -> _ResolvedRoute:
    harness = code_session.harness if code_session is not None else None
    writer_model = effective_writer_model(
        runtime.connection,
        code_session.model_override if code_session is not None else None,
        harness=harness,
    )
    configured = code_session.advisor_model if code_session is not None else None
    resolved = resolve_advisor_target(
        runtime.connection,
        configured,
        writer_model=writer_model,
        harness=harness,
    )
    if not resolved.model:
        return _ResolvedRoute(
            runtime.fallback_transport,
            None,
            None,
            cross_family=False,
            target_model="",
            auto_selected=False,
        )
    if (sub := _subscription_for_advisor(runtime.connection, resolved)) is not None:
        return _ResolvedRoute(
            None,
            sub,
            None,
            cross_family=resolved.cross_family,
            target_model=resolved.model,
            auto_selected=resolved.auto_selected,
        )
    try:
        return _ResolvedRoute(
            runtime.transport_for(resolved.model),
            None,
            None,
            cross_family=resolved.cross_family,
            target_model=resolved.model,
            auto_selected=resolved.auto_selected,
        )
    except (ValueError, KeyError) as error:
        if resolved.auto_selected:
            logger.warning(
                "auto fusion advisor model unavailable session=%s model=%s error=%s; falling back",
                session_id,
                resolved.model,
                error,
            )
            return _ResolvedRoute(
                runtime.fallback_transport,
                None,
                None,
                cross_family=False,
                target_model="",
                auto_selected=True,
            )
        logger.warning(
            "code advisor model unavailable session=%s model=%s error=%s",
            session_id,
            resolved.model,
            error,
        )
        return _ResolvedRoute(
            None,
            None,
            f"CodeAdvisor could not load advisor model {resolved.model!r}: {error}",
            cross_family=False,
            target_model=resolved.model,
            auto_selected=False,
        )


def _fallback_transport(runtime: AdvisorRuntime, route: _ResolvedRoute) -> OpenAITransport | None:
    try:
        return runtime.transport_for(route.target_model)
    except (ValueError, KeyError):
        return runtime.fallback_transport if route.auto_selected else None


async def _execute_advisor_call(
    runtime: AdvisorRuntime,
    session_id: str,
    route: _ResolvedRoute,
    request: ModelRequest,
) -> tuple[ModelReply | None, str | None]:
    if route.subscription is not None:
        sub_error: Exception | None = None
        try:
            reply = await _reply_via_subscription(
                runtime, route.subscription, request, route.target_model
            )
            if reply is not None:
                return reply, None
        except (ModelError, YourKeyNeeded, PlanLimitHit, ValueError) as exc:
            sub_error = exc
            logger.warning(
                "code advisor subscription call failed session=%s sub=%s error=%s",
                session_id,
                route.subscription,
                exc,
            )
        fallback = _fallback_transport(runtime, route)
        if fallback is None:
            detail = f": {sub_error}" if sub_error is not None else "."
            return None, f"CodeAdvisor is currently unavailable{detail}"
        try:
            return await fallback.reply(request), None
        except (ModelError, ValueError) as api_error:
            return None, f"CodeAdvisor is currently unavailable: {api_error}"
    assert route.transport is not None
    try:
        return await route.transport.reply(request), None
    except (ModelError, ValueError) as error:
        logger.warning("code advisor call failed session=%s error=%s", session_id, error)
        return None, f"CodeAdvisor is currently unavailable: {error}"


async def ask_code_advisor(
    runtime: AdvisorRuntime,
    session_id: str,
    question: str,
    *,
    context_note: str = "",
    phase: CodeAdvisorPhase | None = None,
) -> CodeAdvisorReply:
    """Consult the configured reviewer model in read-only mode (no tools) on `session_id`."""
    code_session = code_sessions.get(runtime.connection, session_id)
    effort: Effort = (
        code_session.advisor_effort
        if code_session is not None and code_session.advisor_effort is not None
        else runtime.effort
    )
    route = _resolve_route(runtime, session_id, code_session)
    if route.transport is None and route.subscription is None:
        return CodeAdvisorReply(
            guidance=route.load_error or "CodeAdvisor could not load the reviewer model.",
            model=route.target_model,
            effort=effort,
            phase=phase,
            cross_family=route.cross_family,
        )

    history = active_history(runtime.connection, session_id)
    transcript = _build_transcript_digest(history)
    repo_instructions = ""
    diff_snapshot: _code_checkpoints.WorkspaceDiffSnapshot | None = None
    if code_session is not None and code_session.workspace_root:
        if code_session.device_id is None or code_session.device_id == ENGINE_MACHINE_ID:
            repo_instructions, diff_snapshot = await asyncio.gather(
                asyncio.to_thread(_read_repo_instructions, code_session.workspace_root),
                asyncio.to_thread(
                    _code_checkpoints.workspace_diff_snapshot,
                    code_session.workspace_root,
                    max_diff_chars=MAX_DIFF_CHARS,
                ),
            )
        elif runtime.devices is not None:
            repo_instructions, diff_snapshot = await _fetch_remote_workspace_state(
                runtime.devices, code_session
            )

    messages = _build_request_messages(
        _AdvisorPromptParts(
            code_session=code_session,
            repo_instructions=repo_instructions,
            transcript=transcript,
            diff_block=_format_live_diff(diff_snapshot),
            phase=phase,
            context_note=context_note,
            question=question,
        )
    )
    request = ModelRequest(
        ADVISOR_INSTRUCTIONS,
        messages,
        effort,
        ADVISOR_ANSWER_TOKENS,
        tools=(),
        cache_scope=f"code_advisor:{session_id}",
        runs_own=False,
        calls_allowed=False,
    )
    reply, call_error = await _execute_advisor_call(runtime, session_id, route, request)
    if reply is None:
        return CodeAdvisorReply(
            guidance=call_error or "CodeAdvisor is currently unavailable.",
            model=route.target_model,
            effort=effort,
            phase=phase,
            cross_family=route.cross_family,
        )

    record_usage(
        runtime.connection,
        session_id,
        task="coding_job",
        model=reply.model,
        usage=reply.usage,
        call_id=reply.call_id,
        now=runtime.clock().timestamp(),
    )
    text = reply.text.strip() or "CodeAdvisor returned no guidance."
    return CodeAdvisorReply(
        guidance=text,
        model=reply.model or route.target_model,
        effort=effort,
        phase=phase,
        cross_family=route.cross_family,
    )


def advisor_port(runtime: AdvisorRuntime, session_id: str) -> CodeAdvisorCallable:
    """Bind `ask_code_advisor` to a session for `ServiceContext.ask_advisor`."""

    async def _ask(
        question: str,
        *,
        context_note: str = "",
        phase: CodeAdvisorPhase | None = None,
    ) -> CodeAdvisorReply:
        return await ask_code_advisor(
            runtime, session_id, question, context_note=context_note, phase=phase
        )

    return _ask
