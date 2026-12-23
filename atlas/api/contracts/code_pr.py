"""WebSocket contracts for Atlas Code pull request, CI checks, and review threads (`code_pr.*`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

type CodePrStatusKind = Literal[
    "ok",
    "no_pr",
    "gh_missing",
    "gh_auth_required",
    "not_git_repo",
    "unavailable",
]
type CodePrState = Literal["open", "draft", "merged", "closed"]
type CodePrCheckBucket = Literal["pass", "fail", "pending", "neutral"]
type CodePrMergeMethod = Literal["squash", "merge", "rebase"]


class CodePrCheckRun(BaseModel):
    """One CI check run or commit status on the current pull request."""

    model_config = ConfigDict(extra="forbid")

    name: str
    state: str
    conclusion: str | None = None
    bucket: CodePrCheckBucket
    workflow: str | None = None
    details_url: str | None = None
    run_id: str | None = None
    failed_log: str | None = None


class CodePrReviewComment(BaseModel):
    """One comment inside a pull request review thread."""

    model_config = ConfigDict(extra="forbid")

    id: str
    author: str
    body: str
    created_at: str
    url: str | None = None


class CodePrReviewThread(BaseModel):
    """One inline review thread on a pull request file and line."""

    model_config = ConfigDict(extra="forbid")

    id: str
    path: str
    line: int | None = None
    original_line: int | None = None
    is_resolved: bool = False
    is_outdated: bool = False
    comments: list[CodePrReviewComment] = Field(default_factory=list[CodePrReviewComment])


class CodePrInfo(BaseModel):
    """Current branch pull request metadata from GitHub."""

    model_config = ConfigDict(extra="forbid")

    number: int
    title: str
    body: str = ""
    state: CodePrState
    is_draft: bool = False
    url: str
    head_branch: str
    base_branch: str
    mergeable: str | None = None
    review_decision: str | None = None


class CodePrStatusParams(BaseModel):
    """Read current branch pull request metadata, CI checks, and review threads."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, min_length=1)
    workspace_root: str | None = Field(default=None, min_length=1)
    device_id: str | None = Field(default=None, min_length=1)
    include_logs: bool = True


class CodePrStatusResult(BaseModel):
    """Pull request status for the current branch, degrading cleanly when gh or a PR is absent."""

    model_config = ConfigDict(extra="forbid")

    status: CodePrStatusKind
    branch: str | None = None
    default_base_branch: str | None = None
    repo: str | None = None
    detail: str | None = None
    pr: CodePrInfo | None = None
    checks: list[CodePrCheckRun] = Field(default_factory=list[CodePrCheckRun])
    threads: list[CodePrReviewThread] = Field(default_factory=list[CodePrReviewThread])


class CodePrCreateParams(Keyed):
    """Push the current branch if needed and open a pull request on GitHub."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, min_length=1)
    workspace_root: str | None = Field(default=None, min_length=1)
    device_id: str | None = Field(default=None, min_length=1)
    title: str = Field(min_length=1)
    body: str = ""
    base_branch: str | None = None
    draft: bool = False


class CodePrCreateResult(BaseModel):
    """Outcome of creating a pull request for the current branch."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    number: int | None = None
    url: str | None = None
    branch: str | None = None
    summary: str


class CodePrReplyParams(Keyed):
    """Post a reply to a pull request review thread, optionally resolving it."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, min_length=1)
    workspace_root: str | None = Field(default=None, min_length=1)
    device_id: str | None = Field(default=None, min_length=1)
    thread_id: str = Field(min_length=1)
    body: str = Field(min_length=1)
    resolve: bool = False


class CodePrReplyResult(BaseModel):
    """Outcome of replying to a pull request review thread."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    thread_id: str
    comment_id: str | None = None
    comment_url: str | None = None
    is_resolved: bool = False
    summary: str


class CodePrResolveThreadParams(Keyed):
    """Resolve or unresolve a pull request review thread via GitHub GraphQL."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, min_length=1)
    workspace_root: str | None = Field(default=None, min_length=1)
    device_id: str | None = Field(default=None, min_length=1)
    thread_id: str = Field(min_length=1)
    resolved: bool = True


class CodePrResolveThreadResult(BaseModel):
    """Outcome of toggling resolution on a pull request review thread."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    thread_id: str
    is_resolved: bool
    summary: str


class CodePrMergeParams(Keyed):
    """Merge the current branch's open pull request on GitHub."""

    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, min_length=1)
    workspace_root: str | None = Field(default=None, min_length=1)
    device_id: str | None = Field(default=None, min_length=1)
    method: CodePrMergeMethod = "squash"
    delete_branch: bool = False


class CodePrMergeResult(BaseModel):
    """Outcome of merging the current pull request."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    method: CodePrMergeMethod
    summary: str


__all__ = [
    "CodePrCheckBucket",
    "CodePrCheckRun",
    "CodePrCreateParams",
    "CodePrCreateResult",
    "CodePrInfo",
    "CodePrMergeMethod",
    "CodePrMergeParams",
    "CodePrMergeResult",
    "CodePrReplyParams",
    "CodePrReplyResult",
    "CodePrResolveThreadParams",
    "CodePrResolveThreadResult",
    "CodePrReviewComment",
    "CodePrReviewThread",
    "CodePrState",
    "CodePrStatusKind",
    "CodePrStatusParams",
    "CodePrStatusResult",
]
