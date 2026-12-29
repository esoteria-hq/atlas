"""Atlas Code run helpers kept beside `agent.py` and `loop.py`: model and effort overrides,
advisor wiring, step-budget warning, clean limit closing, single empty/truncated retries,
automatic advisor loop-breaker escalation, and pre-compaction transcript archiving."""

import asyncio
import json
import logging
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

from atlas.config import ReasoningSummary, execution_policy
from atlas.files_computer import ENGINE_MACHINE_ID
from atlas.harness import code_advisor, guide_reminders, proactive_research, silence_reminders
from atlas.harness.budget import Budget, Closing
from atlas.harness.checkpoint_call import closing_kind
from atlas.harness.code_advisor import (
    LOOP_ADVISOR_ESCALATION_NOTE,
    AdvisorRuntime,
    CodeAdvisorCallable,
)
from atlas.harness.loop_guards import REFUSED_STEP
from atlas.harness.openai_transport import ModelReply, OpenAITransport
from atlas.model_settings import Effort
from atlas.store import code_checkpoints, code_sessions, tasks
from atlas.store.code_checkpoints import CodeTurnCheckpoint, NewCheckpoint
from atlas.store.sessions import Message, StoredMessage, ToolCall, active_history
from atlas.text_security import redact
from atlas.tools.registry import (
    AUDIO_TYPES,
    VIDEO_TYPES,
    CodeAdvisorReply,
    DeviceLine,
)
from atlas.tools.registry import (
    code_checkpoints as _code_checkpoints,
)

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

logger = logging.getLogger(__name__)

EMPTY_RESPONSE_NUDGE = (
    "Your last turn returned an empty response with no tool calls. Continue your work with "
    "tools, or summarize cleanly what was completed and any blockers."
)
TRUNCATED_RESPONSE_NUDGE = (
    "Your previous response was cut off by the output length limit before completing. Continue "
    "cleanly from where you stopped without repeating earlier text."
)
_TRANSCRIPTS_SUBDIR = Path(".atlas-code") / "transcripts"
_TREE_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_REMOTE_PARITY_TIMEOUT_S = 15.0


def _is_code_run(run: "RunContext") -> bool:
    """Whether `run` is an Atlas Code session run."""
    return run.tool_context.run.kind.name == "code"


def _clean_model_override(session: code_sessions.CodeSession | None) -> str | None:
    if session is None or not session.model_override:
        return None
    cleaned = session.model_override.strip()
    return cleaned or None


def _parent_model_override(
    connection: sqlite3.Connection, session_id: str, parent_id: str | None
) -> str | None:
    ancestor_id = parent_id
    if ancestor_id is None:
        current = tasks.current(connection, session_id)
        ancestor_id = current.parent_id if current is not None else None
    while ancestor_id is not None:
        ancestor = tasks.find(connection, ancestor_id)
        if ancestor is None:
            return None
        if override := _clean_model_override(code_sessions.get(connection, ancestor.session_id)):
            return override
        ancestor_id = ancestor.parent_id
    return None


def model_override_for(
    connection: sqlite3.Connection,
    session_id: str,
    kind: str | None,
    fallback: str,
    *,
    parent_id: str | None = None,
) -> str:
    """Resolve `code_sessions.model_override` for a Code session or its non-media subagents."""
    if kind in VIDEO_TYPES or kind in AUDIO_TYPES:
        return fallback
    if override := _clean_model_override(code_sessions.get(connection, session_id)):
        return override
    if kind is not None and (
        inherited := _parent_model_override(connection, session_id, parent_id)
    ):
        return inherited
    return fallback


def effort_override_for(
    connection: sqlite3.Connection, session_id: str, kind: str | None, fallback: Effort
) -> Effort:
    """Resolve `code_sessions.effort_override` on top-level turns, else `fallback`."""
    if kind is not None:
        return fallback
    session = code_sessions.get(connection, session_id)
    return session.effort_override if session is not None and session.effort_override else fallback


def _checkpoint_label(instruction: str) -> str:
    for line in instruction.splitlines():
        cleaned = line.strip()
        if cleaned:
            return cleaned[:120]
    return ""


def starts_a_turn(task: tasks.Task) -> bool:
    """Whether `task` is a top-level turn that has not taken a step yet."""
    return task.parent_id is None and task.subagent_type is None and task.iterations == 0


async def capture_local_turn_checkpoint(
    connection: sqlite3.Connection, task: tasks.Task
) -> CodeTurnCheckpoint | None:
    """Snapshot a local non-plan Atlas Code workspace before a fresh top-level turn. Git runs in a
    thread, so the engine keeps answering; the turn must await this before it changes a file."""
    if not starts_a_turn(task):
        return None
    session = code_sessions.get(connection, task.session_id)
    if (
        session is None
        or session.device_id not in (None, ENGINE_MACHINE_ID)
        or session.approval_mode == "plan"
        or not session.workspace_root
    ):
        return None
    try:
        tree_sha = await asyncio.to_thread(
            _code_checkpoints.snapshot_workspace, session.workspace_root
        )
        if tree_sha is None:
            return None
        turn_index = code_checkpoints.next_turn_index(connection, task.session_id)
        return code_checkpoints.record(
            connection,
            task.session_id,
            NewCheckpoint(
                turn_index=turn_index,
                tree_sha=tree_sha,
                label=_checkpoint_label(task.instruction),
            ),
            now=task.updated_at,
        )
    except Exception:
        logger.warning("code turn checkpoint failed session=%s", task.session_id, exc_info=True)
        return None


async def capture_remote_turn_checkpoint(
    connection: sqlite3.Connection,
    devices: DeviceLine | None,
    task: tasks.Task,
) -> CodeTurnCheckpoint | None:
    """Snapshot a remote non-plan Atlas Code workspace before a fresh top-level turn."""
    if devices is None or not starts_a_turn(task):
        return None
    session = code_sessions.get(connection, task.session_id)
    if (
        session is None
        or session.device_id is None
        or session.device_id == ENGINE_MACHINE_ID
        or session.approval_mode == "plan"
        or not session.workspace_root
    ):
        return None
    try:
        answered = await devices.ask(
            "mac_commands",
            "code.checkpoint_snapshot",
            {"workspace": session.workspace_root},
            within_s=_REMOTE_PARITY_TIMEOUT_S,
            device_id=session.device_id,
        )
        result = getattr(answered, "result", answered)
        raw_sha = (
            cast(Mapping[str, object], result).get("tree_sha")
            if isinstance(result, Mapping)
            else None
        )
        if not isinstance(raw_sha, str) or not _TREE_SHA_RE.fullmatch(raw_sha.strip()):
            return None
        turn_index = code_checkpoints.next_turn_index(connection, task.session_id)
        return code_checkpoints.record(
            connection,
            task.session_id,
            NewCheckpoint(
                turn_index=turn_index,
                tree_sha=raw_sha.strip(),
                label=_checkpoint_label(task.instruction),
            ),
            now=task.updated_at,
        )
    except Exception:  # noqa: BLE001 - a remote checkpoint failure never blocks the turn
        logger.warning("remote code turn checkpoint failed session=%s", task.session_id)
        return None


def turn_settings(
    connection: sqlite3.Connection, task: tasks.Task, default_summary: ReasoningSummary
) -> tuple[ReasoningSummary, int | None]:
    """Return `(reasoning_summary, max_iterations)` for `task`."""
    session = code_sessions.get(connection, task.session_id)
    summary: ReasoningSummary = (
        "auto" if task.toolset == "code" or session is not None else default_summary
    )
    return summary, session.step_budget if session is not None else None


class _ModelTransportLookup(Protocol):
    def __call__(self, model: str, *, model_override: str | None = None) -> OpenAITransport: ...


def _advisor_transport(lookup: _ModelTransportLookup) -> Callable[[str], OpenAITransport]:
    """Resolve advisor transports across both `config/models.yaml` APIs and user-key/subscription
    model overrides."""

    def _resolve(model: str) -> OpenAITransport:
        try:
            return lookup(model)
        except ValueError:
            return lookup(model, model_override=model)

    return _resolve


def build_advisor(
    connection: sqlite3.Connection,
    lookup: _ModelTransportLookup,
    fallback: OpenAITransport,
    clock: Callable[[], datetime],
    *,
    devices: DeviceLine | None = None,
) -> AdvisorRuntime:
    """Build the session `AdvisorRuntime` with transport lookup and optional remote device line."""
    return AdvisorRuntime(connection, _advisor_transport(lookup), fallback, clock, devices=devices)


def advisor_for_task(runtime: AdvisorRuntime, task: tasks.Task) -> CodeAdvisorCallable | None:
    """Bind `CodeAdvisor` for Atlas Code sessions; None for other runs."""
    if task.toolset != "code" and code_sessions.get(runtime.connection, task.session_id) is None:
        return None
    return code_advisor.advisor_port(runtime, task.session_id)


def closing_for_grace(run: "RunContext", *, budget_grace: bool, timed_out: bool) -> Closing:
    """Select the closing call kind when a run enters its grace turn."""
    if _is_code_run(run) and budget_grace:
        return "code_limit"
    if budget_grace or timed_out:
        return closing_kind(run.connection, run.tool_context.run_state.task)
    return "searched"


def budget_for_run(run: "RunContext") -> Budget:
    """Build the iteration `Budget` for `run`, honoring `run.max_iterations` when set."""
    task = run.tool_context.run_state.task
    limit = run.max_iterations if run.max_iterations is not None else execution_policy().iterations
    return Budget(
        max_iterations=proactive_research.budget_iterations_for(task, limit),
        spent=task.iterations if task else 0,
    )


def apply_step_reminders(
    run: "RunContext",
    budget: Budget,
    offered: frozenset[str],
    *,
    warned: bool,
    had_tool_calls: bool,
) -> bool:
    """Update post-step guide, silence, and Atlas Code step-budget reminders on `run`."""
    run.guide_reminders = guide_reminders.after_step(run.connection, run.tool_context, offered)
    if run.speaks:
        run.reminder = silence_reminders.after_step(
            run.connection, run.session_id, delegates="Task" in offered
        )
        return warned
    return _warn_step_budget(run, budget, warned=warned, had_tool_calls=had_tool_calls)


def _warn_step_budget(
    run: "RunContext", budget: Budget, *, warned: bool, had_tool_calls: bool
) -> bool:
    """Inject the step-budget countdown warning once on `code` runs entering the last 10 steps."""
    if not warned and had_tool_calls and _is_code_run(run) and (warning := budget.code_warning()):
        run.reminder = warning
        return True
    return warned


def retry_empty_response(run: "RunContext", reply: ModelReply, *, skip: bool) -> bool:
    """Queue a single corrective nudge when a `code` turn returns empty text and no tool calls."""
    if skip or not _is_code_run(run) or reply.tool_calls or reply.text.strip():
        return False
    run.empty_retry = EMPTY_RESPONSE_NUDGE
    return True


def retry_truncated_response(run: "RunContext", reply: ModelReply, *, skip: bool) -> bool:
    """Queue a single continuation nudge when a `code` turn stops at the output length limit."""
    if skip or not _is_code_run(run) or not reply.truncated or reply.tool_calls:
        return False
    run.empty_retry = TRUNCATED_RESPONSE_NUDGE
    return True


async def maybe_escalate_to_advisor(
    run: "RunContext",
    *,
    tripped_tool: str,
    reason: str,
    already_escalated: bool,
) -> bool:
    """Automatically consult `CodeAdvisor` once when a loop guardrail trips on a Code session."""
    if already_escalated or not _is_code_run(run) or tripped_tool == "CodeAdvisor":
        return False
    advisor = run.tool_context.services.ask_advisor
    if advisor is None:
        return False
    session = code_sessions.get(run.connection, run.session_id)
    if session is None or not session.advisor_model:
        return False
    question = (
        f"I keep repeating {tripped_tool} without progress ({reason}). "
        "What should I do differently to finish this task?"
    )
    try:
        advice_result = await advisor(
            question,
            context_note=f"Loop-breaker diagnosis: {reason}",
            phase="working",
        )
    except Exception:
        logger.warning("automatic code advisor escalation failed", exc_info=True)
        return False
    advice = (
        advice_result.guidance
        if isinstance(advice_result, CodeAdvisorReply)
        else str(advice_result)
    )
    cleaned = advice.strip()
    if not cleaned:
        return False
    diagnosis = f"[Automatic CodeAdvisor loop-breaker diagnosis]\n{cleaned}"
    run.reminder = f"{run.reminder}\n\n{diagnosis}" if run.reminder else diagnosis
    return True


async def maybe_escalate_round(
    run: "RunContext", reply: ModelReply, *, already_escalated: bool
) -> bool:
    """Inspect a finished tool round for loop-guard trips and escalate once to `CodeAdvisor`."""
    if already_escalated or not reply.tool_calls or not _is_code_run(run):
        return already_escalated
    tripped = _detect_loop_trip(run, reply)
    if tripped is None:
        return False
    tool_name, reason = tripped
    return await maybe_escalate_to_advisor(
        run,
        tripped_tool=tool_name,
        reason=reason,
        already_escalated=False,
    )


def detect_call_loop_trip(run: "RunContext", call: ToolCall) -> str | None:
    """Detect a loop-guard refusal or warning on one finished tool call (for subscription runs)."""
    for stored in reversed(active_history(run.connection, run.session_id)):
        if stored.message.role == "tool" and stored.message.tool_call_id == call.call_id:
            if reason := _trip_reason(stored.message):
                return reason
            break
    verdict = run.guard.policy_tracker.last_verdict
    if verdict.action != "continue" and verdict.reminder:
        return verdict.reminder
    return None


def _detect_loop_trip(run: "RunContext", reply: ModelReply) -> tuple[str, str] | None:
    call_ids = {call.call_id for call in reply.tool_calls}
    for stored in reversed(active_history(run.connection, run.session_id)):
        if stored.message.role != "tool" or stored.message.tool_call_id not in call_ids:
            continue
        if reason := _trip_reason(stored.message):
            return stored.message.tool_name or "tool", reason
    verdict = run.guard.policy_tracker.last_verdict
    if verdict.action != "continue" and verdict.reminder:
        return reply.tool_calls[-1].name, verdict.reminder
    return None


def _trip_reason(message: Message) -> str:
    text = message.api_content if message.api_content is not None else message.content
    if message.display_metadata.summary == REFUSED_STEP:
        return _json_field(text, "error") or "repeated tool call refused by loop guard"
    if note := _json_field(text, "atlas_note"):
        return _clean_guard_note(note)
    marker = "[Atlas note: "
    if marker in text:
        tail = text.rsplit(marker, 1)[-1].removesuffix("]").strip()
        return _clean_guard_note(tail)
    if LOOP_ADVISOR_ESCALATION_NOTE in text:
        return "repeated no-progress tool calls"
    return ""


def _json_field(text: str, key: str) -> str:
    try:
        parsed = json.loads(text)
    except ValueError:
        return ""
    if isinstance(parsed, dict):
        value = cast(dict[str, object], parsed).get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _clean_guard_note(note: str) -> str:
    cleaned = note.replace(LOOP_ADVISOR_ESCALATION_NOTE, "").strip()
    return cleaned or "repeated no-progress tool calls"


def _write_segment_file(root: Path, messages: Sequence[StoredMessage]) -> str | None:
    if not root.is_dir():
        return None
    transcripts_dir = root / _TRANSCRIPTS_SUBDIR
    if not transcripts_dir.resolve().is_relative_to(root):
        return None
    transcripts_dir.mkdir(parents=True, exist_ok=True)
    path = _next_segment_path(transcripts_dir, root)
    if path is None:
        return None
    lines = [json.dumps(_archive_record(stored), ensure_ascii=False) for stored in messages]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path.relative_to(root).as_posix()


def archive_compacted_segment(
    connection: sqlite3.Connection,
    session_id: str,
    messages: Sequence[StoredMessage],
) -> str | None:
    """Write dropped messages as sequential UTF-8 JSONL inside a local Code workspace."""
    session = code_sessions.get(connection, session_id) if messages else None
    if (
        session is None
        or session.device_id not in (None, ENGINE_MACHINE_ID)
        or not session.workspace_root
    ):
        return None
    try:
        return _write_segment_file(Path(session.workspace_root).resolve(), messages)
    except OSError:
        logger.warning("pre-compaction transcript archive failed session=%s", session_id)
        return None


def is_remote_code_session(connection: sqlite3.Connection, session_id: str) -> bool:
    """Whether `session_id` is an Atlas Code session bound to a remote device workspace."""
    session = code_sessions.get(connection, session_id)
    return (
        session is not None
        and session.device_id is not None
        and session.device_id != ENGINE_MACHINE_ID
        and bool(session.workspace_root)
    )


async def archive_compacted_segment_async(
    connection: sqlite3.Connection,
    session_id: str,
    messages: Sequence[StoredMessage],
    *,
    devices: DeviceLine | None = None,
) -> str | None:
    """Write dropped messages as sequential UTF-8 JSONL in a local or remote Code workspace."""
    session = code_sessions.get(connection, session_id) if messages else None
    if session is None or not session.workspace_root:
        return None
    if session.device_id is None or session.device_id == ENGINE_MACHINE_ID:
        return archive_compacted_segment(connection, session_id, messages)
    if devices is None:
        return None
    lines = [json.dumps(_archive_record(stored), ensure_ascii=False) for stored in messages]
    try:
        answered = await devices.ask(
            "mac_commands",
            "code.archive_segment",
            {"workspace": session.workspace_root, "lines": lines},
            within_s=_REMOTE_PARITY_TIMEOUT_S,
            device_id=session.device_id,
            changes=True,
        )
        result = getattr(answered, "result", answered)
        raw_path = (
            cast(Mapping[str, object], result).get("path") if isinstance(result, Mapping) else None
        )
        return raw_path.strip() if isinstance(raw_path, str) and raw_path.strip() else None
    except Exception:  # noqa: BLE001 - a remote archive failure never blocks compaction
        logger.warning("remote pre-compaction transcript archive failed session=%s", session_id)
        return None


def _next_segment_path(transcripts_dir: Path, root: Path) -> Path | None:
    highest = 0
    for entry in transcripts_dir.iterdir():
        name = entry.name
        if not (name.startswith("segment-") and name.endswith(".jsonl")):
            continue
        stem = name.removeprefix("segment-").removesuffix(".jsonl")
        if stem.isdigit():
            highest = max(highest, int(stem))
    candidate = transcripts_dir / f"segment-{highest + 1:03d}.jsonl"
    if not candidate.resolve().is_relative_to(root):
        return None
    return candidate


def _archive_record(stored: StoredMessage) -> dict[str, object]:
    msg = stored.message
    content = msg.content if msg.api_content is None else msg.api_content
    record: dict[str, object] = {
        "id": stored.id,
        "role": msg.role,
        "content": redact(content),
    }
    if msg.tool_name:
        record["tool_name"] = msg.tool_name
    if msg.tool_call_id:
        record["tool_call_id"] = msg.tool_call_id
    if msg.tool_calls:
        record["tool_calls"] = [
            {"call_id": call.call_id, "name": call.name, "arguments": redact(call.arguments)}
            for call in msg.tool_calls
        ]
    return record
