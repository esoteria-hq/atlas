"""Atlas Code workspace tool wire contracts over the device line (WS /device): repo-scoped
hashline reads and edits, writes, ripgrep search, file listing, sandboxed shell jobs, and git
workspace context."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.code_remote_ops import (
    CODE_REMOTE_PARITY_METHODS,
    CodeRemoteParityMethod,
    CodeRemoteParityParams,
    CodeRemoteParityResult,
)
from atlas.api.contracts.registry_types import MethodContract

type CodeApprovalMode = Literal["plan", "ask", "auto"]
type CodeEditOp = Literal["replace", "insert_after", "delete"]
type CodeEditStrategy = Literal["hashline", "exact"]
type CodeShellSafety = Literal["read_only", "mutating", "forbidden"]
type CodeDiagnosticSeverity = Literal["error", "warning"]


class CodeDiagnostic(BaseModel):
    """One fast post-edit syntax, lint, or type diagnostic reported after a file write or edit."""

    model_config = ConfigDict(extra="forbid")

    file: str
    line: int = 1
    column: int = 1
    severity: CodeDiagnosticSeverity = "error"
    message: str
    source: str = ""


# Maximum foreground or poll seconds for an Atlas Code shell command. Kept at 240s (4 minutes)
# so long-running builds/tests return before Anthropic's 5-minute prompt cache TTL expires,
# refreshing the KV prefix cache instead of suffering cold misses.
CODE_SHELL_MAX_SECONDS = 240
# Default lines returned by one code.read call.
CODE_READ_DEFAULT_LINES = 250


class CodeReadParams(BaseModel):
    """Read a workspace-relative or workspace-bound file with line numbers and hashline anchors."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    path: Annotated[str, Field(min_length=1)]
    start_line: Annotated[int, Field(ge=1)] = 1
    limit: Annotated[int, Field(ge=1, le=2000)] = CODE_READ_DEFAULT_LINES


class CodeReadResult(BaseModel):
    """One bounded slice of a workspace file, each line formatted as `<num>:<hash>|<text>`."""

    model_config = ConfigDict(extra="forbid")

    path: str
    content: str
    total_lines: int
    start_line: int
    end_line: int
    truncated: bool
    binary: bool = False
    spilled_path: str | None = None


class CodeHashlineEdit(BaseModel):
    """One anchored edit referencing `<line>:<2-char-hash>` tags emitted by `code.read`."""

    model_config = ConfigDict(extra="forbid")

    op: CodeEditOp
    start_ref: Annotated[str, Field(min_length=3, pattern=r"^\d+:[0-9a-zA-Z]{2}$")]
    end_ref: Annotated[str, Field(min_length=3, pattern=r"^\d+:[0-9a-zA-Z]{2}$")] | None = None
    content: str = ""


class CodeEditParams(BaseModel):
    """Apply either hashline-anchored edits or an exact-string replacement inside `workspace`."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    path: Annotated[str, Field(min_length=1)]
    edits: list[CodeHashlineEdit] = Field(default_factory=list[CodeHashlineEdit])
    old_string: str | None = None
    new_string: str | None = None
    replace_all: bool = False


class CodeEditResult(BaseModel):
    """Outcome of an atomic file edit with its unified diff and line counts."""

    model_config = ConfigDict(extra="forbid")

    path: str
    diff: str
    added: int
    removed: int
    strategy: CodeEditStrategy
    diagnostics: list[CodeDiagnostic] = Field(default_factory=list[CodeDiagnostic])
    updated_lines: str | None = None


class CodeWriteParams(BaseModel):
    """Create or overwrite a file inside `workspace`, creating missing parent directories."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    path: Annotated[str, Field(min_length=1)]
    content: str


class CodeWriteResult(BaseModel):
    """Outcome of a file write with its unified diff and whether the file was newly created."""

    model_config = ConfigDict(extra="forbid")

    path: str
    diff: str
    added: int
    removed: int
    created: bool
    diagnostics: list[CodeDiagnostic] = Field(default_factory=list[CodeDiagnostic])


class CodeGrepParams(BaseModel):
    """Search workspace files with ripgrep (`rg`), spilling oversized output to disk."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    pattern: Annotated[str, Field(min_length=1)]
    path: str | None = None
    glob: str | None = None
    fixed_strings: bool = False
    case_sensitive: bool = True
    max_matches: Annotated[int, Field(ge=1, le=500)] = 100


class CodeGrepMatch(BaseModel):
    """One ripgrep match inside the workspace."""

    model_config = ConfigDict(extra="forbid")

    path: str
    line: int
    hash: str
    text: str


class CodeGrepResult(BaseModel):
    """Matches found in the workspace, with `spilled_path` when full output was written to disk."""

    model_config = ConfigDict(extra="forbid")

    matches: list[CodeGrepMatch]
    total_matches: int
    truncated: bool
    spilled_path: str | None = None


class CodeGlobParams(BaseModel):
    """List workspace files matching an optional glob via `rg --files`, newest first."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    pattern: str | None = None
    path: str | None = None
    limit: Annotated[int, Field(ge=1, le=1000)] = 200


class CodeGlobResult(BaseModel):
    """Workspace-relative file paths matching a glob request."""

    model_config = ConfigDict(extra="forbid")

    files: list[str]
    total_files: int
    truncated: bool


class CodeShellParams(BaseModel):
    """Run a shell command inside `workspace`, sandboxed by default via Seatbelt or bwrap."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    command: Annotated[str, Field(min_length=1)]
    seconds: Annotated[int, Field(ge=0, le=CODE_SHELL_MAX_SECONDS)] = 120
    background: bool = False
    unsandboxed: bool = False
    cwd: str | None = None


class CodeShellResult(BaseModel):
    """Output and lifecycle state of a workspace shell command or background job."""

    model_config = ConfigDict(extra="forbid")

    job_id: str | None = None
    running: bool = False
    exit_code: int | None = None
    output: str
    timed_out: bool = False
    truncated: bool = False
    sandboxed: bool = True
    spilled_path: str | None = None


class CodeShellCheckParams(BaseModel):
    """Poll or wait on a running Atlas Code background shell job."""

    model_config = ConfigDict(extra="forbid")

    job_id: Annotated[str, Field(min_length=1)]
    seconds: Annotated[int, Field(ge=0, le=CODE_SHELL_MAX_SECONDS)] = 30
    pattern: str | None = None


class CodeShellStopParams(BaseModel):
    """Terminate an Atlas Code background shell job and its process group."""

    model_config = ConfigDict(extra="forbid")

    job_id: Annotated[str, Field(min_length=1)]


class CodeShellStopResult(BaseModel):
    """Confirmation that a background shell job was stopped."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    stopped: bool
    output: str = ""
    exit_code: int | None = None
    truncated: bool = False
    spilled_path: str | None = None


class CodeGitContextParams(BaseModel):
    """Inspect workspace git metadata and repo instruction files (`AGENTS.md`, `CLAUDE.md`)."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]


class CodeGitContextResult(BaseModel):
    """Workspace root, git state, and discovered instruction file contents for Atlas Code."""

    model_config = ConfigDict(extra="forbid")

    root: str
    branch: str | None = None
    head: str | None = None
    dirty: bool = False
    status_summary: str = ""
    instruction_files: dict[str, str] = Field(default_factory=dict[str, str])


type CodeGitActionKind = Literal[
    "stage",
    "unstage",
    "revert",
    "revert_hunk",
    "commit",
    "create_branch",
    "checkout",
    "worktree_create",
    "worktree_remove",
    "merge_worktree",
    "push",
    "create_pr",
]
type CodeGitFileStatus = Literal["M", "A", "D", "R", "C", "U", "T", "??"]


class CodeGitStatusParams(BaseModel):
    """Inspect detailed git status (branch, ahead/behind, changed files) for a workspace."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]


class CodeGitFileEntry(BaseModel):
    """One modified, staged, or untracked file in a workspace git repository."""

    model_config = ConfigDict(extra="forbid")

    path: str
    status: CodeGitFileStatus
    staged: bool = False
    unstaged: bool = False
    untracked: bool = False
    added: int = 0
    removed: int = 0


class CodeGitStatusResult(BaseModel):
    """Detailed git working-tree status for the Atlas Code Changes inspector."""

    model_config = ConfigDict(extra="forbid")

    root: str
    branch: str | None = None
    head: str | None = None
    ahead: int = 0
    behind: int = 0
    dirty: bool = False
    files: list[CodeGitFileEntry] = Field(default_factory=list[CodeGitFileEntry])


class CodeGitDiffParams(BaseModel):
    """Read unified git diff for a workspace, optionally scoped to one file or staged changes."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    path: str | None = None
    staged: bool = False


class CodeGitDiffResult(BaseModel):
    """Bounded unified git diff for the Atlas Code Changes inspector."""

    model_config = ConfigDict(extra="forbid")

    root: str
    diff: str
    added: int = 0
    removed: int = 0
    truncated: bool = False


class CodeGitWorktreesParams(BaseModel):
    """List git worktrees and local branches for a workspace repository."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]


class CodeGitWorktreeEntry(BaseModel):
    """One git worktree attached to a repository."""

    model_config = ConfigDict(extra="forbid")

    path: str
    branch: str | None = None
    head: str | None = None
    is_main: bool = False
    is_bare: bool = False


class CodeGitWorktreesResult(BaseModel):
    """Repository worktrees and local branch names."""

    model_config = ConfigDict(extra="forbid")

    root: str
    worktrees: list[CodeGitWorktreeEntry] = Field(default_factory=list[CodeGitWorktreeEntry])
    branches: list[str] = Field(default_factory=list[str])


class CodeGitActionParams(BaseModel):
    """Execute one explicit user-triggered git action inside a workspace."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    action: CodeGitActionKind
    paths: list[str] = Field(default_factory=list[str])
    message: str | None = None
    branch: str | None = None
    worktree_path: str | None = None
    base_branch: str | None = None
    title: str | None = None
    body: str | None = None
    draft: bool = False
    patch: str | None = None


class CodeGitActionResult(BaseModel):
    """Outcome of a user-triggered git action."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    action: CodeGitActionKind
    summary: str
    commit_sha: str | None = None
    branch: str | None = None
    worktree_path: str | None = None
    pr_url: str | None = None


class CodeScriptParams(BaseModel):
    """Run a sandboxed JavaScript Code Mode script over workspace primitives."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    code: Annotated[str, Field(min_length=1)]
    allow_mutations: bool = False
    seconds: Annotated[int, Field(ge=1, le=CODE_SHELL_MAX_SECONDS)] = 60


class CodeScriptResult(BaseModel):
    """Outcome of a sandboxed Code Mode script execution."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    output: str
    tool_calls: int = 0
    mutated: bool = False
    timed_out: bool = False
    truncated: bool = False
    spilled_path: str | None = None
    error: str | None = None


type CodeSkillsAction = Literal["list", "read"]


class CodeSkillsParams(BaseModel):
    """Discover or read workspace coding skills (`SKILL.md`) on a connected desktop."""

    model_config = ConfigDict(extra="forbid")

    workspace: Annotated[str, Field(min_length=1)]
    action: CodeSkillsAction = "list"
    category: str | None = None
    name: str | None = None
    file: str | None = None


class CodeSkillsCategory(BaseModel):
    """One collapsed top-level skill category discovered on a desktop workspace."""

    model_config = ConfigDict(extra="forbid")

    name: str
    count: int
    summary: str


class CodeSkillsItem(BaseModel):
    """One workspace coding skill entry discovered on a desktop workspace."""

    model_config = ConfigDict(extra="forbid")

    name: str
    category: str
    description: str
    path: str


class CodeSkillsResult(BaseModel):
    """Outcome of a `code.skills` list or read request on a connected desktop workspace."""

    model_config = ConfigDict(extra="forbid")

    categories: list[CodeSkillsCategory] = Field(default_factory=list[CodeSkillsCategory])
    skills: list[CodeSkillsItem] = Field(default_factory=list[CodeSkillsItem])
    total_skills: int = 0
    name: str = ""
    path: str = ""
    content: str = ""
    sibling_files: list[str] = Field(default_factory=list[str])
    truncated: bool = False


type CoreCodeDeviceMethod = Literal[
    "code.read",
    "code.edit",
    "code.write",
    "code.grep",
    "code.glob",
    "code.shell",
    "code.shell_check",
    "code.shell_stop",
    "code.git_context",
    "code.git_status",
    "code.git_diff",
    "code.git_worktrees",
    "code.git_action",
    "code.script",
    "code.skills",
]
type CodeDeviceMethod = CoreCodeDeviceMethod | CodeRemoteParityMethod
type CodeDeviceParams = (
    CodeReadParams
    | CodeEditParams
    | CodeWriteParams
    | CodeGrepParams
    | CodeGlobParams
    | CodeShellParams
    | CodeShellCheckParams
    | CodeShellStopParams
    | CodeGitContextParams
    | CodeGitStatusParams
    | CodeGitDiffParams
    | CodeGitWorktreesParams
    | CodeGitActionParams
    | CodeScriptParams
    | CodeSkillsParams
    | CodeRemoteParityParams
)
type CodeDeviceResult = (
    CodeReadResult
    | CodeEditResult
    | CodeWriteResult
    | CodeGrepResult
    | CodeGlobResult
    | CodeShellResult
    | CodeShellStopResult
    | CodeGitContextResult
    | CodeGitStatusResult
    | CodeGitDiffResult
    | CodeGitWorktreesResult
    | CodeGitActionResult
    | CodeScriptResult
    | CodeSkillsResult
    | CodeRemoteParityResult
)


CODE_DEVICE_METHODS: tuple[MethodContract[Any, Any], ...] = (
    MethodContract(
        "code.read",
        CodeReadParams,
        CodeReadResult,
        "Read a file inside an Atlas Code workspace with line numbers and hashline anchors.",
    ),
    MethodContract(
        "code.edit",
        CodeEditParams,
        CodeEditResult,
        "Apply hashline-anchored or exact-match edits atomically inside an Atlas Code workspace.",
    ),
    MethodContract(
        "code.write",
        CodeWriteParams,
        CodeWriteResult,
        "Create or overwrite a file inside an Atlas Code workspace and return its unified diff.",
    ),
    MethodContract(
        "code.grep",
        CodeGrepParams,
        CodeGrepResult,
        "Search an Atlas Code workspace with ripgrep, spilling large output to disk.",
    ),
    MethodContract(
        "code.glob",
        CodeGlobParams,
        CodeGlobResult,
        "List files in an Atlas Code workspace respecting ignore rules.",
    ),
    MethodContract(
        "code.shell",
        CodeShellParams,
        CodeShellResult,
        "Run a command in an Atlas Code workspace, sandboxed by default via Seatbelt or bwrap.",
    ),
    MethodContract(
        "code.shell_check",
        CodeShellCheckParams,
        CodeShellResult,
        "Read output or wait on a running Atlas Code background shell job.",
    ),
    MethodContract(
        "code.shell_stop",
        CodeShellStopParams,
        CodeShellStopResult,
        "Terminate a running Atlas Code background shell job and its process tree.",
    ),
    MethodContract(
        "code.git_context",
        CodeGitContextParams,
        CodeGitContextResult,
        "Inspect git branch, status, and repo instruction files for an Atlas Code workspace.",
    ),
    MethodContract(
        "code.git_status",
        CodeGitStatusParams,
        CodeGitStatusResult,
        "Read detailed git branch, ahead/behind, and changed file status for an Atlas Code"
        " workspace.",
    ),
    MethodContract(
        "code.git_diff",
        CodeGitDiffParams,
        CodeGitDiffResult,
        "Read bounded unified git diff for an Atlas Code workspace.",
    ),
    MethodContract(
        "code.git_worktrees",
        CodeGitWorktreesParams,
        CodeGitWorktreesResult,
        "List git worktrees and local branches for an Atlas Code workspace.",
    ),
    MethodContract(
        "code.git_action",
        CodeGitActionParams,
        CodeGitActionResult,
        "Run an explicit user-triggered git action (stage, unstage, revert, revert_hunk, commit,"
        " branch, checkout, worktree_create, worktree_remove, merge_worktree, push, create_pr)"
        " inside an Atlas Code workspace.",
    ),
    MethodContract(
        "code.script",
        CodeScriptParams,
        CodeScriptResult,
        "Run a sandboxed JavaScript Code Mode script batching workspace primitives in one step.",
    ),
    MethodContract(
        "code.skills",
        CodeSkillsParams,
        CodeSkillsResult,
        "Discover or read hierarchical workspace coding skills on a connected desktop.",
    ),
    *CODE_REMOTE_PARITY_METHODS,
)
