"""Workspace-bounded hierarchical coding skill discovery and on-demand reader.

Scans `<workspace>/.claude/skills/*/SKILL.md`, `<workspace>/.atlas/skills/*/SKILL.md`, and
`<workspace>/.agents/skills/*/SKILL.md`, clusters skills into a compact top-level category tree
for the system prompt, and loads individual skills or sibling docs on demand while enforcing
strict workspace and skill-folder boundaries.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from atlas import paths
from atlas.tools.code_local_exec import WorkspaceBoundaryError, resolve_workspace_root

SKILL_ROOTS: tuple[str, ...] = (".claude/skills", ".atlas/skills", ".agents/skills")
MAX_SKILL_BYTES = 32 * 1024
MAX_INDEX_CHARS = 2_000
_SUMMARY_SAMPLE_COUNT = 3
_SAFE_CATEGORY_RE = re.compile(r"[^a-z0-9_-]+")
_FRONTMATTER_KEY_RE = re.compile(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$")

_CATEGORY_PREFIX_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("formal-",), "formal"),
    (("verify-", "benchmark", "test"), "verification"),
    (("create-", "write-"), "authoring"),
    (("architect", "grill", "plan", "design", "domain-", "codebase-"), "planning"),
    (("diagnos", "debug", "blast-", "fix"), "debugging"),
    (("implement", "poteto", "refactor", "gardener", "improve"), "engineering"),
)


@dataclass(frozen=True)
class CodeSkillInfo:
    """Metadata for one workspace-local or personal coding skill."""

    name: str
    category: str
    description: str
    rel_path: str
    folder_rel: str
    base_dir: Path | None = None


@dataclass(frozen=True)
class CodeSkillCategory:
    """One collapsed top-level category in the hierarchical skill tree."""

    name: str
    count: int
    summary: str
    skills: tuple[CodeSkillInfo, ...]


def _strip_yaml_quotes(value: str) -> str:
    trimmed = value.strip()
    if len(trimmed) >= 2 and trimmed[0] == trimmed[-1] and trimmed[0] in {"'", '"'}:
        return trimmed[1:-1].strip()
    return trimmed


def _frontmatter_block_lines(text: str) -> list[str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            return lines[1:idx]
    return []


def _consume_yaml_value(block_lines: list[str], start: int, rest: str) -> tuple[str, int]:
    is_scalar_block = rest in {">", "|", ">-", "|-"}
    collected = [] if is_scalar_block or not rest else [_strip_yaml_quotes(rest)]
    idx = start
    while idx < len(block_lines):
        nxt = block_lines[idx]
        if is_scalar_block:
            if nxt and not nxt[0].isspace():
                break
        elif not nxt or not nxt[0].isspace() or _FRONTMATTER_KEY_RE.match(nxt.lstrip()):
            break
        collected.append(nxt.strip())
        idx += 1
    return " ".join(part for part in collected if part).strip(), idx


def _parse_frontmatter(text: str) -> dict[str, str]:
    """Parse flat YAML frontmatter keys (`name`, `description`, `category`) without extra deps."""
    block_lines = _frontmatter_block_lines(text)
    if not block_lines:
        return {}
    fields: dict[str, str] = {}
    idx = 0
    while idx < len(block_lines):
        raw = block_lines[idx]
        idx += 1
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        match = _FRONTMATTER_KEY_RE.match(raw)
        if match is None:
            continue
        key = match.group(1).strip().lower()
        fields[key], idx = _consume_yaml_value(block_lines, idx, match.group(2).strip())
    return fields


def classify_skill_category(name: str, explicit: str | None = None) -> str:
    """Assign a skill to an explicit frontmatter category or a deterministic top-level cluster."""
    if explicit:
        cleaned = _SAFE_CATEGORY_RE.sub("-", explicit.strip().lower()).strip("-")
        if cleaned:
            return cleaned
    lowered = name.strip().lower()
    if lowered == "formal":
        return "formal"
    for prefixes, category in _CATEGORY_PREFIX_RULES:
        if any(lowered.startswith(prefix) for prefix in prefixes):
            return category
    return "general"


def _safe_resolve_within(root: Path, candidate: Path) -> Path | None:
    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        return None
    if not resolved.is_relative_to(root):
        return None
    return resolved


def _load_skill_entry(root: Path, entry: Path) -> CodeSkillInfo | None:
    skill_dir = _safe_resolve_within(root, entry)
    if skill_dir is None or not skill_dir.is_dir():
        return None
    skill_file = _safe_resolve_within(root, skill_dir / "SKILL.md")
    if skill_file is None or not skill_file.is_file() or not skill_file.is_relative_to(skill_dir):
        return None
    try:
        head = skill_file.read_bytes()[:8192].decode("utf-8", errors="replace")
    except OSError:
        return None
    meta = _parse_frontmatter(head)
    name = (meta.get("name") or entry.name).strip() or entry.name
    return CodeSkillInfo(
        name=name,
        category=classify_skill_category(name, explicit=meta.get("category")),
        description=" ".join((meta.get("description") or "").split()),
        rel_path=skill_file.relative_to(root).as_posix(),
        folder_rel=skill_dir.relative_to(root).as_posix(),
    )


def _load_user_skill_entry(user_root: Path, entry: Path) -> CodeSkillInfo | None:
    skill_dir = _safe_resolve_within(user_root, entry)
    if skill_dir is None or not skill_dir.is_dir():
        return None
    skill_file = _safe_resolve_within(user_root, skill_dir / "SKILL.md")
    if skill_file is None or not skill_file.is_file() or not skill_file.is_relative_to(skill_dir):
        return None
    try:
        head = skill_file.read_bytes()[:8192].decode("utf-8", errors="replace")
    except OSError:
        return None
    meta = _parse_frontmatter(head)
    name = (meta.get("name") or entry.name).strip() or entry.name
    return CodeSkillInfo(
        name=name,
        category=classify_skill_category(name, explicit=meta.get("category")),
        description=" ".join((meta.get("description") or "").split()),
        rel_path=f"~/.atlas/skills/{skill_dir.name}/SKILL.md",
        folder_rel=skill_dir.name,
        base_dir=user_root,
    )


def _discover_user_skills(seen_names: set[str]) -> list[CodeSkillInfo]:
    user_dir = paths.skills_dir()
    if not user_dir.is_dir():
        return []
    try:
        resolved_user = user_dir.resolve(strict=True)
        entries = sorted(resolved_user.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    found: list[CodeSkillInfo] = []
    for entry in entries:
        info = _load_user_skill_entry(resolved_user, entry)
        if info is None or info.name in seen_names:
            continue
        seen_names.add(info.name)
        found.append(info)
    return found


def discover_code_skills(workspace_root: str | Path) -> list[CodeSkillInfo]:
    """Scan workspace and personal (`~/.atlas/skills`) coding skills, rejecting symlink escapes."""
    try:
        root = resolve_workspace_root(workspace_root)
    except WorkspaceBoundaryError:
        return []

    discovered: list[CodeSkillInfo] = []
    seen_names: set[str] = set()

    for rel_root in SKILL_ROOTS:
        skills_dir = _safe_resolve_within(root, root / rel_root)
        if skills_dir is None or not skills_dir.is_dir():
            continue
        try:
            entries = sorted(skills_dir.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for entry in entries:
            info = _load_skill_entry(root, entry)
            if info is None or info.name in seen_names:
                continue
            seen_names.add(info.name)
            discovered.append(info)

    discovered.extend(_discover_user_skills(seen_names))
    discovered.sort(key=lambda item: (item.category, item.name))
    return discovered


def build_skill_tree(skills: Sequence[CodeSkillInfo]) -> list[CodeSkillCategory]:
    """Group discovered skills into sorted top-level categories with compact 1-line summaries."""
    grouped: dict[str, list[CodeSkillInfo]] = {}
    for skill in skills:
        grouped.setdefault(skill.category, []).append(skill)

    categories: list[CodeSkillCategory] = []
    for cat_name in sorted(grouped):
        members = tuple(sorted(grouped[cat_name], key=lambda item: item.name))
        sample = [item.name for item in members[:_SUMMARY_SAMPLE_COUNT]]
        summary = ", ".join(sample)
        if len(members) > _SUMMARY_SAMPLE_COUNT:
            summary = f"{summary}, ..."
        categories.append(
            CodeSkillCategory(
                name=cat_name,
                count=len(members),
                summary=summary,
                skills=members,
            )
        )
    return categories


def format_skill_index(workspace_root: str | Path) -> str:
    """Format a compact markdown bullet list of top-level skill categories (< 2,000 chars)."""
    skills = discover_code_skills(workspace_root)
    if not skills:
        return ""
    categories = build_skill_tree(skills)
    lines: list[str] = []
    total_chars = 0
    for cat in categories:
        noun = "skill" if cat.count == 1 else "skills"
        line = f"- `{cat.name}/` ({cat.count} {noun}): {cat.summary}"
        added_len = len(line) + (1 if lines else 0)
        if lines and total_chars + added_len > MAX_INDEX_CHARS:
            remaining = len(categories) - len(lines)
            lines.append(f"- ... ({remaining} more categories)")
            break
        lines.append(line)
        total_chars += added_len
    return "\n".join(lines)


def _list_sibling_markdown_files(root: Path, skill_dir: Path) -> list[str]:
    siblings: list[str] = []
    for candidate in sorted(skill_dir.rglob("*.md")):
        resolved = _safe_resolve_within(root, candidate)
        if resolved is None or not resolved.is_file():
            continue
        if not resolved.is_relative_to(skill_dir):
            continue
        rel = resolved.relative_to(skill_dir).as_posix()
        if rel == "SKILL.md":
            continue
        siblings.append(rel)
    return sorted(set(siblings))


def _find_exact_skill(skills: Sequence[CodeSkillInfo], name_key: str) -> CodeSkillInfo | None:
    for skill in skills:
        if skill.name.lower() == name_key:
            return skill
    return None


def _find_skill(skills: Sequence[CodeSkillInfo], raw_name: str) -> CodeSkillInfo | None:
    cleaned = raw_name.strip().strip("/")
    if not cleaned:
        return None

    if "/" in cleaned:
        cat_part, skill_part = cleaned.split("/", 1)
        cat_key = cat_part.strip().lower()
        bare = skill_part.strip().lower()
        if not bare:
            return None
        for skill in skills:
            if skill.category.lower() == cat_key and skill.name.lower() == bare:
                return skill
    else:
        bare = cleaned.lower()

    exact = _find_exact_skill(skills, bare) or _find_exact_skill(skills, f"principle-{bare}")
    if exact is not None:
        return exact

    suffix = f"-{bare}"
    suffix_matches = [skill for skill in skills if skill.name.lower().endswith(suffix)]
    return suffix_matches[0] if len(suffix_matches) == 1 else None


def read_code_skill(
    workspace_root: str | Path,
    name: str,
    *,
    file: str | None = None,
) -> dict[str, Any]:
    """Read a coding skill's `SKILL.md` or a confined sibling file, capping output at 32 KiB."""
    root = resolve_workspace_root(workspace_root)
    skills = discover_code_skills(root)
    skill = _find_skill(skills, name)
    if skill is None:
        raise FileNotFoundError(f"Coding skill not found in workspace: {name}")

    base_root = skill.base_dir or root
    skill_dir = _safe_resolve_within(base_root, base_root / skill.folder_rel)
    if skill_dir is None or not skill_dir.is_dir():
        raise WorkspaceBoundaryError(f"Skill directory escapes allowed root: {skill.folder_rel}")

    requested = (file or "SKILL.md").strip() or "SKILL.md"
    raw_target = Path(requested)
    if raw_target.is_absolute():
        raise WorkspaceBoundaryError(
            f"Skill file path must be relative to the skill folder: {file}"
        )

    resolved_target = (skill_dir / raw_target).resolve(strict=False)
    if not resolved_target.is_relative_to(skill_dir) or not resolved_target.is_relative_to(
        base_root
    ):
        raise WorkspaceBoundaryError(f"Skill file escapes skill folder: {requested}")
    if not resolved_target.exists() or not resolved_target.is_file():
        raise FileNotFoundError(f"File not found inside skill '{skill.name}': {requested}")

    raw_bytes = resolved_target.read_bytes()
    truncated = len(raw_bytes) > MAX_SKILL_BYTES
    content = raw_bytes[:MAX_SKILL_BYTES].decode("utf-8", errors="replace")
    if truncated:
        content += "\n\n[truncated at 32 KiB]"

    rel_in_skill = resolved_target.relative_to(skill_dir).as_posix()
    shown_path = (
        f"~/.atlas/skills/{skill_dir.name}/{rel_in_skill}"
        if skill.base_dir is not None
        else resolved_target.relative_to(root).as_posix()
    )
    return {
        "name": skill.name,
        "category": skill.category,
        "description": skill.description,
        "path": shown_path,
        "file": rel_in_skill,
        "content": content,
        "truncated": truncated,
        "sibling_files": _list_sibling_markdown_files(base_root, skill_dir),
    }
