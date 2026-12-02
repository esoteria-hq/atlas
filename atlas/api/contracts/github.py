"""Selected GitHub repository access exposed without reusable credentials."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed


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
