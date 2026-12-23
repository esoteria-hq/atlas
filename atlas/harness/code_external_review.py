"""Optional post-turn read-only Fusion `CodeAdvisor` review over external harness diffs."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import cast

from atlas.files_computer import ENGINE_MACHINE_ID
from atlas.harness import code_advisor
from atlas.harness import code_external_drivers as drv
from atlas.harness import events as ev
from atlas.harness.code_external_remote import ExternalTurnDeps, TurnRecorder
from atlas.harness.code_program_json import JsonObject
from atlas.harness.code_step_detail import extract_code_detail
from atlas.harness.control import RunControl
from atlas.harness.events import RunEvent
from atlas.store import code_program_sessions, code_sessions, tasks
from atlas.store.code_sessions import CodeSession
from atlas.tools.registry import CodeAdvisorReply
from atlas.tools.registry import code_checkpoints as _code_checkpoints


@dataclass(frozen=True)
class AdvisorReviewTarget:
    """Inputs for running a post-turn read-only Fusion `CodeAdvisor` review."""

    connection: sqlite3.Connection
    session: CodeSession
    task: tasks.Task
    control: RunControl
    deps: ExternalTurnDeps
    harness_name: str
    now: Callable[[], float]


def _stop_signalled(control: RunControl) -> bool:
    return control.stop_requested or control.stopped.is_set()


async def _workspace_has_diff(session: CodeSession, deps: ExternalTurnDeps) -> bool:
    if not session.workspace_root:
        return False
    if session.device_id is None or session.device_id == ENGINE_MACHINE_ID:
        snap = await asyncio.to_thread(
            _code_checkpoints.workspace_diff_snapshot,
            session.workspace_root,
            max_diff_chars=code_advisor.MAX_DIFF_CHARS,
        )
        return snap is not None and bool(snap.diff.strip())
    if deps.devices is None:
        return False
    try:
        answered = await deps.devices.ask(
            "mac_commands",
            "code.diff_snapshot",
            {"workspace": session.workspace_root, "max_diff_chars": code_advisor.MAX_DIFF_CHARS},
            within_s=15.0,
            device_id=session.device_id,
        )
    except Exception:  # noqa: BLE001 - best-effort diff probe never blocks turn completion
        return False
    raw = getattr(answered, "result", answered)
    return isinstance(raw, Mapping) and bool(
        str(cast(Mapping[str, object], raw).get("diff") or "").strip()
    )


def _is_advisor_unavailable(guidance: str) -> bool:
    low = guidance.strip().lower()
    return not low or low.startswith(
        ("codeadvisor could not", "codeadvisor is currently unavailable")
    )


def _unavailable_event(call_id: str, at: float) -> RunEvent:
    return ev.ToolComplete(call_id, "CodeAdvisor", ok=False, summary="Reviewer unavailable", at=at)


def _unpack_reply(raw_reply: CodeAdvisorReply | str) -> tuple[str, str, str, bool]:
    if isinstance(raw_reply, CodeAdvisorReply):
        return raw_reply.guidance.strip(), raw_reply.model, raw_reply.effort, raw_reply.cross_family
    return str(raw_reply).strip(), "", "", False


async def run_external_advisor_review(target: AdvisorReviewTarget) -> tuple[list[RunEvent], str]:
    """Run an optional read-only Fusion `CodeAdvisor` verify pass over external workspace diffs."""
    current = code_sessions.get(target.connection, target.session.session_id) or target.session
    cfg = (current.advisor_model or "").strip()
    if (
        not cfg
        or cfg.lower() == "off"
        or target.deps.ask_advisor is None
        or _stop_signalled(target.control)
        or not await _workspace_has_diff(current, target.deps)
        or _stop_signalled(target.control)
    ):
        return [], ""
    question = (
        f"Review the working-tree diff produced by {target.harness_name}"
        " against the user's request."
    )
    call_id = f"ext-advisor-{target.task.id[:8]}"
    args: JsonObject = {"phase": "verify", "question": question}
    out: list[RunEvent] = [ev.ToolStart(call_id, "CodeAdvisor", args, at=target.now())]
    try:
        raw_reply = await target.deps.ask_advisor(
            question, context_note=f"External harness: {target.harness_name}", phase="verify"
        )
    except Exception:  # noqa: BLE001 - reviewer failure must not fail a completed external turn
        out.append(_unavailable_event(call_id, target.now()))
        return out, ""
    guidance, model, effort, cross = _unpack_reply(raw_reply)
    if _is_advisor_unavailable(guidance):
        out.append(_unavailable_event(call_id, target.now()))
        return out, ""
    stored = json.dumps(
        {
            "guidance": guidance,
            "model": model,
            "effort": effort,
            "phase": "verify",
            "cross_family": cross,
        },
        ensure_ascii=False,
    )
    detail, label = extract_code_detail("CodeAdvisor", stored), model or "Fusion"
    summary, done_at = f"Reviewed diff ({label})", target.now()
    review_text = f"\n\n**Reviewer ({label})**\n{guidance}"
    out.extend(
        [
            ev.ToolComplete(
                call_id, "CodeAdvisor", ok=True, summary=summary, at=done_at, detail=detail
            ),
            ev.MessageDelta(review_text),
        ]
    )
    rec = TurnRecorder()
    rec.add_tool_begin(drv.ToolBeginEvent(call_id, "CodeAdvisor", args))
    rec.add_tool_end(
        drv.ToolEndEvent(
            call_id, "CodeAdvisor", ok=True, summary=summary, detail=detail, stored_output=stored
        )
    )
    rec.add_text(review_text.lstrip("\n"))
    rec.persist(target.connection, target.task, now=done_at, interrupted=False)
    code_program_sessions.read_everything(
        target.connection, current.session_id, current.harness, now=done_at
    )
    return out, review_text
