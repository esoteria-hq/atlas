"""Selected GitHub repository access exposed without reusable credentials."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

type GitHubPrState = Literal["open", "draft", "merged", "closed"]


class GitHubConnectionParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connection_id: str


class GitHubRepository(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    full_name: str
    private: bool
    default_branch: str


class GitHubRepositoriesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    repositories: list[GitHubRepository]
    selected_ids: list[int]


class GitHubSelectParams(Keyed, GitHubConnectionParams):
    repository_ids: list[int] = Field(max_length=200)


class GitHubSelectResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool


class GitHubPrPreviewParams(BaseModel):
    """A GitHub pull request to preview in chat."""

    model_config = ConfigDict(extra="forbid")

    owner: str = Field(min_length=1, max_length=100)
    repo: str = Field(min_length=1, max_length=100)
    number: int = Field(ge=1)


class GitHubPrPreview(BaseModel):
    """Read-only pull request metadata shown on a chat PR card."""

    model_config = ConfigDict(extra="forbid")

    owner: str
    repo: str
    number: int
    title: str
    state: GitHubPrState
    author: str
    head_branch: str
    base_branch: str
    additions: int
    deletions: int
    url: str


class GitHubPrPreviewResult(BaseModel):
    """Resolved pull request preview, or null when unauthenticated, offline, or unreachable."""

    model_config = ConfigDict(extra="forbid")

    pr: GitHubPrPreview | None = None
