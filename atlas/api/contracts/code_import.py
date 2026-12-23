"""WebSocket contracts for importing MCP servers, skills, and recent chats from Claude Code,
Codex, and Antigravity (`code_import.scan`, `code_import.apply`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

type CodeImportSource = Literal["claude", "codex", "antigravity"]
type CodeImportSourceFilter = Literal["all", "claude", "codex", "antigravity"]
type CodeImportMcpTransport = Literal["http", "stdio"]
type CodeImportErrorCategory = Literal["mcp", "skill", "chat"]


class CodeImportMcpItem(BaseModel):
    """One MCP server discovered in Claude Code or Codex settings, with secret values stripped."""

    model_config = ConfigDict(extra="forbid")

    id: str
    source: CodeImportSource
    name: str
    transport: CodeImportMcpTransport
    target: str
    env_keys: list[str] = Field(default_factory=list[str])
    origin: str
    already_imported: bool = False


class CodeImportSkillItem(BaseModel):
    """One reusable coding skill folder discovered in Claude Code or Codex."""

    model_config = ConfigDict(extra="forbid")

    id: str
    source: CodeImportSource
    name: str
    description: str = ""
    origin: str
    already_imported: bool = False


class CodeImportChatItem(BaseModel):
    """One recent coding chat discovered in Claude Code, Codex, or Antigravity session logs."""

    model_config = ConfigDict(extra="forbid")

    id: str
    source: CodeImportSource
    title: str
    workspace_root: str = ""
    message_count: int
    total_message_count: int | None = None
    trimmed: bool = False
    updated_at: float
    already_imported: bool = False


class CodeImportScanParams(BaseModel):
    """Scan local Claude Code, Codex, and Antigravity configurations for importable items."""

    model_config = ConfigDict(extra="forbid")

    workspace_root: str | None = Field(default=None, min_length=1)
    source: CodeImportSourceFilter = "all"


class CodeImportScanResult(BaseModel):
    """Discovered MCP servers, skills, and recent chats available for import."""

    model_config = ConfigDict(extra="forbid")

    mcp_servers: list[CodeImportMcpItem] = Field(default_factory=list[CodeImportMcpItem])
    skills: list[CodeImportSkillItem] = Field(default_factory=list[CodeImportSkillItem])
    chats: list[CodeImportChatItem] = Field(default_factory=list[CodeImportChatItem])


class CodeImportApplyParams(Keyed):
    """Import selected MCP servers, skills, and recent chats into Atlas."""

    model_config = ConfigDict(extra="forbid")

    workspace_root: str | None = Field(default=None, min_length=1)
    source: CodeImportSourceFilter = "all"
    mcp_ids: list[str] = Field(default_factory=list[str])
    skill_ids: list[str] = Field(default_factory=list[str])
    chat_ids: list[str] = Field(default_factory=list[str])
    import_all: bool = False
    preserve_harness: bool | None = None


class CodeImportCounts(BaseModel):
    """Per-category counts for imported or skipped items."""

    model_config = ConfigDict(extra="forbid")

    mcp_servers: int = 0
    skills: int = 0
    chats: int = 0


class CodeImportErrorItem(BaseModel):
    """One item that failed to import without blocking the remaining selections."""

    model_config = ConfigDict(extra="forbid")

    id: str
    category: CodeImportErrorCategory
    message: str


class CodeImportApplyResult(BaseModel):
    """Summary of an applied import: imported counts, skipped duplicates, and per-item errors."""

    model_config = ConfigDict(extra="forbid")

    imported: CodeImportCounts
    skipped: CodeImportCounts
    errors: list[CodeImportErrorItem] = Field(default_factory=list[CodeImportErrorItem])
    imported_session_ids: list[str] = Field(default_factory=list[str])


__all__ = [
    "CodeImportApplyParams",
    "CodeImportApplyResult",
    "CodeImportChatItem",
    "CodeImportCounts",
    "CodeImportErrorCategory",
    "CodeImportErrorItem",
    "CodeImportMcpItem",
    "CodeImportMcpTransport",
    "CodeImportScanParams",
    "CodeImportScanResult",
    "CodeImportSkillItem",
    "CodeImportSource",
    "CodeImportSourceFilter",
]
