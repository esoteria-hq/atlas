"""The `ReportEnvironmentProblem` tool: lets unattended runs record a secret-free environment or
tool failure in SQLite, `run_marks`, and structured logs without interrupting the run or showing a
card to the user."""

import json
import logging

from atlas.store import environment_problems, run_marks, runs
from atlas.store.environment_problems import CATEGORIES, ProblemReport
from atlas.tools.declarations import Effects, InARun
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error

logger = logging.getLogger(__name__)

SCHEMA: JsonObject = {
    "description": (
        "Record a broken tool, missing capability, expired setup, stale schema, or unavailable "
        "environment hit during an unattended run so developers and admins see it in traces and "
        "metrics. Not for asking the user to act or reconnect an app (PublishResultCard), and not "
        "for ordinary empty search results. Keep summaries free of secrets, tokens, and private "
        "content. Returns whether the problem was recorded, its id, whether it matched a recent "
        "report, and how many times it has been seen."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "category": {
                "type": "string",
                "enum": list(CATEGORIES),
                "description": (
                    "Required. The kind of problem: broken_tool, missing_capability, "
                    "auth_expired, stale_schema, environment_unavailable, or other."
                ),
            },
            "summary": {
                "type": "string",
                "minLength": 1,
                "maxLength": environment_problems.MAX_SUMMARY_CHARS,
                "description": (
                    "Required. One short secret-free sentence saying what broke and the error or "
                    "symptom observed."
                ),
            },
            "tool_name": {
                "type": "string",
                "maxLength": environment_problems.MAX_TOOL_NAME_CHARS,
                "description": (
                    "The name of the broken tool or integration, when a specific tool failed."
                ),
            },
        },
        "required": ["category", "summary"],
        "additionalProperties": False,
    },
}


def report_environment_problem(args: JsonObject, context: ToolContext) -> str:
    category = args.get("category")
    if not isinstance(category, str) or category not in CATEGORIES:
        choices = ", ".join(CATEGORIES)
        return tool_error(f"Pass a valid category: {choices}.")
    raw_summary = args.get("summary")
    if not isinstance(raw_summary, str) or not raw_summary.strip():
        return tool_error("Write a short secret-free summary of what broke.")
    raw_tool = args.get("tool_name")
    if raw_tool is not None and not isinstance(raw_tool, str):
        return tool_error("tool_name must be a string.")

    now = context.clock().timestamp()
    running = runs.current.get()
    run_id = running.id if running is not None else None
    task_id = context.task.id if context.task is not None else None
    toolset = context.run.toolset or (context.task.toolset if context.task is not None else "")

    recorded = environment_problems.record(
        context.database,
        ProblemReport(
            category=category,
            summary=raw_summary,
            tool_name=raw_tool or "",
            run_id=run_id,
            task_id=task_id,
            toolset=toolset,
        ),
        now=now,
    )
    if running is not None:
        subject = recorded.tool_name or "environment"
        comment = f"[{category}] {subject}: {recorded.summary}"[:240]
        run_marks.mark(
            context.database,
            running.id,
            run_marks.ENVIRONMENT_PROBLEM,
            1,
            now=now,
            comment=comment,
        )
    logger.warning(
        "Environment problem reported: id=%d category=%s tool=%s toolset=%s run_id=%s"
        " dedup=%s occurrences=%d summary=%s",
        recorded.id,
        category,
        recorded.tool_name or "-",
        toolset or "-",
        run_id or "-",
        recorded.deduplicated,
        recorded.occurrences,
        recorded.summary,
    )
    return json.dumps(
        {
            "recorded": True,
            "id": recorded.id,
            "deduplicated": recorded.deduplicated,
            "occurrences": recorded.occurrences,
            "message": "Recorded the environment problem for developers.",
        }
    )


register(
    "ReportEnvironmentProblem",
    SCHEMA,
    report_environment_problem,
    namespace="atlas",
    effects=Effects(),
    in_a_run=InARun(keeps_records=True),
    step=("record", "an environment problem"),
)
