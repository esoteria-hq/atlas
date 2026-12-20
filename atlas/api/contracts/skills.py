"""The one wire contract for product skill inspection and management."""

from typing import Literal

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
