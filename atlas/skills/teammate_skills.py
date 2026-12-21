"""Per-teammate private skills stored under `<ATLAS_HOME>/teammates/<teammate_id>/skills/`."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from atlas import paths
from atlas.skills import catalog, management


@dataclass(frozen=True)
class TeammateSkill:
    """One skill saved privately for a Teammate."""

    slug: str
    name: str
    description: str
    content: str
    path: Path


def _skill_markdown(slug: str, name: str, description: str, content: str) -> str:
    desc_one_line = " ".join((description or name).splitlines()).strip() or name
    body = content.rstrip("\n") + "\n"
    return (
        f"---\n"
        f"name: {json.dumps(slug, ensure_ascii=False)}\n"
        f"description: {json.dumps(desc_one_line, ensure_ascii=False)}\n"
        f"---\n\n"
        f"{body}"
    )


def _meta_json(name: str, slug: str, description: str) -> str:
    return (
        json.dumps(
            {"name": name, "slug": slug, "description": description},
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )


def save_skill(
    teammate_id: str,
    *,
    name: str,
    description: str,
    content: str,
    slug: str | None = None,
) -> TeammateSkill:
    """Atomically save a verbatim skill package into `teammate_id`'s private skills folder."""
    folder_slug = slug.strip() if slug and slug.strip() else management.saved_name(name)
    if not management.SKILL_NAME.fullmatch(folder_slug):
        folder_slug = management.saved_name(folder_slug)
    root = paths.teammate_skills_dir(teammate_id)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = root / folder_slug
    temporary = Path(tempfile.mkdtemp(prefix=".skill-", dir=root))
    try:
        skill_md = _skill_markdown(folder_slug, name, description, content)
        md_path = temporary / "SKILL.md"
        md_path.write_text(skill_md, encoding="utf-8")
        os.chmod(md_path, 0o600)
        meta_path = temporary / ".teammate-skill.json"
        meta_path.write_text(_meta_json(name, folder_slug, description), encoding="utf-8")
        os.chmod(meta_path, 0o600)
        if target.exists():
            shutil.rmtree(target)
        os.replace(temporary, target)
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
    return TeammateSkill(
        slug=folder_slug,
        name=name,
        description=description,
        content=content,
        path=target / "SKILL.md",
    )


def list_skills(teammate_id: str) -> list[TeammateSkill]:
    """List all private skills saved for `teammate_id`, ordered by slug."""
    root = paths.teammate_skills_dir(teammate_id)
    if not root.is_dir():
        return []
    found: list[TeammateSkill] = []
    for folder in sorted(root.iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        md_path = folder / "SKILL.md"
        if not md_path.is_file():
            continue
        raw = md_path.read_text(encoding="utf-8")
        meta_path = folder / ".teammate-skill.json"
        if meta_path.is_file():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            name = str(meta.get("name") or folder.name)
            description = str(meta.get("description") or "")
        else:
            try:
                parsed = catalog.parse(raw)
                name = str(parsed.get("name") or folder.name)
                description = str(parsed.get("description") or "")
            except ValueError:
                name = folder.name
                description = ""
        found.append(
            TeammateSkill(
                slug=folder.name,
                name=name,
                description=description,
                content=catalog.recipe(raw),
                path=md_path,
            )
        )
    return found


def count_by_teammate() -> dict[str, int]:
    """Count private saved skills per teammate id by scanning `<ATLAS_HOME>/teammates/`."""
    base = paths.teammates_dir()
    if not base.is_dir():
        return {}
    counts: dict[str, int] = {}
    for entry in base.iterdir():
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        skills_dir = entry / "skills"
        if not skills_dir.is_dir():
            continue
        count = sum(
            1
            for child in skills_dir.iterdir()
            if child.is_dir() and not child.name.startswith(".") and (child / "SKILL.md").is_file()
        )
        if count:
            counts[entry.name] = count
    return counts


def delete_all(teammate_id: str) -> None:
    """Remove all private files stored for `teammate_id`."""
    target = paths.teammates_dir() / teammate_id
    if target.is_dir():
        shutil.rmtree(target, ignore_errors=True)


list_teammate_skills = list_skills
