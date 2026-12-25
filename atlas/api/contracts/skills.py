"""The one wire contract for product skill inspection and management."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

type SkillKind = Literal["personal", "builtin", "template", "connector", "internal"]


class SkillView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    description: str
    origin: str
    version: str
    enabled: bool
    problem: str | None
    connector: str | None = None
    kind: SkillKind | None = None
    category: str | None = None
    file_count: int | None = None


class SkillListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SkillListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skills: list[SkillView]


class SkillParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=300)


class SkillReadParams(SkillParams):
    file_path: str = Field(default="SKILL.md", max_length=1024)


class SkillRemoveParams(Keyed, SkillParams):
    """SkillParams for removing it: with its request key."""


class SkillReadResult(SkillView):
    content: str
    files: list[str]


class SkillEnableParams(Keyed, SkillParams):
    enabled: bool


class SkillImportParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    files: dict[str, str]
    expected_version: str | None = None


class SkillChangeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str


class SkillFileEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    size_bytes: int
    editable: bool


class SkillFileReadParams(SkillParams):
    file_path: str = Field(default="SKILL.md", max_length=1024)


class SkillFileReadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    origin: str
    version: str
    file_path: str
    editable: bool
    content: str | None
    sha256: str
    size_bytes: int
    files: list[SkillFileEntry]
    total_bytes: int
    max_file_bytes: int
    max_package_bytes: int


class SkillFileWriteParams(Keyed, SkillParams):
    file_path: str = Field(min_length=1, max_length=1024)
    content: str | None = None
    content_base64: str | None = None
    opened_sha256: str | None = Field(default=None, max_length=128)
    summary: str | None = Field(default=None, max_length=200)


class SkillFileDeleteParams(Keyed, SkillParams):
    file_path: str = Field(min_length=1, max_length=1024)
    opened_sha256: str | None = Field(default=None, max_length=128)
    summary: str | None = Field(default=None, max_length=200)


class SkillFileSaved(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["saved"] = "saved"
    id: str
    file_path: str
    sha256: str | None = None
    version: str
    revision_id: str


class SkillFileStale(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["stale"] = "stale"
    id: str
    file_path: str
    sha256: str | None = None
    reason: str


class SkillFileRefused(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["refused"] = "refused"
    id: str
    file_path: str
    reason: str


type SkillFileOutcome = Annotated[
    SkillFileSaved | SkillFileStale | SkillFileRefused,
    Field(discriminator="status"),
]


class SkillFileWriteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: SkillFileOutcome


class SkillRevisionView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    at_ms: int
    line: str
    paths: list[str]
    diff: list[str]
    restorable: bool


class SkillHistoryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    revisions: list[SkillRevisionView]


class SkillRollbackParams(Keyed, SkillParams):
    revision_id: str = Field(min_length=1, max_length=128)


class SkillRollbackResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    version: str
    revision_id: str
    restored_paths: list[str]
