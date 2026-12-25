"""Generated Grok Bot marketplace teammate catalog and verbatim template loader."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal, cast

type TemplateMemoryKind = Literal["profile", "log"]

_ROOT = Path(__file__).resolve().parent
INDEX_FILE = _ROOT / "index.json"
BOTS_DIR = _ROOT / "bots"

# Single fixed note attached to every template teammate so Grok's verbatim text stays untouched.
ATLAS_TERMS_NOTE = (
    "## Atlas vocabulary note for template instructions\n"
    "Your standing memories, skills, and routines come verbatim from their original template. "
    "Interpret template terms in Atlas as follows:\n"
    '- "Grok Bot" / "Grok" means Atlas (you).\n'
    '- "question widget" means a question card via AskUserQuestion.\n'
    '- "SendToUser" means sending a message to the user via SendToUser.\n'
    '- "Memory" / "ManageMemory" means UpdateMemory and RecallMemory (scope=\'teammate\' for '
    "your own profile/journal memory, scope='shared' for shared memory).\n"
    '- "Automation" / "ManageAutomations" / "createAutomation" means UpdateRoutine.\n'
    '- "Skills" / "ManageSkills" means Skill and UpdateSkill.\n'
    '- "SearchPlugins" / "InstallPlugin" / "AddMcpServer" / "AuthenticateMcpServer" means '
    "Atlas's Connectors (never connect an app without asking the user first).\n"
    '- "CreateAgent" means CreateTeammate.\n'
    '- "Cloud Agent" / "cloud agent" / "CloudAgent" / "Cursor cloud agent" means Atlas\'s native '
    "AtlasCode tool (call AtlasCode directly by name; never Task or CodingAgent for "
    "local/device repositories). "
    "Discover local repos with action='repos', launch directly on a local workspace_root with "
    "action='launch' (no GitHub owner/repo required), send follow-ups with action='reply', "
    "check status with action='get'/'list', stop with action='stop'; use approval_mode='plan' "
    "for read-only research passes and approval_mode='auto' for coding runs.\n"
    '- "Page" / "Pages" means Atlas Canvas or Documents (WriteCanvas / WriteDocument).\n'
    '- "/workspace" means your task or project working folder in Atlas.'
)


@dataclass(frozen=True)
class TemplateMemory:
    kind: TemplateMemoryKind | None
    content: str
    created_at: str | None = None


@dataclass(frozen=True)
class TemplateSkill:
    name: str
    slug: str
    description: str
    content: str
    bundled_slug: str


@dataclass(frozen=True)
class TemplateRoutine:
    slug: str
    name: str
    description: str
    content: str


@dataclass(frozen=True)
class TemplatePlugin:
    plugin_id: str
    name: str
    description: str


@dataclass(frozen=True)
class TemplateSummary:
    slug: str
    name: str
    title: str
    description: str
    avatar_color: str
    avatar_shape: str
    category: str | None
    categories: tuple[str, ...]
    creator_name: str
    creator_handle: str | None
    memory_count: int
    skill_count: int
    routine_count: int
    plugin_count: int
    getting_started_skill: str | None
    plugins: tuple[TemplatePlugin, ...]


@dataclass(frozen=True)
class TemplateDetail:
    summary: TemplateSummary
    memories: tuple[TemplateMemory, ...]
    skills: tuple[TemplateSkill, ...]
    routines: tuple[TemplateRoutine, ...]


@dataclass(frozen=True)
class TemplateCatalog:
    categories: tuple[str, ...]
    templates: tuple[TemplateSummary, ...]
    excluded: dict[str, Any]


def _parse_plugin(raw: dict[str, Any]) -> TemplatePlugin:
    return TemplatePlugin(
        plugin_id=str(raw.get("pluginId") or ""),
        name=str(raw.get("name") or ""),
        description=str(raw.get("description") or ""),
    )


def _parse_summary(raw: dict[str, Any]) -> TemplateSummary:
    return TemplateSummary(
        slug=str(raw["slug"]),
        name=str(raw["name"]),
        title=str(raw.get("title") or raw["name"]),
        description=str(raw.get("description") or ""),
        avatar_color=str(raw.get("avatarColor") or "gray"),
        avatar_shape=str(raw.get("avatarShape") or "circle"),
        category=str(raw["category"]) if raw.get("category") else None,
        categories=tuple(str(c) for c in (raw.get("categories") or ())),
        creator_name=str(raw.get("creatorName") or ""),
        creator_handle=str(raw["creatorHandle"]) if raw.get("creatorHandle") else None,
        memory_count=int(raw.get("memoryCount", 0)),
        skill_count=int(raw.get("skillCount", 0)),
        routine_count=int(raw.get("routineCount", 0)),
        plugin_count=int(raw.get("pluginCount", 0)),
        getting_started_skill=(
            str(raw["gettingStartedSkill"]) if raw.get("gettingStartedSkill") else None
        ),
        plugins=tuple(_parse_plugin(p) for p in (raw.get("plugins") or ())),
    )


@cache
def load_catalog() -> TemplateCatalog:
    """Load the generated marketplace template index from disk."""
    if not INDEX_FILE.is_file():
        return TemplateCatalog(categories=(), templates=(), excluded={})
    raw = cast(dict[str, Any], json.loads(INDEX_FILE.read_text(encoding="utf-8")))
    return TemplateCatalog(
        categories=tuple(str(c) for c in raw.get("categories", ())),
        templates=tuple(_parse_summary(item) for item in raw.get("templates", ())),
        excluded=cast(dict[str, Any], raw.get("excluded", {})),
    )


def _parse_memory_kind(raw: Any) -> TemplateMemoryKind | None:
    if raw == "profile":
        return "profile"
    if raw == "log":
        return "log"
    return None


@cache
def load_template(slug: str) -> TemplateDetail | None:
    """Load the complete verbatim Grok Bot template for `slug`, or None when unknown."""
    if not slug or "/" in slug or "\\" in slug or ".." in slug:
        return None
    path = BOTS_DIR / f"{slug}.json"
    if not path.is_file():
        return None
    raw = cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))
    summary = _parse_summary(raw["summary"])
    memories = tuple(
        TemplateMemory(
            kind=_parse_memory_kind(m.get("kind")),
            content=str(m.get("content") or ""),
            created_at=str(m["createdAt"]) if m.get("createdAt") is not None else None,
        )
        for m in (raw.get("memories") or ())
    )
    skills = tuple(
        TemplateSkill(
            name=str(s["name"]),
            slug=str(s["slug"]),
            description=str(s.get("description") or ""),
            content=str(s.get("content") or ""),
            bundled_slug=str(s["bundledSlug"]),
        )
        for s in (raw.get("skills") or ())
    )
    routines = tuple(
        TemplateRoutine(
            slug=str(r.get("slug") or ""),
            name=str(r["name"]),
            description=str(r.get("description") or ""),
            content=str(r.get("content") or ""),
        )
        for r in (raw.get("routines") or ())
    )
    return TemplateDetail(summary=summary, memories=memories, skills=skills, routines=routines)
