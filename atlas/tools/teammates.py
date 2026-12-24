"""Teammate tools: `CreateTeammate`, `UpdateTeammateProfile`, `SendToTeammate`, and `AtlasCode`."""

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
TEAMMATE_TOOLS = (CREATE_TEAMMATE, UPDATE_TEAMMATE_PROFILE, SEND_TO_TEAMMATE, ATLAS_CODE)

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
            "What to do: repos (discover local and recently used git repositories), "
            "launch (spawn a new Atlas Code session with your full instructions; wakes you "
            "automatically when finished), reply (send follow-up instructions to an existing "
            "Atlas Code session, keeping its workspace and context), list (list Atlas Code "
            "sessions), get (inspect current status, last summary, and git status without "
            "interrupting), or stop (cancel an active run)."
        ),
    )
    workspace_root: str | None = Field(
        default=None,
        min_length=1,
        description="Required for launch: path to the git repository or workspace folder.",
    )
    device_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description=(
            "Optional connected desktop device id when the workspace lives on another machine."
        ),
    )
    prompt: str | None = Field(
        default=None,
        min_length=1,
        max_length=24000,
        description=(
            "Required for launch and reply: self-contained, outcome-first coding instructions "
            "(goal, context, constraints, acceptance criteria, and how to verify)."
        ),
    )
    title: str | None = Field(
        default=None,
        max_length=120,
        description="Optional short title shown in the Code bar for a launched session.",
    )
    code_session_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Required for reply, get, and stop: the Atlas Code session id.",
    )
    approval_mode: Literal["plan", "ask", "auto"] | None = Field(
        default=None,
        description=(
            "Optional for launch: 'auto' (default for delegated coding so routine workspace edits "
            "run autonomously), 'plan' (read-only investigation), or 'ask' (prompt on mutations)."
        ),
    )
    harness: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description=(
            "Optional coding harness id for launch (defaults to 'atlas', Atlas's own harness)."
        ),
    )
    model: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Optional model override for launch, only when explicitly requested.",
    )
    create_worktree: bool = Field(
        default=False,
        description=(
            "Optional for launch: create an isolated sibling git worktree and branch under "
            "`.atlas-worktrees` so coding work stays isolated from the main checkout."
        ),
    )
    worktree_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Optional branch/worktree name for launch (implies create_worktree=true).",
    )
    auto_create_pr: bool = Field(
        default=False,
        description=(
            "Optional for launch: isolate work on a new branch/worktree and instruct Atlas Code "
            "to commit, push, and open a draft pull request when done."
        ),
    )
    mode: Literal["queue", "steer", "interrupt"] = Field(
        default="queue",
        description=(
            "For reply: 'queue' runs after the current turn, 'steer' injects mid-turn without "
            "losing in-flight work, and 'interrupt' stops the active turn and starts fresh."
        ),
    )
    scope: Literal["mine", "all"] = Field(
        default="mine",
        description="For list: 'mine' (default) shows your coding sessions; 'all' shows every one.",
    )
    confirm: bool = Field(
        default=False,
        description=(
            "Required true for reply or stop on an Atlas Code session you did not launch, "
            "only when the user explicitly asked you to act on that session."
        ),
    )
    limit: int = Field(
        default=20,
        ge=1,
        le=100,
        description="Maximum entries to return for repos or list.",
    )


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
        "Delegate repository coding work to Atlas's own coding harness (Atlas Code). "
        "Spawns a dedicated Atlas Code session that runs asynchronously in the Code bar while "
        "you stay free to keep talking to the user, and automatically wakes you with the final "
        "report when it finishes so you can follow up or inform the user. "
        "Not for quick non-coding questions, reading connected apps, or general subtasks "
        "(use Task instead). "
        "Hand off the problem and desired outcome, not line-by-line edits; never poll get. "
        "Returns JSON with status, code_session_id, task_id, workspace details, or session "
        "summaries.",
        AtlasCodeParams,
    ),
    atlas_code,
    namespace="atlas",
    step=("work", "with Atlas Code"),
    effects=Effects(acts=True),
)
