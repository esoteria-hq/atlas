"""The user's Coding tool setup over the device line (`coding_tools.read`, under Files;
`desktop/src/main/coding-tool-setup/`): a bounded summary of their Claude Code or Codex on their
Mac, Grok Bot's FetchConnectedActivity for its local sources
(docs/adr/2026-11-12-atlas-reads-the-users-coding-tool-setup-after-its-card.md). The Mac never
sends a secret, link, file path, email or the assistant's replies, only names and the user's own
prompts, shortened."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# Grok Bot's bound: the most items one read gives, and the longest title or excerpt.
MOST_ITEMS = 40
LONGEST_TEXT = 160

type CodingTool = Literal["claude_code", "codex"]
# mcp_server: an MCP connector's name, its transport as the excerpt; plugin: an installed plugin;
# skill: a skill, command or prompt by name; session: one of the user's recent prompts, shortened.
type SetupItemKind = Literal["session", "mcp_server", "skill", "plugin"]


class CodingToolsReadParams(BaseModel):
    """Read the setup of one coding tool on this Mac."""

    model_config = ConfigDict(extra="forbid")

    source: CodingTool


class SetupItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: SetupItemKind
    title: Annotated[str, Field(max_length=LONGEST_TEXT)]
    excerpt: Annotated[str, Field(max_length=LONGEST_TEXT)] | None
    # When it happened, Unix milliseconds; null when the tool doesn't say.
    occurred_at_ms: Annotated[int, Field(ge=0)] | None


class CodingToolsReadResult(BaseModel):
    """What the Mac found: `found` false (and nothing else) when the tool isn't set up there."""

    model_config = ConfigDict(extra="forbid")

    source: CodingTool
    found: bool
    # Its sessions on this Mac, at least as many as the recent prompts read.
    session_count: Annotated[int, Field(ge=0)]
    last_active_at_ms: Annotated[int, Field(ge=0)] | None
    items: Annotated[list[SetupItem], Field(max_length=MOST_ITEMS)]
