"""Teammate tools: `CreateTeammate`, `UpdateTeammateProfile`, `SendToTeammate`, `AtlasCode`,
and `TeammateOutcome`."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from atlas.tools.registry import (
    Effects,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)

CREATE_TEAMMATE = "CreateTeammate"
UPDATE_TEAMMATE_PROFILE = "UpdateTeammateProfile"
SEND_TO_TEAMMATE = "SendToTeammate"
ATLAS_CODE = "AtlasCode"
TEAMMATE_OUTCOME = "TeammateOutcome"
TEAMMATE_TOOLS = (
    CREATE_TEAMMATE,
    UPDATE_TEAMMATE_PROFILE,
    SEND_TO_TEAMMATE,
    ATLAS_CODE,
    TEAMMATE_OUTCOME,
)

# A mark is a figure of ink dots, never a colour; the ids are the ones teammates were first stored
# with (desktop/src/renderer/app/teammates/teammate-marks.ts).
MARK = (
    "The Teammate's mark, a figure of ink dots: graphite (Seed), cobalt (Bloom), sky (Halo), "
    "teal (Triad), emerald (Clover), amber (Comet), orange (Crown), crimson (Diamond), "
    "orchid (Moon) or violet (Orbit). Marks have no colour, so say so when asked for one."
)


class StarterRoutineParam(BaseModel):
    """A starter routine created paused and owned by the new Teammate."""

    name: str = Field(min_length=1, max_length=80, description="Short name for the routine.")
    instruction: str = Field(
        min_length=1,
        max_length=6000,
        description="Plain-language instructions for what the routine does each run.",
    )
    schedule: str | None = Field(
        default=None,
        description="Optional 5-field cron or @hourly/@daily/@weekly schedule in local time.",
    )


class CreateTeammateParams(BaseModel):
    name: str = Field(min_length=1, max_length=80, description="Unique display name.")
    label: str = Field(default="", max_length=80, description="Short role badge (e.g. Research).")
    description: str = Field(
        default="",
        max_length=8000,
        description="Standing role instructions injected into every turn of this Teammate.",
    )
    avatar_color: str = Field(default="ink", max_length=32, description=MARK)
    avatar_shape: str = Field(default="circle", max_length=32, description="Avatar shape token.")
    starter_memories: list[str] = Field(
        default_factory=list[str],
        max_length=50,
        description="Initial profile facts stored in this Teammate's private memory.",
    )
    starter_routines: list[StarterRoutineParam] = Field(
        default_factory=list[StarterRoutineParam],
        max_length=20,
        description="Initial routines created paused (enabled=false) and owned by this Teammate.",
    )
    kickstart: bool = Field(
        default=False,
        description=(
            "When true, start an onboarding greeting turn in the new Teammate's chat right away; "
            "leave false by default so teammate-created Teammates stay silent until opened."
        ),
    )


class UpdateTeammateProfileParams(BaseModel):
    teammate_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        description=(
            "Optional target Teammate id (Primary teammate only; omit to edit your own profile)."
        ),
    )
    target_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description=(
            "Optional target Teammate name, case-insensitive "
            "(Primary teammate only; omit to edit your own profile)."
        ),
    )
    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description="New unique display name for the Teammate.",
    )
    label: str | None = Field(
        default=None,
        max_length=80,
        description="Short role badge shown under the Teammate's name.",
    )
    description: str | None = Field(
        default=None,
        max_length=8000,
        description="Standing role instructions injected into every turn of this Teammate.",
    )
    avatar_color: str | None = Field(
        default=None,
        min_length=1,
        max_length=32,
        description=MARK,
    )
    avatar_shape: str | None = Field(
        default=None,
        min_length=1,
        max_length=32,
        description="Avatar shape token for the Teammate.",
    )
    hidden: bool | None = Field(
        default=None,
        description=(
            "Hide or show the target Teammate in the sidebar "
            "(Primary teammate only; Primary itself cannot be hidden)."
        ),
    )


class SendToTeammateParams(BaseModel):
    teammate_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        description="Target Teammate id from your Team roster (use teammate_id or name).",
    )
    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description="Target Teammate name from your Team roster (case-insensitive).",
    )
    message: str = Field(
        min_length=1,
        max_length=12000,
        description="The request, update, or reply to hand off to the target Teammate.",
    )
    title: str | None = Field(
        default=None,
        max_length=120,
        description="Optional short title summarizing this handoff.",
    )


class AtlasCodeParams(BaseModel):
    action: Literal["repos", "launch", "reply", "list", "get", "stop"] = Field(
        description=(
            "repos (find repos), launch (start async session; wakes on end), "
            "reply (follow up), list, get (inspect status), or stop."
        ),
    )
    workspace_root: str | None = Field(
        default=None,
        min_length=1,
        description="Launch: project folder path.",
    )
    device_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Optional remote desktop device id.",
    )
    prompt: str | None = Field(
        default=None,
        min_length=1,
        max_length=24000,
        description="Launch/reply: outcome-first instructions and verification criteria.",
    )
    title: str | None = Field(
        default=None,
        max_length=120,
        description="Optional short Code bar title.",
    )
    code_session_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Reply/get/stop: Atlas Code session id.",
    )
    approval_mode: Literal["plan", "ask", "auto"] | None = Field(
        default=None,
        description="Launch: 'auto' (default), 'plan', or 'ask'.",
    )
    harness: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description="Launch: coding harness id (default 'atlas').",
    )
    model: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Optional model override.",
    )
    create_worktree: bool = Field(
        default=False,
        description="Launch: isolate work in a sibling `.atlas-worktrees` git worktree.",
    )
    worktree_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Launch: branch/worktree name (implies create_worktree=true).",
    )
    auto_create_pr: bool = Field(
        default=False,
        description="Launch: isolate in a worktree and open a draft PR when done.",
    )
    mode: Literal["queue", "steer", "interrupt"] = Field(
        default="queue",
        description="Reply: 'queue', 'steer' (mid-turn), or 'interrupt'.",
    )
    scope: Literal["mine", "all"] = Field(
        default="mine",
        description="List: 'mine' or 'all'.",
    )
    confirm: bool = Field(
        default=False,
        description="Required true to reply/stop another owner's session.",
    )
    limit: int = Field(
        default=20,
        ge=1,
        le=100,
        description="Max results for repos or list.",
    )


class OutcomeReadingInput(BaseModel):
    """One dated metric reading."""

    observed_at: str | float | None = Field(
        default=None, description="ISO date/datetime or epoch seconds (defaults to now)."
    )
    value: float = Field(description="Numeric metric reading.")
    note: str = Field(default="", max_length=300, description="Optional reading note.")


class OutcomeTaskInput(BaseModel):
    """One ROI-ordered work area for an Outcome."""

    title: str = Field(min_length=1, max_length=160, description="Short work area title.")
    expected_effect: str = Field(default="", max_length=240, description="Expected metric lift.")
    estimated_usd: float | None = Field(default=None, ge=0, description="Estimated USD cost.")
    status: Literal["todo", "working", "done"] = Field(default="todo", description="Task state.")


class TeammateOutcomeParams(BaseModel):
    action: Literal[
        "track_metric",
        "propose_plan",
        "record_readings",
        "edit_reading",
        "set_tasks",
        "get",
        "propose_complete",
        "stop",
        "set_info",
    ] = Field(description="Outcome lifecycle action.")
    title: str | None = Field(default=None, max_length=120, description="Short Outcome title.")
    goal: str | None = Field(default=None, max_length=1000, description="Measurable goal text.")
    metric_name: str | None = Field(default=None, max_length=120, description="Tracked KPI name.")
    unit: str | None = Field(default=None, max_length=40, description="Metric unit (%, ms, USD).")
    cadence: Literal["hourly", "daily", "weekly"] | None = Field(
        default=None, description="Measurement cadence."
    )
    direction: Literal["up", "down"] | None = Field(
        default=None, description="Goal direction: up or down."
    )
    baseline: float | None = Field(default=None, description="Starting baseline value.")
    target: float | None = Field(default=None, description="Target value to hit.")
    budget_period: Literal["none", "lifetime", "monthly"] | None = Field(
        default=None, description="Optional USD cap period."
    )
    budget_usd: float | None = Field(default=None, ge=0, description="Optional USD spend cap.")
    readings: list[OutcomeReadingInput] | None = Field(
        default=None, max_length=200, description="Readings to append or backfill."
    )
    reading_id: str | None = Field(default=None, max_length=128, description="Reading id to edit.")
    observed_at: str | float | None = Field(
        default=None, description="Reading timestamp (ISO or epoch) for edit_reading."
    )
    value: float | None = Field(default=None, description="Updated value for edit_reading.")
    delete: bool = Field(default=False, description="Soft-delete reading in edit_reading.")
    tasks: list[OutcomeTaskInput] | None = Field(
        default=None, max_length=50, description="ROI-ordered work areas."
    )
    info: str | None = Field(default=None, max_length=100, description="Tooltip note (<=100 ch).")
    note: str | None = Field(default=None, max_length=500, description="Card or reading note.")


async def _invoke(name: str, args: JsonObject, context: ToolContext) -> str:
    if context.decision.routine_control is None:
        return tool_error("Teammate tools are unavailable on this surface.")
    return await context.decision.routine_control(name, args, context)


async def create_teammate(args: JsonObject, context: ToolContext) -> str:
    return await _invoke(CREATE_TEAMMATE, args, context)


async def update_teammate_profile(args: JsonObject, context: ToolContext) -> str:
    return await _invoke(UPDATE_TEAMMATE_PROFILE, args, context)


async def send_to_teammate(args: JsonObject, context: ToolContext) -> str:
    return await _invoke(SEND_TO_TEAMMATE, args, context)


async def atlas_code(args: JsonObject, context: ToolContext) -> str:
    return await _invoke(ATLAS_CODE, args, context)


async def teammate_outcome(args: JsonObject, context: ToolContext) -> str:
    return await _invoke(TEAMMATE_OUTCOME, args, context)


register(
    CREATE_TEAMMATE,
    schema_from_model(
        "Create a new persistent specialist Teammate with its own dedicated chat session, "
        "optional starter profile memories, and optional paused starter routines. "
        "Not for one-off background work or quick tasks (use Task instead). "
        "Returns JSON with the created teammate's id, name, session_id, and counts. "
        "Announce the new Teammate to the user after creating it.",
        CreateTeammateParams,
    ),
    create_teammate,
    namespace="atlas",
    step=("add", "a Teammate"),
    effects=Effects(acts=True),
)

register(
    UPDATE_TEAMMATE_PROFILE,
    schema_from_model(
        "Update your own Teammate profile (name, role label, standing description, or avatar). "
        "The Primary teammate can also pass target_name or teammate_id to update another "
        "Teammate's profile or hide/show them in the sidebar (hidden). "
        "Not for saving user facts or preferences (use UpdateMemory instead). "
        "Returns JSON with the updated teammate profile; description changes take effect on the "
        "very next turn.",
        UpdateTeammateProfileParams,
    ),
    update_teammate_profile,
    namespace="atlas",
    step=("update", "a Teammate's profile"),
    effects=Effects(acts=True),
)

register(
    SEND_TO_TEAMMATE,
    schema_from_model(
        "Send an asynchronous handoff message to another persistent Teammate on your Team roster. "
        "Wakes the target Teammate on its own session to handle the request and reply back. "
        "Not for talking to the user (use SendToUser instead) or short parallel subtasks "
        "(use Task). "
        "Returns JSON confirming the handoff target and queued delivery. "
        "When replying to an inbound handoff from another Teammate, reply via SendToTeammate and "
        "stay silent to the user unless user approval or input is needed.",
        SendToTeammateParams,
    ),
    send_to_teammate,
    namespace="atlas",
    step=("send", "a handoff to a Teammate"),
    effects=Effects(acts=True),
)

register(
    ATLAS_CODE,
    schema_from_model(
        "Delegate repository coding to Atlas Code asynchronously in the Code bar; wakes you "
        "automatically on completion (never poll get). Not for non-coding tasks (use Task). "
        "Give an outcome-first brief, not line-by-line edits. "
        "Returns JSON with status, code_session_id, task_id, and workspace details.",
        AtlasCodeParams,
    ),
    atlas_code,
    namespace="atlas",
    step=("work", "with Atlas Code"),
    effects=Effects(acts=True),
)

register(
    TEAMMATE_OUTCOME,
    schema_from_model(
        "Manage this Teammate's measurable Outcome: propose a metric, record/backfill readings, "
        "propose an ROI plan and optional USD budget cap, update tasks, or propose completion or "
        "stop. Not for one-off tasks or general schedules (use Task or UpdateRoutine). "
        "Returns JSON with outcome state, metric, readings, spend, tasks, and any emitted card.",
        TeammateOutcomeParams,
    ),
    teammate_outcome,
    namespace="atlas",
    step=("update", "a Teammate Outcome"),
    effects=Effects(acts=True),
)
