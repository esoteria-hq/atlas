"""Shared unified-diff view returned for Doc and Canvas version comparisons."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

type VersionDiffLineKind = Literal["context", "add", "remove", "hunk"]


class VersionDiffLine(BaseModel):
    """One line of a unified diff between two versions of a Doc or Canvas."""

    model_config = ConfigDict(extra="forbid")
    kind: VersionDiffLineKind
    text: str


class VersionDiffResult(BaseModel):
    """Unified diff summary and bounded lines between `from_version` and `to_version`."""

    model_config = ConfigDict(extra="forbid")
    from_version: int
    to_version: int
    added: int
    removed: int
    lines: list[VersionDiffLine]
    truncated: bool
