"""Remote-parity Atlas Code device methods over WS /device: turn checkpoints, live git diff
snapshots for CodeAdvisor, pre-compaction transcript archiving, and isolated task worktrees."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.registry_types import MethodContract


class CodeCheckpointSnapshotParams(BaseModel):
    """Snapshot a remote workspace working tree into a git tree object via a temporary index."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]


class CodeCheckpointSnapshotResult(BaseModel):
    """40-char git tree SHA of the snapshotted workspace, or null outside a git repository."""

    model_config = ConfigDict(extra="forbid")

    tree_sha: str | None = None


class CodeCheckpointRestoreParams(BaseModel):
    """Restore a remote workspace back to a previously snapshotted git tree SHA."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    tree_sha: Annotated[str, Field(min_length=40, max_length=40, pattern=r"^[0-9a-f]{40}$")]


class CodeCheckpointRestoreResult(BaseModel):
    """Summary of restoring a remote workspace to a checkpoint tree."""

    model_config = ConfigDict(extra="forbid")

    summary: str


class CodeDiffSnapshotParams(BaseModel):
    """Read current branch, short status, and unified diff (with untracked previews) for
    CodeAdvisor reviewer verification."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    max_diff_chars: Annotated[int, Field(ge=1000, le=200_000)] = 48_000


class CodeDiffSnapshotResult(BaseModel):
    """Read-only git status and diff snapshot for CodeAdvisor verification."""

    model_config = ConfigDict(extra="forbid")

    branch: str = ""
    status_short: str = ""
    diff: str = ""
    truncated: bool = False


class CodeArchiveSegmentParams(BaseModel):
    """Write pre-compaction JSONL transcript lines into `<workspace>/.atlas-code/transcripts/`."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    lines: list[str] = Field(default_factory=list[str])


class CodeArchiveSegmentResult(BaseModel):
    """Workspace-relative POSIX path of the written transcript segment, or null if skipped."""

    model_config = ConfigDict(extra="forbid")

    path: str | None = None


class CodeWorktreeCreateParams(BaseModel):
    """Create a sibling git worktree and branch from HEAD for an isolated Task subagent."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    description: Annotated[str, Field(min_length=1, max_length=240)]
    token: Annotated[str, Field(min_length=1, max_length=120)]


class CodeWorktreeCreateResult(BaseModel):
    """Metadata of a newly created isolated git worktree on a remote device."""

    model_config = ConfigDict(extra="forbid")

    parent_workspace: str
    worktree_path: str
    branch: str
    base_head: str


class CodeWorktreeFinalizeParams(BaseModel):
    """Clean up an unchanged isolated worktree, or keep and summarize a modified one."""

    model_config = ConfigDict(extra="forbid")

    parent_workspace: Annotated[str, Field(min_length=1)]
    worktree_path: Annotated[str, Field(min_length=1)]
    branch: Annotated[str, Field(min_length=1)]
    base_head: Annotated[str, Field(min_length=1)]


class CodeWorktreeFinalizeResult(BaseModel):
    """Finalization outcome of an isolated Task subagent worktree on a remote device."""

    model_config = ConfigDict(extra="forbid")

    worktree_path: str
    branch: str
    changed: bool
    cleaned: bool
    summary: str


type CodeExternalHarnessKind = Literal["claude_code", "codex", "pi", "acp"]
type CodeExternalApprovalMode = Literal["plan", "ask", "auto"]


class CodeExternalStartParams(BaseModel):
    """Start an external coding harness subprocess (`claude_code`, `codex`, `pi`, or ACP) inside
    a remote workspace."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    harness_id: Annotated[str, Field(min_length=1, max_length=64)]
    harness_name: Annotated[str, Field(min_length=1, max_length=120)]
    kind: CodeExternalHarnessKind
    command: Annotated[str, Field(min_length=1, max_length=200)]
    args: list[str] = Field(default_factory=list[str])
    prompt: str
    approval_mode: CodeExternalApprovalMode = "ask"
    model_override: str | None = None
    default_model: str | None = None
    external_session_id: str | None = None


class CodeExternalStartResult(BaseModel):
    """Handle for a running external coding harness turn on a remote device."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    running: bool


class CodeExternalPollParams(BaseModel):
    """Long-poll new stdout/stderr lines from a running remote external coding harness job."""

    model_config = ConfigDict(extra="forbid")

    job_id: Annotated[str, Field(min_length=1)]
    cursor: Annotated[int, Field(ge=0)] = 0
    seconds: Annotated[float, Field(ge=0.0, le=30.0)] = 15.0


class CodeExternalPollResult(BaseModel):
    """Batch of newly emitted protocol lines and liveness state for a remote external job."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    lines: list[str] = Field(default_factory=list[str])
    next_cursor: int = 0
    running: bool = False
    exit_code: int | None = None


class CodeExternalStdinParams(BaseModel):
    """Write JSON-RPC or RPC lines to a running remote external coding harness's stdin."""

    model_config = ConfigDict(extra="forbid")

    job_id: Annotated[str, Field(min_length=1)]
    lines: list[str] = Field(default_factory=list[str])
    close_stdin: bool = False


class CodeExternalStdinResult(BaseModel):
    """Confirmation of lines written to a remote external coding harness's stdin."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    written: int = 0
    running: bool = False


class CodeExternalStopParams(BaseModel):
    """Cancel and terminate a remote external coding harness job and its process group."""

    model_config = ConfigDict(extra="forbid")

    job_id: Annotated[str, Field(min_length=1)]
    cancel_lines: list[str] = Field(default_factory=list[str])


class CodeExternalStopResult(BaseModel):
    """Outcome of stopping a remote external coding harness job."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    stopped: bool
    exit_code: int | None = None


type CodeRemoteParityMethod = Literal[
    "code.checkpoint_snapshot",
    "code.checkpoint_restore",
    "code.diff_snapshot",
    "code.archive_segment",
    "code.worktree_create",
    "code.worktree_finalize",
    "code.external_start",
    "code.external_poll",
    "code.external_stdin",
    "code.external_stop",
]
type CodeRemoteParityParams = (
    CodeCheckpointSnapshotParams
    | CodeCheckpointRestoreParams
    | CodeDiffSnapshotParams
    | CodeArchiveSegmentParams
    | CodeWorktreeCreateParams
    | CodeWorktreeFinalizeParams
    | CodeExternalStartParams
    | CodeExternalPollParams
    | CodeExternalStdinParams
    | CodeExternalStopParams
)
type CodeRemoteParityResult = (
    CodeCheckpointSnapshotResult
    | CodeCheckpointRestoreResult
    | CodeDiffSnapshotResult
    | CodeArchiveSegmentResult
    | CodeWorktreeCreateResult
    | CodeWorktreeFinalizeResult
    | CodeExternalStartResult
    | CodeExternalPollResult
    | CodeExternalStdinResult
    | CodeExternalStopResult
)

CODE_REMOTE_PARITY_METHODS: tuple[MethodContract[Any, Any], ...] = (
    MethodContract(
        "code.checkpoint_snapshot",
        CodeCheckpointSnapshotParams,
        CodeCheckpointSnapshotResult,
        "Snapshot a workspace working tree into a temporary-index git tree SHA.",
    ),
    MethodContract(
        "code.checkpoint_restore",
        CodeCheckpointRestoreParams,
        CodeCheckpointRestoreResult,
        "Restore a workspace working tree back to a previously snapshotted git tree SHA.",
    ),
    MethodContract(
        "code.diff_snapshot",
        CodeDiffSnapshotParams,
        CodeDiffSnapshotResult,
        "Read git branch, short status, and unified diff snapshot for CodeAdvisor verification.",
    ),
    MethodContract(
        "code.archive_segment",
        CodeArchiveSegmentParams,
        CodeArchiveSegmentResult,
        "Archive pre-compaction transcript lines as JSONL under .atlas-code/transcripts/.",
    ),
    MethodContract(
        "code.worktree_create",
        CodeWorktreeCreateParams,
        CodeWorktreeCreateResult,
        "Create a sibling git worktree and branch for an isolated Atlas Code Task subagent.",
    ),
    MethodContract(
        "code.worktree_finalize",
        CodeWorktreeFinalizeParams,
        CodeWorktreeFinalizeResult,
        "Finalize an isolated Task subagent worktree: clean if unchanged, summarize if modified.",
    ),
    MethodContract(
        "code.external_start",
        CodeExternalStartParams,
        CodeExternalStartResult,
        "Start an external coding harness subprocess inside a remote workspace.",
    ),
    MethodContract(
        "code.external_poll",
        CodeExternalPollParams,
        CodeExternalPollResult,
        "Long-poll new protocol lines and liveness state from a remote external harness job.",
    ),
    MethodContract(
        "code.external_stdin",
        CodeExternalStdinParams,
        CodeExternalStdinResult,
        "Write JSON-RPC or RPC lines to a running remote external harness process.",
    ),
    MethodContract(
        "code.external_stop",
        CodeExternalStopParams,
        CodeExternalStopResult,
        "Cancel and terminate a remote external coding harness process group.",
    ),
)
