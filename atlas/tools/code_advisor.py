"""`CodeAdvisor`: read-only reviewer consultation tool for Atlas Code sessions."""

from __future__ import annotations

import json
from typing import Literal, cast

from pydantic import BaseModel, Field

from atlas.tools.arguments import text
from atlas.tools.declarations import ONLY_READS, JsonObject, register
from atlas.tools.tool_context import CodeAdvisorPhase, CodeAdvisorReply, ToolContext
from atlas.tools.tool_outcome import tool_error
from atlas.tools.typed_tools import schema_from_model

_VALID_PHASES: frozenset[str] = frozenset({"plan", "working", "verify"})


class CodeAdvisorParams(BaseModel):
    question: str = Field(
        description="Specific architecture, debugging, or verification question for the reviewer."
    )
    phase: Literal["plan", "working", "verify"] | None = Field(
        default=None,
        description=(
            "Consultation checkpoint: 'plan' before non-trivial edits, 'working' when blocked "
            "or weighing tradeoffs, or 'verify' before finishing with diff and test evidence."
        ),
    )
    context_note: str | None = Field(
        default=None,
        description="Optional concise summary of relevant findings, test output, or constraints.",
    )


async def code_advisor(args: JsonObject, context: ToolContext) -> str:
    question = text(args, "question")
    if question is None:
        return tool_error("question is required.")
    advisor = context.services.ask_advisor
    if advisor is None:
        return tool_error(
            "CodeAdvisor is unavailable: no reviewer advisor is configured for this session.",
            code="advisor_unavailable",
        )
    note = text(args, "context_note") or ""
    raw_phase = text(args, "phase")
    phase: CodeAdvisorPhase | None = (
        cast(CodeAdvisorPhase, raw_phase) if raw_phase in _VALID_PHASES else None
    )
    result = await advisor(question, context_note=note, phase=phase)
    if isinstance(result, CodeAdvisorReply):
        payload: dict[str, object] = {
            "guidance": result.guidance,
            "message": "Consulted the reviewer advisor.",
        }
        if result.model:
            payload["model"] = result.model
        if result.effort:
            payload["effort"] = result.effort
        if result.phase:
            payload["phase"] = result.phase
        if result.cross_family:
            payload["cross_family"] = True
        return json.dumps(payload, ensure_ascii=False)
    return json.dumps(
        {"guidance": result, "message": "Consulted the reviewer advisor."},
        ensure_ascii=False,
    )


register(
    "CodeAdvisor",
    schema_from_model(
        "Consult the session's read-only reviewer advisor model for planning (`phase='plan'`), "
        "unblocking when stuck (`phase='working'`), or final verification (`phase='verify'`) "
        "before finishing a non-trivial change. Atlas automatically forwards the full session "
        "transcript and live workspace git diff to the reviewer. Returns reviewer guidance, "
        "model, effort, and checkpoint phase. Not for reading files, editing "
        "code, or running commands (use `CodeRead`, `CodeEdit`, or `CodeShell` instead).",
        CodeAdvisorParams,
    ),
    code_advisor,
    namespace="atlas",
    step=("ask", "the reviewer advisor"),
    status="thinking",
    effects=ONLY_READS,
    from_others=False,
)
