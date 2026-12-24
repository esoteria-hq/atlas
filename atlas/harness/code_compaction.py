"""Deterministic coding-state snapshot builder for Atlas Code auto-compaction.

Preserves workspace metadata, active checklist items, modified/read files, shell/test outcomes,
and user corrections across one or more compactions without extra LLM calls."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol, cast

from atlas.harness import code_run
from atlas.harness.compression_text import SUMMARY_END_MARKER, SUMMARY_PREFIX
from atlas.store import code_sessions, task_todos, tasks
from atlas.store.sessions import Message, StoredMessage, model_task_context
from atlas.text_security import redact

MAX_SNAPSHOT_CHARS = 2_500
CODING_STATE_OPEN = "<coding_session_state>"
CODING_STATE_CLOSE = "</coding_session_state>"

_MAX_TODOS = 8
_MAX_MODIFIED = 20
_MAX_READ = 10
_MAX_SHELL = 6
_MAX_DECISIONS = 6
_MAX_LINE_CHARS = 160

_STATE_BLOCK_RE = re.compile(
    rf"{re.escape(CODING_STATE_OPEN)}.*?{re.escape(CODING_STATE_CLOSE)}",
    re.DOTALL,
)
_CORRECTION_RE = re.compile(
    r"\b(actually|instead|correction|don't|do not|never|always|prefer|avoid|stop|keep)\b",
    re.IGNORECASE,
)
_PRIOR_SECTIONS: dict[str, str] = {
    "Files modified:": "modified",
    "Shell/test outcomes:": "shell",
    "User decisions/corrections:": "decisions",
}

type ShellStatus = Literal["pass", "fail", "timeout", "running", "error", "recorded", "pending"]


@dataclass(frozen=True)
class ShellOutcome:
    """Compact record of one `CodeShell` command and its observed outcome."""

    command: str
    status: ShellStatus
    exit_code: int | None = None

    def format_line(self) -> str:
        label = _SHELL_LABELS[self.status]
        if self.status == "fail" and self.exit_code is not None:
            label = f"FAIL (exit {self.exit_code})"
        return f"- `{self.command}` -> {label}"


_SHELL_LABELS: dict[ShellStatus, str] = {
    "pass": "PASS (exit 0)",
    "fail": "FAIL",
    "timeout": "TIMEOUT",
    "running": "RUNNING",
    "error": "ERROR",
    "recorded": "recorded",
    "pending": "no recorded result",
}


@dataclass(frozen=True)
class CompactionContext:
    """Optional span metadata carried alongside a compaction call."""

    previous_summary: StoredMessage | None = None
    instruction: str = ""
    rep_directions: Sequence[str] = ()
    archived_path: str | None = None


@dataclass(frozen=True)
class _PriorState:
    modified: tuple[str, ...] = ()
    shell_lines: tuple[str, ...] = ()
    decisions: tuple[str, ...] = ()


@dataclass(frozen=True)
class CodingStateSnapshot:
    """Deterministic coding state extracted from a compacted Atlas Code span."""

    workspace_root: str
    branch: str
    approval_mode: str
    active_instruction: str
    todos: tuple[str, ...] = ()
    files_modified: tuple[str, ...] = ()
    files_read: tuple[str, ...] = ()
    shell_lines: tuple[str, ...] = ()
    user_decisions: tuple[str, ...] = ()


class _RevisionLike(Protocol):
    @property
    def instruction(self) -> str: ...

    @property
    def rep_directions(self) -> Sequence[str]: ...


class _PlanLike(Protocol):
    @property
    def previous_summary(self) -> StoredMessage | None: ...

    @property
    def compacted(self) -> Sequence[StoredMessage]: ...

    @property
    def revision(self) -> _RevisionLike | None: ...


def _is_code_session(connection: sqlite3.Connection, session_id: str) -> bool:
    """Whether `session_id` has an Atlas Code workspace binding."""
    return code_sessions.get(connection, session_id) is not None


def _one_line(text: str, limit: int = _MAX_LINE_CHARS) -> str:
    collapsed = " ".join(redact(text).split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: max(1, limit - 3)].rstrip() + "..."


def _parse_json_object(raw: str) -> dict[str, object]:
    try:
        parsed = json.loads(raw)
    except ValueError:
        return {}
    return cast(dict[str, object], parsed) if isinstance(parsed, dict) else {}


def _dedup_ordered(items: Sequence[str], *, limit: int) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for item in items:
        cleaned = item.strip()
        if cleaned and cleaned not in seen:
            seen[cleaned] = None
    return tuple(list(seen)[:limit])


def _dedup_recent(items: Sequence[str], *, limit: int) -> tuple[str, ...]:
    kept: list[str] = []
    seen: set[str] = set()
    for item in reversed(items):
        cleaned = item.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            kept.append(cleaned)
            if len(kept) >= limit:
                break
    kept.reverse()
    return tuple(kept)


def _extract_prior_state(previous_summary: StoredMessage | None) -> _PriorState:
    if previous_summary is None:
        return _PriorState()
    match = _STATE_BLOCK_RE.search(previous_summary.message.content)
    if match is None:
        return _PriorState()
    buckets: dict[str, list[str]] = {"modified": [], "shell": [], "decisions": []}
    section = ""
    for raw_line in match.group(0).splitlines():
        line = raw_line.strip()
        if line in _PRIOR_SECTIONS:
            section = _PRIOR_SECTIONS[line]
        elif line.endswith(":") or line in {CODING_STATE_OPEN, CODING_STATE_CLOSE}:
            section = ""
        elif section and line.startswith("- "):
            value = line[2:].strip()
            buckets[section].append(
                value.strip("`")
                if section == "modified"
                else (line if section == "shell" else value)
            )
    return _PriorState(
        tuple(buckets["modified"]),
        tuple(buckets["shell"]),
        tuple(buckets["decisions"]),
    )


def _active_todos(connection: sqlite3.Connection, session_id: str) -> tuple[str, ...]:
    task_id = model_task_context.get()
    if not task_id:
        current = tasks.current(connection, session_id)
        task_id = current.id if current is not None else None
    if not task_id:
        return ()
    page = task_todos.page(connection, task_id, limit=50)
    if not page.items:
        return ()
    order = {"in_progress": 0, "blocked": 1, "pending": 2}
    active = [item for item in page.items if item.status in order]
    active.sort(key=lambda item: order[item.status])
    lines = [f"[{item.status}] {_one_line(item.text, 110)}" for item in active[:_MAX_TODOS]]
    done = page.counts.get("completed", 0)
    if done and lines:
        lines.append(f"({done} completed)")
    return tuple(lines)


def _shell_outcome(command: str, result_msg: Message | None) -> ShellOutcome:
    if result_msg is None:
        return ShellOutcome(command, "pending")
    raw = result_msg.api_content if result_msg.api_content is not None else result_msg.content
    data = _parse_json_object(raw)
    if data.get("timed_out") is True:
        return ShellOutcome(command, "timeout")
    if data.get("running") is True:
        return ShellOutcome(command, "running")
    exit_code = data.get("exit_code")
    if isinstance(exit_code, int) and not isinstance(exit_code, bool):
        return ShellOutcome(command, "pass" if exit_code == 0 else "fail", exit_code)
    if data.get("error") or result_msg.display_metadata.ok is False:
        return ShellOutcome(command, "error")
    return ShellOutcome(command, "pass" if result_msg.display_metadata.ok is True else "recorded")


def _extract_tool_activity(
    compacted: Sequence[StoredMessage],
) -> tuple[list[str], list[str], list[str]]:
    results = {
        stored.message.tool_call_id: stored.message
        for stored in compacted
        if stored.message.role == "tool" and stored.message.tool_call_id
    }
    modified: list[str] = []
    read_paths: list[str] = []
    shell_lines: list[str] = []
    for stored in compacted:
        if stored.message.role != "assistant":
            continue
        for call in stored.message.tool_calls:
            args = _parse_json_object(call.arguments)
            if call.name in {"CodeEdit", "CodeWrite"} and isinstance(args.get("path"), str):
                modified.append(_one_line(str(args["path"]), 120))
            elif call.name == "CodeRead" and isinstance(args.get("path"), str):
                read_paths.append(_one_line(str(args["path"]), 120))
            elif call.name == "CodeShell" and isinstance(args.get("command"), str):
                cmd = _one_line(str(args["command"]), 90)
                if cmd:
                    shell_lines.append(_shell_outcome(cmd, results.get(call.call_id)).format_line())
    return modified, read_paths, shell_lines


def _extract_user_decisions(
    compacted: Sequence[StoredMessage],
    *,
    active_instruction: str,
    rep_directions: Sequence[str],
    prior: Sequence[str],
) -> tuple[str, ...]:
    decisions: list[str] = list(prior)
    norm_active = _one_line(active_instruction) if active_instruction else ""
    for direction in rep_directions:
        line = _one_line(direction)
        if line and line != norm_active:
            decisions.append(line)
    seen_user_turns = 0
    for stored in compacted:
        msg = stored.message
        meta = msg.display_metadata
        if msg.role != "user" or msg.summary or meta.hidden or meta.from_atlas:
            continue
        seen_user_turns += 1
        line = _one_line(msg.content)
        if not line or line == norm_active:
            continue
        is_steering = meta.interrupted or meta.out_of_band or seen_user_turns > 1
        if is_steering or _CORRECTION_RE.search(line):
            decisions.append(line)
    return _dedup_recent(decisions, limit=_MAX_DECISIONS)


def _render_snapshot(snapshot: CodingStateSnapshot) -> str:
    header_bits = [f"workspace={_one_line(snapshot.workspace_root, 120)}"]
    if snapshot.branch:
        header_bits.append(f"branch={_one_line(snapshot.branch, 60)}")
    header_bits.append(f"mode={snapshot.approval_mode}")
    lines = [CODING_STATE_OPEN, "Workspace: " + " | ".join(header_bits)]
    if snapshot.active_instruction:
        lines.append(f"Active task: {_one_line(snapshot.active_instruction)}")
    _append_section(lines, "Active todos:", snapshot.todos, bullet=True)
    _append_section(
        lines, "Files modified:", [f"`{p}`" for p in snapshot.files_modified], bullet=True
    )
    _append_section(lines, "User decisions/corrections:", snapshot.user_decisions, bullet=True)
    _append_section(lines, "Shell/test outcomes:", snapshot.shell_lines, bullet=False)
    _append_section(
        lines, "Recent files read:", [f"`{p}`" for p in snapshot.files_read], bullet=True
    )
    return _bound_block(lines)


def _append_section(lines: list[str], heading: str, items: Sequence[str], *, bullet: bool) -> None:
    if not items:
        return
    lines.append(heading)
    lines.extend(f"- {item}" if bullet else item for item in items)


def _bound_block(lines: Sequence[str]) -> str:
    closing = f"\n{CODING_STATE_CLOSE}"
    max_body = MAX_SNAPSHOT_CHARS - len(closing)
    kept: list[str] = []
    used = 0
    for raw in lines:
        line = redact(raw)
        extra = len(line) + (1 if kept else 0)
        if used + extra > max_body:
            break
        kept.append(line)
        used += extra
    while len(kept) > 2 and kept[-1].endswith(":"):
        kept.pop()
    return "\n".join(kept) + closing


def build_coding_state(
    connection: sqlite3.Connection,
    session_id: str,
    compacted: Sequence[StoredMessage],
    context: CompactionContext | None = None,
) -> str:
    """Build a bounded, secret-redacted `<coding_session_state>` block for an Atlas Code session."""
    session = code_sessions.get(connection, session_id)
    if session is None:
        return ""
    ctx = context or CompactionContext()
    active_instruction = ctx.instruction.strip()
    if not active_instruction:
        current = tasks.current(connection, session_id)
        active_instruction = current.instruction.strip() if current is not None else ""
    prior = _extract_prior_state(ctx.previous_summary)
    modified, read_paths, shells = _extract_tool_activity(compacted)
    snapshot = CodingStateSnapshot(
        workspace_root=session.workspace_root,
        branch=session.branch,
        approval_mode=session.approval_mode,
        active_instruction=active_instruction,
        todos=_active_todos(connection, session_id),
        files_modified=_dedup_ordered([*prior.modified, *modified], limit=_MAX_MODIFIED),
        files_read=_dedup_recent(read_paths, limit=_MAX_READ),
        shell_lines=_dedup_recent([*prior.shell_lines, *shells], limit=_MAX_SHELL),
        user_decisions=_extract_user_decisions(
            compacted,
            active_instruction=active_instruction,
            rep_directions=ctx.rep_directions,
            prior=prior.decisions,
        ),
    )
    return _render_snapshot(snapshot)


def prompt_context(
    connection: sqlite3.Connection,
    session_id: str,
    compacted: Sequence[StoredMessage],
    context: CompactionContext | None = None,
) -> str:
    """Return a summarizer context hint for Atlas Code sessions, or empty string otherwise."""
    state = build_coding_state(connection, session_id, compacted, context)
    if not state:
        return ""
    return (
        "DETERMINISTIC CODING STATE (Atlas attaches this footer automatically; keep your "
        f"checkpoint consistent with it):\n{state}\n\n"
    )


def _strip_coding_state(text: str) -> str:
    """Remove any embedded `<coding_session_state>` block so footers never duplicate."""
    return _STATE_BLOCK_RE.sub("", text).strip()


def _plan_context(plan: _PlanLike, *, archived_path: str | None = None) -> CompactionContext:
    rev = plan.revision
    return CompactionContext(
        previous_summary=plan.previous_summary,
        instruction=rev.instruction if rev else "",
        rep_directions=rev.rep_directions if rev else (),
        archived_path=archived_path,
    )


def coding_hint_for_plan(
    connection: sqlite3.Connection, session_id: str, plan: _PlanLike
) -> tuple[bool, str]:
    """Return `(is_code_session, prompt_hint)` for a compaction plan."""
    if not _is_code_session(connection, session_id):
        return False, ""
    return True, prompt_context(connection, session_id, plan.compacted, _plan_context(plan))


def finalize_code_summary_for_plan(
    connection: sqlite3.Connection,
    session_id: str,
    plan: _PlanLike,
    rendered: tuple[str, str],
    *,
    archived_path: str | None = None,
) -> tuple[str, str]:
    """Attach `<coding_session_state>` and pre-compaction transcript archive note for `plan`."""
    body, sent = rendered
    ctx = _plan_context(plan, archived_path=archived_path)
    updated = False
    if state := build_coding_state(connection, session_id, plan.compacted, ctx):
        body = f"{_strip_coding_state(body)}\n\n{state}"
        updated = True
    if archived := (
        ctx.archived_path
        or code_run.archive_compacted_segment(connection, session_id, plan.compacted)
    ):
        body += (
            f"\nFull pre-compaction transcript archived at {archived} "
            "(inspect with CodeRead if exact earlier output is needed)."
        )
        updated = True
    if updated:
        sent = f"{SUMMARY_PREFIX}\n{body}\n\n{SUMMARY_END_MARKER}"
    return body, sent
