"""Bounded skill discovery and supporting-file reads from explicitly configured roots."""

import hashlib
import json
import os
import re
import sys
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import astuple, dataclass, replace
from pathlib import Path
from typing import Any, cast

import yaml

from atlas import config, no_follow, paths
from atlas.instruction_security import instruction_problem
from atlas.skills import security
from atlas.tool_names import current_names

MAX_FILE = 512 * 1024
MAX_PACKAGE = 8 * 1024 * 1024
MAX_FILES = 256
# Most skill packages looked for in one personal or checkout root; the bundled tree is unbounded.
MAX_ROOT_PACKAGES = 256
_SCANS_KEPT = 1024
SUPPORT = {"references", "scripts", "templates", "assets"}
OVERLAYS_DIR = "_overlays"
MAX_OVERLAY_BYTES = 16 * 1024
_OVERLAY_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}")


_SKIP_DIRS = frozenset(SUPPORT | {OVERLAYS_DIR})
_PATHS_BASE = Path(paths.__file__).parent
SHIPPED_BUNDLED_DIR = (
    _PATHS_BASE / "bundled_skills"
    if (_PATHS_BASE / "bundled_skills").exists()
    else _PATHS_BASE.parent / "skills"
)
_CATALOG_ID = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]
_BUNDLED_LOCK = threading.Lock()


_PLAYBOOK_KEYS = frozenset(
    {"default_schedule", "needs", "preferences", "never", "getting_started", "starts_enabled"}
)


@dataclass(frozen=True)
class PlaybookSpec:
    """Structured adoptable Playbook metadata declared in SKILL.md `playbook:` frontmatter."""

    default_schedule: str | None
    needs: tuple[str, ...]
    preferences: tuple[str, ...]
    never: tuple[str, ...]
    getting_started: str
    starts_enabled: bool = False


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
    include_tools: tuple[str, ...] = ()
    playbook: PlaybookSpec | None = None

    def view(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "origin": self.origin,
            "version": self.version,
            "enabled": self.enabled,
            "problem": self.problem,
        }


_YAML_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _safe_file_within(root: Path, resolved_root: Path, name: str) -> Path:
    relative = Path(name)
    if not name or relative.is_absolute() or ".." in relative.parts or "\\" in name:
        raise ValueError("Choose a relative file inside this skill.")
    current = root
    for component in relative.parts:
        current /= component
        if current.is_symlink():
            raise ValueError("Skill files cannot be symlinks.")
    if not current.is_file() or not current.resolve().is_relative_to(resolved_root):
        raise ValueError("This skill file is unavailable.")
    if current.stat().st_size > MAX_FILE:
        raise ValueError("This skill file exceeds the size limit.")
    return current


def safe_file(root: Path, name: str) -> Path:
    """Return a bounded regular member; reject traversal and symlinks at every component."""
    if root.is_symlink():
        raise ValueError("This skill file is unavailable.")
    return _safe_file_within(root, root.resolve(), name)


def members(root: Path) -> list[str]:
    if root.is_symlink():
        raise ValueError("This skill file is unavailable.")
    resolved_root = root.resolve()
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
            member = _safe_file_within(root, resolved_root, relative)
            size += member.stat().st_size
            result.append(relative)
            if len(result) > MAX_FILES or size > MAX_PACKAGE:
                raise ValueError("This skill package exceeds the size limit.")
    return result


def _lstat_no_symlink(path: str) -> os.stat_result:
    import stat

    try:
        st = os.lstat(path)
    except OSError as error:
        raise ValueError("This skill file is unavailable.") from error
    if stat.S_ISLNK(st.st_mode):
        raise ValueError("Skill files cannot be symlinks.")
    return st


def _check_member_fast(root: Path, name: str) -> None:
    import stat

    if not name or "\\" in name or name.startswith("/"):
        raise ValueError("Choose a relative file inside this skill.")
    parts = name.split("/")
    if any(part in ("", "..") for part in parts):
        raise ValueError("Choose a relative file inside this skill.")
    if os.path.islink(root):
        raise ValueError("This skill file is unavailable.")
    current = str(root)
    for part in parts[:-1]:
        current = os.path.join(current, part)
        _lstat_no_symlink(current)
    st = _lstat_no_symlink(os.path.join(current, parts[-1]))
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("This skill file is unavailable.")
    if st.st_size > MAX_FILE:
        raise ValueError("This skill file exceeds the size limit.")


def _read_package(root: Path) -> dict[str, bytes]:
    """Read every bounded regular member in one pass without redundant path resolutions."""
    if root.is_symlink():
        raise ValueError("This skill file is unavailable.")
    root_str = str(root)
    prefix_len = len(root_str) + 1
    files: dict[str, bytes] = {}
    total_size = 0
    for visited, (directory, folders, names) in enumerate(os.walk(root_str, followlinks=False), 1):
        if visited > MAX_FILES:
            raise ValueError("This skill package has too many folders.")
        folders[:] = sorted(
            f
            for f in folders
            if not f.startswith(".") and not os.path.islink(os.path.join(directory, f))
        )
        rel_dir = "" if directory == root_str else directory[prefix_len:].replace(os.sep, "/")
        for name in sorted(names):
            relative = f"{rel_dir}/{name}" if rel_dir else name
            content = read_member(root, relative)
            total_size += len(content)
            files[relative] = content
            if len(files) > MAX_FILES or total_size > MAX_PACKAGE:
                raise ValueError("This skill package exceeds the size limit.")
    return files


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
        data: Any = yaml.load(front, Loader=_YAML_LOADER)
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
    if "playbook" in document and document["playbook"] is not None:
        playbook_spec(document["playbook"])
    return document


def playbook_spec(value: object) -> PlaybookSpec | None:
    """Parse and strictly validate optional `playbook:` frontmatter into a PlaybookSpec."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("playbook frontmatter must be a YAML mapping.")
    raw = cast(dict[object, object], value)
    unknown = sorted(str(k) for k in raw if not isinstance(k, str) or k not in _PLAYBOOK_KEYS)
    if unknown:
        raise ValueError("playbook frontmatter has unknown fields: " + ", ".join(unknown))
    schedule_raw = raw.get("default_schedule")
    if schedule_raw is not None:
        if not isinstance(schedule_raw, str) or not schedule_raw.strip() or len(schedule_raw) > 120:
            raise ValueError("playbook.default_schedule must be a non-empty schedule string.")
        default_schedule: str | None = schedule_raw.strip()
    else:
        default_schedule = None
    needs = _playbook_list(raw.get("needs"), "needs", max_len=100)
    preferences = _playbook_list(raw.get("preferences"), "preferences", max_len=100)
    never = _playbook_list(raw.get("never"), "never", max_len=300)
    getting_started_raw = raw.get("getting_started", "")
    if not isinstance(getting_started_raw, str) or len(getting_started_raw) > 2000:
        raise ValueError("playbook.getting_started must be a bounded string.")
    starts_enabled_raw = raw.get("starts_enabled", False)
    if not isinstance(starts_enabled_raw, bool):
        raise ValueError("playbook.starts_enabled must be true or false.")
    return PlaybookSpec(
        default_schedule=default_schedule,
        needs=needs,
        preferences=preferences,
        never=never,
        getting_started=getting_started_raw.strip(),
        starts_enabled=starts_enabled_raw,
    )


def _playbook_list(value: object, field: str, *, max_len: int) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ValueError(f"playbook.{field} must be a list of non-empty strings.")
    items = cast(list[object], value)
    if len(items) > 32:
        raise ValueError(f"playbook.{field} may list at most 32 entries.")
    result: list[str] = []
    for entry in items:
        if not isinstance(entry, str) or not entry.strip() or len(entry) > max_len:
            raise ValueError(f"playbook.{field} entries must be non-empty strings.")
        result.append(entry.strip())
    return tuple(result)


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
    problem = skill.problem
    if offered is not None and (missing := current_names(skill.requires_tools) - offered):
        problem = "Missing tools: " + ", ".join(sorted(missing))
    enabled = skill.id not in blocked and "*" not in blocked
    if problem == skill.problem and enabled:
        return skill
    return replace(skill, problem=problem, enabled=enabled)


def _shipped_bundled(root: Path) -> list[Skill]:
    with _BUNDLED_LOCK:
        if (kept := _built.get(("bundled", root))) is not None:
            return kept[2]
        stamp = security.bundled_stamp(root, _SKIP_DIRS)
        raw = security.read_bundled_catalog(str(root), stamp, _CATALOG_ID) if stamp else None
        if raw is not None:
            try:
                cached: list[Skill] | None = [
                    security.decode_bundled(root, item, Skill, PlaybookSpec) for item in raw
                ]
            except (KeyError, TypeError, ValueError, IndexError):
                cached = None
            if cached is not None:
                for skill in cached:
                    security.admit_cached("bundled", skill.version, skill.problem)
                _built[("bundled", root)] = ((), 0.0, cached)
                return cached
        result = _listed("bundled", root)
        security.keep_bundled({skill.version for skill in result})
        if stamp is not None:
            encoded = [security.encode_bundled(root, astuple(s)) for s in result]
            security.write_bundled_catalog(str(root), stamp, _CATALOG_ID, encoded)
        _built[("bundled", root)] = ((), 0.0, result)
        return result


def _root_listed(origin: str, root: Path) -> list[Skill]:
    kept = _built.get((origin, root))
    if origin == "bundled" and root == SHIPPED_BUNDLED_DIR:
        return kept[2] if kept is not None else _shipped_bundled(root)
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
            homes = [key for key in _built if key[0] != "bundled"]
            for kept_root in homes or list(_built):
                del _built[kept_root]
        _built[(origin, root)] = (tree, now, result)
    return result


_built: dict[tuple[str, Path], tuple[tuple[object, ...], float, list[Skill]]] = {}
_BUNDLED_LOOKED_AT_EVERY = 5.0
_TREE_AT_MOST = 20_000


_ONE_LOOK: ContextVar[dict[Path, tuple[object, ...] | None] | None] = ContextVar(
    "skill_catalog_one_look", default=None
)


@contextmanager
def one_look() -> Generator[None]:
    """Every catalog inside shares one look over the skill folders, for a caller that builds
    many prompts at once. A skill changed inside may not be seen until the next look."""
    if _ONE_LOOK.get() is not None:
        yield
        return
    held = _ONE_LOOK.set({})
    try:
        yield
    finally:
        _ONE_LOOK.reset(held)


def _looked(root: Path) -> tuple[object, ...] | None:
    looks = _ONE_LOOK.get()
    if looks is None:
        return _tree(root)
    if root not in looks:
        looks[root] = _tree(root)
    return looks[root]


def _tree(root: Path) -> tuple[object, ...] | None:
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


class _Settling(Exception): ...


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
    result: list[Skill] = []
    if not root.is_dir() or root.is_symlink():
        return result
    visited = 0
    for directory, folders, names in os.walk(root, followlinks=False):
        visited += 1
        if visited > MAX_ROOT_PACKAGES * 4 and origin != "bundled":
            break
        folders[:] = sorted(
            f
            for f in folders
            if f not in SUPPORT
            and f != OVERLAYS_DIR
            and not f.startswith(".")
            and not (Path(directory) / f).is_symlink()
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
                _include_tools_of(data.get("include_tools")),
                _safe_playbook_spec(data.get("playbook")),
            )
        )
    return result


type _Scan = tuple[dict[str, Any], str, str | None]

_scans: dict[tuple[str, Path], tuple[tuple[object, ...], _Scan]] = {}
# File times move in coarse ticks, so a package changed this recently is read in full every time.
_SETTLING_NS = 2_000_000_000


def _scanned(origin: str, folder: Path) -> _Scan:
    seen = None if origin == "bundled" else _fingerprint(folder)
    kept = _scans.get((origin, folder)) if seen is not None else None
    if seen is not None and kept is not None and kept[0] == seen:
        return kept[1]
    data: dict[str, Any] = {}
    version, problem = "", None
    try:
        files = _read_package(folder)
        version = security.version(files)
        if "SKILL.md" not in files:
            raise ValueError("This skill's instruction file is unavailable.")
        instructions = files["SKILL.md"].decode("utf-8")
        data = parse(instructions)
        if origin.startswith("checkout-") and (folder / ".atlas-unavailable").exists():
            raise ValueError(read_member(folder, ".atlas-unavailable").decode())
        spec = playbook_spec(data.get("playbook"))
        playbook_text = (
            [
                spec.default_schedule or "",
                *spec.needs,
                *spec.preferences,
                *spec.never,
                spec.getting_started,
            ]
            if spec is not None
            else []
        )
        metadata = "\n".join(
            [
                data["name"],
                data["description"],
                *string_list(data.get("requires_tools", [])),
                *string_list(data.get("packages", [])),
                *_include_tools_of(data.get("include_tools")),
                *playbook_text,
            ]
        )
        if problem := instruction_problem(metadata):
            raise ValueError(problem)
        if problem := security.problem(files, origin=origin, digest=version):
            raise ValueError(problem)
    except (OSError, UnicodeError, ValueError) as error:
        problem = str(error)
    if seen is not None:
        if len(_scans) >= _SCANS_KEPT:
            _scans.clear()
        _scans[(origin, folder)] = (seen, (data, version, problem))
    return data, version, problem


def _fingerprint(folder: Path) -> tuple[object, ...] | None:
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


def overlay_path(skill_name: str) -> Path:
    """Return the per-profile overlay file path for `skill_name`, rejecting unsafe names."""
    if not _OVERLAY_NAME.fullmatch(skill_name):
        raise ValueError(
            "Choose a valid skill name containing letters, numbers, hyphens, or underscores."
        )
    return paths.skills_dir() / OVERLAYS_DIR / f"{skill_name}.md"


def overlay_problem(raw: bytes) -> str | None:
    """Return a refusal message when raw overlay bytes exceed bounds or fail security scanning."""
    if len(raw) > MAX_OVERLAY_BYTES:
        return "Skill overlay exceeds the size limit."
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        return "Security scan incomplete: unsupported overlay encoding."
    if refused := instruction_problem(text):
        return refused
    if refused := security.problem({"SKILL.md": raw}, origin="personal"):
        return refused
    return None


def load_overlay(skill_name: str) -> str | None:
    """Read and security-scan the per-profile overlay for `skill_name`, returning None if absent
    or unsafe."""
    import stat

    path = overlay_path(skill_name)
    root = paths.skills_dir()
    if root.is_symlink() or path.parent.is_symlink() or path.is_symlink():
        return None
    if not path.is_file():
        return None
    try:
        with os.fdopen(no_follow.open_within(root, f"{OVERLAYS_DIR}/{path.name}"), "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return None
            raw = stream.read(MAX_OVERLAY_BYTES + 1)
    except OSError:
        return None
    if overlay_problem(raw):
        return None
    text = raw.decode("utf-8").strip()
    return text or None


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
    content = files[file_path].decode("utf-8")
    if (
        file_path == "SKILL.md"
        and not inspection
        and _OVERLAY_NAME.fullmatch(skill.name)
        and (overlay := load_overlay(skill.name))
    ):
        content = f"{content}\n\n## Learned User Overlay\n\n{overlay}\n"
    return {
        **skill.view(),
        "content": content,
        "files": list(files),
    }


def snapshot(skill: Skill, *, inspection: bool = False) -> dict[str, bytes]:
    """Read bounded no-follow members and admit the exact bytes consumed by the caller."""
    files = _read_package(skill.directory)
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


def _safe_playbook_spec(value: object) -> PlaybookSpec | None:
    try:
        return playbook_spec(value)
    except ValueError:
        return None


def _include_tools_of(value: object) -> tuple[str, ...]:
    """Parse optional `include_tools` frontmatter (a space-separated string or YAML list of tool or
    namespace names) into a bounded, deduplicated tuple; malformed entries are ignored safely."""
    raw: list[str] = []
    if isinstance(value, str):
        raw.extend(value.split())
    elif isinstance(value, list):
        for item in cast(list[object], value):
            if isinstance(item, str):
                raw.extend(item.split())
    seen: list[str] = []
    added: set[str] = set()
    for entry in raw:
        cleaned = entry.strip()
        if not cleaned or len(cleaned) > 200 or cleaned.startswith("-") or cleaned in added:
            continue
        added.add(cleaned)
        seen.append(cleaned)
        if len(seen) >= 100:
            break
    return tuple(seen)


def read_member(root: Path, name: str) -> bytes:
    """Open every package component without following links, including concurrent changes."""
    if sys.platform == "win32":
        safe_file(root, name)
    else:
        _check_member_fast(root, name)
    with os.fdopen(no_follow.open_within(root, name), "rb") as stream:
        import stat

        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Choose a regular skill file.")
        content = stream.read(MAX_FILE + 1)
    if len(content) > MAX_FILE:
        raise ValueError("This skill file exceeds the size limit.")
    return content


def package_version(root: Path) -> str:
    return security.version(_read_package(root))


def cached_roots() -> list[tuple[str, Path]]:
    """Previously inspected checkout copies, for desktop inspection only, never task authority."""
    root = paths.checkout_skills_dir()
    if not root.is_dir():
        return []
    return [(p.name, p) for p in sorted(root.iterdir()) if p.is_dir() and not p.is_symlink()][:256]


def _build_metadata_entries(skills: list[Skill]) -> list[dict[str, Any]]:
    return [
        {
            "id": skill.id,
            "name": skill.name,
            "description": skill.description,
            "origin": skill.origin,
            "version": skill.version,
            **({"subagent_only": True} if skill.subagent_only else {}),
            **({"include_tools": list(skill.include_tools)} if skill.include_tools else {}),
        }
        for skill in effective(skills)
        if skill.enabled and not skill.problem
    ]


def metadata(skills: list[Skill]) -> str:
    """JSON-encoded `metadata_entries(skills)`."""
    return json.dumps(_build_metadata_entries(skills))


_DEFAULT_METADATA = metadata


def metadata_entries(skills: list[Skill]) -> list[dict[str, Any]]:
    """Every usable skill's entry with its whole description; the
    prompt's list (`instruction_parts.skill_list`) shortens only what its budget can't fit."""
    if metadata is not _DEFAULT_METADATA:
        return cast(list[dict[str, Any]], json.loads(metadata(skills)))
    return _build_metadata_entries(skills)
