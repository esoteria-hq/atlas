"""Bounded skill discovery and supporting-file reads from explicitly configured roots."""

import json
import os
import time
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, cast

import yaml

from atlas import config, paths
from atlas.instruction_security import instruction_problem
from atlas.skills import security
from atlas.tool_names import current_names

MAX_FILE = 512 * 1024
MAX_PACKAGE = 8 * 1024 * 1024
MAX_FILES = 256
# The most skill packages Atlas looks for in one personal or checkout root: its folder walk stops
# past four folders a package. The bundled tree Atlas ships is never bounded, and what the prompt
# lists is held only to its budget (`instruction_parts.skill_list`).
MAX_ROOT_PACKAGES = 256
# The most package scans kept between catalog builds before the cache starts again.
_SCANS_KEPT = 1024
SUPPORT = {"references", "scripts", "templates", "assets"}


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    description: str
    origin: str
    version: str
    enabled: bool
    problem: str | None
    directory: Path
    requires_tools: tuple[str, ...] = ()
    packages: tuple[str, ...] = ()
    # Listed only in a Subagent's prompt (frontmatter `subagent_only: true`); loads for any run.
    subagent_only: bool = False

    def view(self) -> dict[str, Any]:
        return {
            k: v
            for k, v in asdict(self).items()
            if k not in {"directory", "requires_tools", "packages", "subagent_only"}
        }


def safe_file(root: Path, name: str) -> Path:
    """Return a bounded regular member; reject traversal and symlinks at every component."""
    relative = Path(name)
    if not name or relative.is_absolute() or ".." in relative.parts or "\\" in name:
        raise ValueError("Choose a relative file inside this skill.")
    current = root
    for component in relative.parts:
        current /= component
        if current.is_symlink():
            raise ValueError("Skill files cannot be symlinks.")
    if (
        root.is_symlink()
        or not current.is_file()
        or not current.resolve().is_relative_to(root.resolve())
    ):
        raise ValueError("This skill file is unavailable.")
    if current.stat().st_size > MAX_FILE:
        raise ValueError("This skill file exceeds the size limit.")
    return current


def members(root: Path) -> list[str]:
    result: list[str] = []
    size = 0
    for visited, (directory, folders, names) in enumerate(os.walk(root, followlinks=False), 1):
        if visited > MAX_FILES:
            raise ValueError("This skill package has too many folders.")
        folders[:] = sorted(
            f for f in folders if not f.startswith(".") and not (Path(directory) / f).is_symlink()
        )
        for name in sorted(names):
            relative = (Path(directory) / name).relative_to(root).as_posix()
            member = safe_file(root, relative)
            size += member.stat().st_size
            result.append(relative)
            if len(result) > MAX_FILES or size > MAX_PACKAGE:
                raise ValueError("This skill package exceeds the size limit.")
    return result


def recipe(content: str) -> str:
    """A SKILL.md's text after its frontmatter; all of it when it has none."""
    text = content.lstrip("﻿").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return text
    _, separator, rest = text[4:].partition("\n---")
    return rest.partition("\n")[2].lstrip("\n") if separator else text


def parse(content: str) -> dict[str, Any]:
    text = content.lstrip("\ufeff").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        raise ValueError("SKILL.md needs name and description in YAML frontmatter.")
    front, separator, _ = text[4:].partition("\n---")
    if not separator:
        raise ValueError("SKILL.md frontmatter is not closed.")
    try:
        data: Any = yaml.safe_load(front)
    except yaml.YAMLError as error:
        raise ValueError("SKILL.md frontmatter is invalid YAML.") from error
    if (
        not isinstance(data, dict)
        or not isinstance(cast(dict[str, Any], data).get("name"), str)
        or not isinstance(cast(dict[str, Any], data).get("description"), str)
    ):
        raise ValueError("SKILL.md needs a name and description.")
    document = cast(dict[str, Any], data)
    if not document["name"].strip() or not document["description"].strip():
        raise ValueError("Skill name and description cannot be empty.")
    for field in ("requires_tools", "packages"):
        values = document.get(field, [])
        if (
            not isinstance(values, list)
            or len(cast(list[Any], values)) > 100
            or not all(
                isinstance(v, str) and len(v) <= 200 and not v.startswith("-")
                for v in cast(list[Any], values)
            )
        ):
            raise ValueError(field + " must be a bounded list of names or requirements.")
    if not isinstance(document.get("subagent_only", False), bool):
        raise ValueError("subagent_only must be true or false.")
    return document


def catalog(
    offered: frozenset[str] | None = None, *, extra_roots: list[tuple[str, Path]] | None = None
) -> list[Skill]:
    from atlas.skills.management import disabled

    roots = list(extra_roots or []) + [
        ("personal", paths.skills_dir()),
        ("bundled", paths.bundled_skills_dir()),
    ]
    roots += [(f"external-{i}", root) for i, root in enumerate(config.skill_roots())]
    blocked = disabled()
    offered = current_names(offered) if offered is not None else None
    return [
        _as_asked(skill, offered, blocked)
        for origin, root in roots
        for skill in _root_listed(origin, root)
    ]


def _as_asked(skill: Skill, offered: frozenset[str] | None, blocked: set[str]) -> Skill:
    """The listed skill as this ask sees it: missing a tool not `offered` (named as they are now),
    or switched off. A tool the skill names by an old name is the tool as it is named now
    (`atlas.tool_names`)."""
    problem = skill.problem
    if offered is not None and (missing := current_names(skill.requires_tools) - offered):
        problem = "Missing tools: " + ", ".join(sorted(missing))
    enabled = skill.id not in blocked and "*" not in blocked
    if problem == skill.problem and enabled:
        return skill
    return replace(skill, problem=problem, enabled=enabled)


def _root_listed(origin: str, root: Path) -> list[Skill]:
    """One root's skills, kept per root, whatever the tools offered or the skills switched off: a
    profile's own home, new for each profile, leaves the bundled tree they share as it was found."""
    kept = _built.get((origin, root))
    now = time.monotonic()  # real clock: a cache's freshness: the bundled skills' tree
    if origin == "bundled" and kept is not None and now - kept[1] < _BUNDLED_LOOKED_AT_EVERY:
        return kept[2]
    tree = _looked(root)
    if tree is not None and kept is not None and kept[0] == tree:
        _built[(origin, root)] = (tree, now, kept[2])
        return kept[2]
    result = _listed(origin, root)
    if origin == "bundled":
        security.keep_bundled({skill.version for skill in result})
    if tree is not None:
        if len(_built) >= 64:
            # The homes go; the bundled tree they all share stays listed.
            homes = [key for key in _built if key[0] != "bundled"]
            for kept_root in homes or list(_built):
                del _built[kept_root]
        _built[(origin, root)] = (tree, now, result)
    return result


# Each root's last listing, with the tree it was built from and when that tree was last looked at:
# an unchanged tree is the same listing, found in one look over the tree rather than a look over
# it and another over each package.
_built: dict[tuple[str, Path], tuple[tuple[object, ...], float, list[Skill]]] = {}
# The bundled tree changes only with a release or a developer's edit, and looking over its
# thousands of files took most of a chat turn: it is looked at again at most this often (seconds).
_BUNDLED_LOOKED_AT_EVERY = 5.0
# Past this many entries under a root, its listing is built again every time.
_TREE_AT_MOST = 20_000


# The trees looked at inside `one_look`, by their root; None outside one.
_ONE_LOOK: ContextVar[dict[Path, tuple[object, ...] | None] | None] = ContextVar(
    "skill_catalog_one_look", default=None
)


@contextmanager
def one_look() -> Generator[None]:
    """Every catalog inside shares one look over the skill folders, for a caller that builds
    many prompts at once (Forget everything rebuilding every session's: a look over a root is
    milliseconds, and 1,000 sessions took 35 s). A skill changed inside may not be seen until the
    next look."""
    if _ONE_LOOK.get() is not None:
        yield
        return
    held = _ONE_LOOK.set({})
    try:
        yield
    finally:
        _ONE_LOOK.reset(held)


def _looked(root: Path) -> tuple[object, ...] | None:
    """The tree under `root` (`_tree`), looked at once inside `one_look`."""
    looks = _ONE_LOOK.get()
    if looks is None:
        return _tree(root)
    if root not in looks:
        looks[root] = _tree(root)
    return looks[root]


def _tree(root: Path) -> tuple[object, ...] | None:
    """Every entry under the root as it is, links not followed, as `_fingerprint` sees each
    package; None past `_TREE_AT_MOST`, while anything is settling, or if it can't be looked at."""
    settled = time.time_ns() - _SETTLING_NS
    try:
        entries: list[object] = [_entry(str(root), settled)]
        if not os.path.isdir(root) or os.path.islink(root):
            return tuple(entries)
        for directory, folders, names in os.walk(root, followlinks=False):
            entries.extend(_entry(os.path.join(directory, name), settled) for name in folders)
            entries.extend(_entry(os.path.join(directory, name), settled) for name in names)
            if len(entries) > _TREE_AT_MOST:
                return None
    except (OSError, _Settling):
        return None
    return tuple(entries)


class _Settling(Exception):
    """An entry changed within `_SETTLING_NS`."""


def _entry(path: str, settled: int) -> tuple[object, ...]:
    try:
        status = os.lstat(path)
    except FileNotFoundError:
        return (path,)
    if max(status.st_mtime_ns, status.st_ctime_ns) > settled:
        raise _Settling
    return (
        path,
        status.st_mode,
        status.st_ino,
        status.st_size,
        status.st_mtime_ns,
        status.st_ctime_ns,
    )


def _listed(origin: str, root: Path) -> list[Skill]:
    """The root's skills as scanned, each enabled, before any ask's tools or switches."""
    result: list[Skill] = []
    if not root.is_dir() or root.is_symlink():
        return result
    visited = 0
    for directory, folders, names in os.walk(root, followlinks=False):
        visited += 1
        # Atlas ships the bundled tree, so only the others are bounded.
        if visited > MAX_ROOT_PACKAGES * 4 and origin != "bundled":
            break
        folders[:] = sorted(
            f
            for f in folders
            if f not in SUPPORT and not f.startswith(".") and not (Path(directory) / f).is_symlink()
        )
        if "SKILL.md" not in names:
            continue
        folder = Path(directory)
        identity = f"{origin}:{folder.relative_to(root).as_posix()}"
        data, version, problem = _scanned(origin, folder)
        result.append(
            Skill(
                identity,
                str(data.get("name", folder.name)),
                str(data.get("description", "Invalid skill package")),
                origin,
                version,
                True,
                problem,
                folder,
                string_list(data.get("requires_tools", [])),
                string_list(data.get("packages", [])),
                data.get("subagent_only") is True,
            )
        )
    return result


type _Scan = tuple[dict[str, Any], str, str | None]

# Each package's last scan, with the fingerprint it was made at. The catalog is built for every
# model request, and reading and hashing every bundled file each time took half a second.
_scans: dict[tuple[str, Path], tuple[tuple[object, ...], _Scan]] = {}
# File times move in coarse ticks, so a second same-size write in the tick of the first leaves
# the fingerprint as it was: a package changed this recently is read in full every time.
_SETTLING_NS = 2_000_000_000


def _scanned(origin: str, folder: Path) -> _Scan:
    """The package's frontmatter, version and problem, read again only once its fingerprint
    changes."""
    seen = _fingerprint(folder)
    kept = _scans.get((origin, folder))
    if seen is not None and kept is not None and kept[0] == seen:
        return kept[1]
    data: dict[str, Any] = {}
    version, problem = "", None
    try:
        files = {name: read_member(folder, name) for name in members(folder)}
        version = security.version(files)
        if "SKILL.md" not in files:
            raise ValueError("This skill's instruction file is unavailable.")
        instructions = files["SKILL.md"].decode("utf-8")
        data = parse(instructions)
        if origin.startswith("checkout-") and (folder / ".atlas-unavailable").exists():
            raise ValueError(read_member(folder, ".atlas-unavailable").decode())
        # YAML escapes are decoded before these fields become model-visible instructions.
        metadata = "\n".join(
            [
                data["name"],
                data["description"],
                *string_list(data.get("requires_tools", [])),
                *string_list(data.get("packages", [])),
            ]
        )
        if problem := instruction_problem(metadata):
            raise ValueError(problem)
        if problem := security.problem(files, origin=origin):
            raise ValueError(problem)
    except (OSError, UnicodeError, ValueError) as error:
        problem = str(error)
    if seen is not None:
        if len(_scans) >= _SCANS_KEPT:
            _scans.clear()
        _scans[(origin, folder)] = (seen, (data, version, problem))
    return data, version, problem


def _fingerprint(folder: Path) -> tuple[object, ...] | None:
    """Every entry under the package as it is, links not followed: any write, replacement, link
    or new file changes its inode, size or change time. None past the package's bounds, while it
    is settling, or if it changed while being looked at, so the full scan runs and reports it."""
    settled = time.time_ns() - _SETTLING_NS
    entries: list[object] = []
    try:
        for directory, folders, names in os.walk(folder, followlinks=False):
            for name in [".", *sorted(folders), *sorted(names)]:
                path = os.path.join(directory, name)
                stat = os.lstat(path)
                if max(stat.st_mtime_ns, stat.st_ctime_ns) > settled:
                    return None
                entries.append(
                    (
                        path,
                        stat.st_mode,
                        stat.st_ino,
                        stat.st_size,
                        stat.st_mtime_ns,
                        stat.st_ctime_ns,
                    )
                )
            if len(entries) > MAX_FILES * 2:
                return None
    except OSError:
        return None
    return tuple(entries)


def effective(skills: list[Skill]) -> list[Skill]:
    """Select each name's highest tier, retaining collisions and unavailable overrides."""

    def tier(skill: Skill) -> int:
        if skill.origin.startswith("checkout-"):
            return 0
        return 1 if skill.origin == "personal" else 2

    winners: dict[str, int] = {}
    for skill in skills:
        winners[skill.name] = min(winners.get(skill.name, 2), tier(skill))
    return [skill for skill in skills if tier(skill) == winners[skill.name]]


def resolve(
    name: str,
    offered: frozenset[str] | None = None,
    *,
    inspection: bool = False,
    extra_roots: list[tuple[str, Path]] | None = None,
) -> Skill:
    skills = catalog(offered, extra_roots=extra_roots)
    exact = [s for s in skills if s.id == name]
    matches = exact or [s for s in skills if s.name == name]
    if not exact:
        matches = effective(matches)
    if len(matches) != 1:
        raise ValueError(
            "Choose a skill by its source-qualified id: " + ", ".join(s.id for s in matches)
            if matches
            else "No such skill. Search for one with Skill(query=…)."
        )
    skill = matches[0]
    if not inspection and (not skill.enabled or skill.problem):
        raise ValueError(skill.problem or "This skill is disabled.")
    return skill


def load(
    name: str,
    file_path: str = "SKILL.md",
    offered: frozenset[str] | None = None,
    *,
    inspection: bool = False,
    extra_roots: list[tuple[str, Path]] | None = None,
) -> dict[str, Any]:
    skill = resolve(name, offered, inspection=inspection, extra_roots=extra_roots)
    safe_file(skill.directory, file_path)
    files = snapshot(skill, inspection=inspection)
    if file_path not in files:
        raise ValueError("Choose a member inside this skill package.")
    content = files[file_path]
    return {
        **skill.view(),
        "content": content.decode("utf-8"),
        "files": list(files),
    }


def snapshot(skill: Skill, *, inspection: bool = False) -> dict[str, bytes]:
    """Read bounded no-follow members and admit the exact bytes consumed by the caller."""
    files = {name: read_member(skill.directory, name) for name in members(skill.directory)}
    if not inspection:
        if refused := security.problem(files, origin=skill.origin):
            raise ValueError(refused)
        if security.version(files) != skill.version:
            raise ValueError("The skill changed while loading. Inspect its current version.")
    return files


def string_list(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(v for v in cast(list[object], value) if isinstance(v, str))[:100]


def read_member(root: Path, name: str) -> bytes:
    """Open every package component without following links, including concurrent changes."""
    safe_file(root, name)
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parts = Path(name).parts
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        child = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptor)
        with os.fdopen(child, "rb") as stream:
            import stat

            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("Choose a regular skill file.")
            content = stream.read(MAX_FILE + 1)
        if len(content) > MAX_FILE:
            raise ValueError("This skill file exceeds the size limit.")
        return content
    finally:
        os.close(descriptor)


def package_version(root: Path) -> str:
    return security.version({name: read_member(root, name) for name in members(root)})


def cached_roots() -> list[tuple[str, Path]]:
    """Previously inspected checkout copies, for desktop inspection only, never task authority."""
    root = paths.checkout_skills_dir()
    if not root.is_dir():
        return []
    return [(p.name, p) for p in sorted(root.iterdir()) if p.is_dir() and not p.is_symlink()][:256]


def metadata(skills: list[Skill]) -> str:
    """Every usable skill's entry with its whole description, as Grok Bot lists them; the
    prompt's list (`instruction_parts.skill_list`) shortens only what its budget can't fit."""
    return json.dumps(
        [
            {
                "id": skill.id,
                "name": skill.name,
                "description": skill.description,
                "origin": skill.origin,
                "version": skill.version,
                **({"subagent_only": True} if skill.subagent_only else {}),
            }
            for skill in effective(skills)
            if skill.enabled and not skill.problem
        ]
    )
