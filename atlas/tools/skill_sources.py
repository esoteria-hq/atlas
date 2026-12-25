"""Refresh the skills in the GitHub checkouts of this task's folder through authorized reads."""

import hashlib
import json
import os
import shutil
import tempfile
import time
from pathlib import Path, PurePosixPath
from typing import Any

from atlas import paths
from atlas.integrations import cloud_computer_files
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.skills import catalog, first_scan
from atlas.store import teammates
from atlas.tools import github
from atlas.tools.cloud_computer_asks import Stopped, ask_whole_cloud_computer, computer_client
from atlas.tools.instruction_parts import SkillSnapshot, register_skill_context
from atlas.tools.registry import ToolContext
from atlas.tools.skill_guides import connected_connectors, listed, template_skills


def authorized_roots(context: ToolContext) -> list[tuple[str, str]]:
    if not context.run_state.task:
        return []
    roots: list[tuple[str, str]] = []
    for (body,) in context.database.execute("SELECT body FROM github_work LIMIT 256"):
        receipt = json.loads(body)
        path = receipt.get("path")
        if github.owns(receipt, context) and isinstance(path, str):
            roots.append(("checkout-" + str(receipt["checkout_id"]), path))
    return roots[:16]


def _teammate_skill_root(context: ToolContext) -> tuple[str, Path] | None:
    session_id = getattr(context, "session_id", None)
    if not session_id:
        return None
    member = teammates.find_by_session(context.database, session_id)
    if member is None:
        return None
    root = paths.teammate_skills_dir(member.id)
    return (f"teammate-{member.id}", root) if root.is_dir() else None


async def _refresh_checkout_roots(context: ToolContext, signature: list[tuple[str, str]]) -> None:
    for origin, base in signature:
        for root in paths.checkout_skill_dirs(base):
            try:
                found = await ask_whole_cloud_computer(
                    context,
                    lambda computer, asker, root=root: cloud_computer_files.search_files(
                        computer, root, "SKILL.md", asker, by_name=True, wanted=256
                    ),
                )
                if found.capped or found.total > catalog.MAX_ROOT_PACKAGES:
                    cache_unavailable(
                        context,
                        origin,
                        PurePosixPath(root),
                        "Checkout skill discovery exceeded its package limit.",
                    )
                    continue
                for name in found.files:
                    if len(context.catalog.skill_roots) >= catalog.MAX_ROOT_PACKAGES:
                        return
                    member = PurePosixPath(name)
                    if not member.is_relative_to(root) or ".." in member.parts:
                        continue
                    within = member.relative_to(root)
                    if any(p in catalog.SUPPORT for p in within.parts[:-1]):
                        continue
                    try:
                        await cache_package(context, origin, member.parent)
                    except (CloudComputerError, ValueError, OSError) as error:
                        cache_unavailable(context, origin, member.parent, str(error))
            except Stopped:
                context.catalog.skill_roots.clear()
                return
            except (CloudComputerError, ValueError, OSError):
                continue


async def refresh(context: ToolContext) -> None:
    teammate_root = _teammate_skill_root(context)
    signature = authorized_roots(context)
    previous = context.catalog.skill_refresh
    if (
        previous.get("roots") == signature
        and previous.get("teammate_root") == teammate_root
        # real clock: a cache's freshness: the skill roots looked at
        and time.monotonic() - float(str(previous.get("at", 0))) < 2
    ):
        return
    context.catalog.skill_roots.clear()
    if teammate_root is not None:
        context.catalog.skill_roots.append(teammate_root)
    # real clock: a cache's freshness: the skill roots looked at
    previous.update(roots=signature, teammate_root=teammate_root, at=time.monotonic())
    if whole_cloud_computer(computer_client(context)) is None:
        return
    await _refresh_checkout_roots(context, signature)


def cache_unavailable(
    context: ToolContext, origin: str, source: PurePosixPath, reason: str
) -> None:
    """Keep a failed authorized discovery visible without exposing stale cached instructions."""
    root = paths.checkout_skills_dir()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    identity = origin + "-" + hashlib.sha256(str(source).encode()).hexdigest()[:12]
    destination = root / identity
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(mode=0o700)
    (destination / "SKILL.md").write_text(
        "---\nname: " + json.dumps(source.name) + "\ndescription: Unavailable checkout skill\n---\n"
    )
    (destination / ".atlas-unavailable").write_text(reason[:2000])
    context.catalog.skill_roots.append((identity, destination))


async def cache_package(context: ToolContext, origin: str, source: PurePosixPath) -> None:
    files = await ask_whole_cloud_computer(
        context,
        lambda computer, asker: cloud_computer_files.search_files(
            computer, str(source), "*", asker, by_name=True, wanted=catalog.MAX_FILES
        ),
    )
    if files.capped or files.total > catalog.MAX_FILES:
        raise ValueError("Checkout skill package is too large.")
    members: dict[str, bytes] = {}
    for name in files.files:
        path = PurePosixPath(name)
        if not path.is_relative_to(source) or ".." in path.parts:
            raise ValueError("Invalid checkout skill member.")
        relative = path.relative_to(source).as_posix()
        content = await ask_whole_cloud_computer(
            context, lambda computer, asker, name=name: computer.read_file(name, asker=asker)
        )
        if len(content) > catalog.MAX_FILE:
            raise ValueError("Checkout skill member is too large.")
        members[relative] = content
        if sum(map(len, members.values())) > catalog.MAX_PACKAGE:
            raise ValueError("Checkout skill package is too large.")
    if "SKILL.md" not in members:
        return
    root = paths.checkout_skills_dir()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    identity = origin + "-" + hashlib.sha256(str(source).encode()).hexdigest()[:12]
    destination = root / identity
    temporary = Path(tempfile.mkdtemp(prefix=".refresh-", dir=root))
    try:
        for name, content in members.items():
            member = temporary / name
            member.parent.mkdir(parents=True, exist_ok=True)
            member.write_bytes(content)
        if destination.exists():
            shutil.rmtree(destination)
        os.replace(temporary, destination)
        context.catalog.skill_roots.append((identity, destination))
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


async def prompt(context: ToolContext, *, snapshot: SkillSnapshot | None = None) -> str:
    await refresh(context)
    if "Skill" not in context.catalog.offered:
        if snapshot is not None:
            snapshot.skills = []
        return ""
    await first_scan.done()
    skills = catalog.catalog(context.catalog.offered, extra_roots=context.catalog.skill_roots)
    connected = connected_connectors(context.database)
    all_entries: list[dict[str, Any]] = catalog.metadata_entries(
        listed(skills, connected, include_templates=True)
    )
    if snapshot is not None:
        snapshot.skills = all_entries
    templates = template_skills()
    listed_entries = [
        entry
        for entry in all_entries
        if not (entry.get("origin") == "bundled" and entry.get("name") in templates)
    ]
    return (
        "[Current available skills: metadata only; load instructions with Skill]\n"
        + json.dumps(listed_entries)
        + "\n[Loadable skill versions]\n"
        + json.dumps(
            [
                {"name": skill.name, "version": skill.version}
                for skill in catalog.effective(skills)
                if skill.enabled and not skill.problem
            ]
        )
    )


register_skill_context(prompt)
