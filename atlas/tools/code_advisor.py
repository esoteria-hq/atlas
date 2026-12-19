"""`CodeAdvisor`: read-only reviewer consultation tool for Atlas Code sessions."""

from __future__ import annotations

import json

from pydantic import BaseModel, Field

from atlas.tools.arguments import text
from atlas.tools.declarations import ONLY_READS, JsonObject, register
from atlas.tools.tool_context import ToolContext
from atlas.tools.tool_outcome import tool_error
from atlas.tools.typed_tools import schema_from_model


class CodeAdvisorParams(BaseModel):
    question: str = Field(
        description="Specific architecture, debugging, or verification question for the reviewer."
    )
    context_note: str | None = Field(
        default=None,
        description="Optional concise summary of relevant findings, diffs, or constraints.",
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
    guidance = await advisor(question, context_note=note)
    return json.dumps(
        {"guidance": guidance, "message": "Consulted the reviewer advisor."},
        ensure_ascii=False,
    )


register(
    "CodeAdvisor",
    schema_from_model(
        "Consult the session's read-only reviewer advisor model for planning, debugging when "
        "stuck, or final verification before finishing a high-stakes change. Not for reading "
        "files, editing code, or running commands (use `CodeRead`, `CodeEdit`, or `CodeShell` "
        "instead). Returns the reviewer's concise guidance text.",
        CodeAdvisorParams,
    ),
    code_advisor,
    namespace="atlas",
    step=("ask", "the reviewer advisor"),
    status="thinking",
    effects=ONLY_READS,
    from_others=False,
)
