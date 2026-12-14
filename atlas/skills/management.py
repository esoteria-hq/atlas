"""Atomic personal skill imports and profile-owned enable/disable state."""

import base64
import json
import os
import re
import shutil
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

from atlas import file_locks, paths
from atlas.instruction_security import instruction_problem
from atlas.skills import security
from atlas.skills.catalog import (
    MAX_FILE,
    MAX_FILES,
    MAX_OVERLAY_BYTES,
    MAX_PACKAGE,
    OVERLAYS_DIR,
    cached_roots,
    load_overlay,
    members,
    overlay_path,
    overlay_problem,
    package_version,
    parse,
    playbook_spec,
    string_list,
)

_NAME_LIMIT = 100
# A personal skill's folder name, which is also its frontmatter `name`.
SKILL_NAME = re.compile(rf"[a-z0-9][a-z0-9-]{{0,{_NAME_LIMIT - 1}}}")


def saved_name(name: str) -> str:
    """`name` in its valid form: lowercase, each run of other characters one hyphen, no hyphen at
    either end, cut to the limit. Raises ValueError when nothing is left."""
    form = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:_NAME_LIMIT].rstrip("-")
    if not form:
        raise ValueError("A skill name needs at least one letter or number.")
    return form


def with_frontmatter_name(skill_md: str, name: str) -> str:
    """`skill_md` with its frontmatter `name` set to `name`, every other key and line kept."""
    text = skill_md.lstrip("\ufeff").replace("\r\n", "\n")
    front, separator, rest = text[4:].partition("\n---")
    renamed = re.sub(r"(?m)^name:.*$", lambda _: "name: " + name, front, count=1)
    result = "---\n" + renamed + separator + rest
    if parse(result).get("name") != name:
        raise ValueError("Write the skill's name on one line of its frontmatter.")
    return result


@contextmanager
def lock() -> Generator[None]:
    root = paths.skills_dir()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with file_locks.held(root / ".lock"):
        for backup in root.glob(".old-*"):
            target = root / backup.name.removeprefix(".old-")
            if backup.is_symlink():
                raise ValueError("A skill backup cannot be a symlink.")
            if target.exists():
                shutil.rmtree(backup)
            else:
                os.replace(backup, target)
        yield


def disabled() -> set[str]:
    try:
        data = json.loads(paths.skills_state_file().read_text())
        return set(cast(list[str], data)) if isinstance(data, list) else set()
    except FileNotFoundError:
        return set()
    except (ValueError, OSError):
        return {"*"}


def set_enabled(identity: str, enabled: bool) -> None:
    from atlas.skills.catalog import catalog

    if not any(s.id == identity for s in catalog(extra_roots=cached_roots())):
        raise ValueError("No such skill.")
    with lock():
        state = disabled()
        if enabled:
            state.discard(identity)
        else:
            state.add(identity)
        destination = paths.skills_state_file()
        temporary = destination.with_suffix(".partial")
        temporary.write_text(json.dumps(sorted(state)))
        os.chmod(temporary, 0o600)
        os.replace(temporary, destination)


def install(
    files: dict[str, str],
    *,
    expected_version: str | None = None,
    allow_quarantined: bool = False,
) -> str:
    """Import base64 members; replacement needs the inspected version and is atomic."""
    if "SKILL.md" not in files or len(files) > MAX_FILES:
        raise ValueError("Provide SKILL.md and a bounded skill package.")
    decoded: dict[str, bytes] = {}
    for name, encoded in files.items():
        relative = Path(name)
        if (
            not name
            or not relative.parts
            or relative.is_absolute()
            or ".." in relative.parts
            or "\\" in name
            or name.startswith(".")
        ):
            raise ValueError("Skill package files must have safe relative names.")
        try:
            content = base64.b64decode(encoded, validate=True)
        except ValueError as error:
            raise ValueError("Skill members need valid base64 bytes.") from error
        if len(content) > MAX_FILE:
            raise ValueError("This skill file exceeds the size limit.")
        decoded[name] = content
    if sum(map(len, decoded.values())) > MAX_PACKAGE:
        raise ValueError("This skill package exceeds the size limit.")
    data = parse(decoded["SKILL.md"].decode("utf-8"))
    name = str(data["name"])
    if not SKILL_NAME.fullmatch(name):
        raise ValueError("Use a skill name with lowercase letters, numbers and hyphens.")
    with lock():
        target = paths.skills_dir() / name
        if target.is_symlink():
            raise ValueError("A skill directory cannot be a symlink.")
        if expected_version and not target.exists():
            raise ValueError("The inspected skill is no longer present.")
        if target.exists():
            current = package_version(target)
            if not expected_version or current != expected_version:
                raise ValueError(
                    "This skill exists or changed. Inspect its version before replacing it."
                )
        temporary = Path(tempfile.mkdtemp(prefix=".import-", dir=paths.skills_dir()))
        backup = paths.skills_dir() / (".old-" + name)
        try:
            for member, content in decoded.items():
                destination = temporary / member
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(content)
                os.chmod(destination, 0o600)
            members(temporary)
            if not allow_quarantined:
                if problem := instruction_problem(_metadata_text(data)):
                    raise ValueError(problem)
                if problem := security.problem(decoded, origin="personal"):
                    raise ValueError(problem)
            if target.exists():
                os.replace(target, backup)
            try:
                os.replace(temporary, target)
            except BaseException:
                if backup.exists():
                    os.replace(backup, target)
                raise
            if backup.exists():
                shutil.rmtree(backup)
        finally:
            shutil.rmtree(temporary, ignore_errors=True)
    return "personal:" + name


def _metadata_text(data: dict[str, Any]) -> str:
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
    include_tools = data.get("include_tools")
    include_text = (
        [include_tools] if isinstance(include_tools, str) else list(string_list(include_tools))
    )
    return "\n".join(
        [
            str(data["name"]),
            str(data["description"]),
            *string_list(data.get("requires_tools", [])),
            *string_list(data.get("packages", [])),
            *include_text,
            *playbook_text,
        ]
    )


def remove(identity: str, *, expected_version: str | None = None) -> None:
    from atlas.skills.catalog import catalog

    skill = next((s for s in catalog(extra_roots=cached_roots()) if s.id == identity), None)
    if skill is None:
        raise ValueError("No such skill.")
    if skill.origin != "personal":
        set_enabled(identity, False)
        return
    with lock():
        if expected_version is not None and package_version(skill.directory) != expected_version:
            raise ValueError("The personal skill changed; inspect it before resetting.")
        if skill.directory == paths.skills_dir():
            (skill.directory / "SKILL.md").unlink()
        else:
            shutil.rmtree(skill.directory)


def _validated_overlay_bytes(content: str) -> bytes:
    raw_input = content.encode("utf-8")
    if len(raw_input) > MAX_OVERLAY_BYTES:
        raise ValueError("Skill overlay exceeds the size limit.")
    if problem := overlay_problem(raw_input):
        raise ValueError(problem)
    cleaned = content.strip()
    if not cleaned:
        raise ValueError("Skill overlay content cannot be empty.")
    payload = (cleaned + "\n").encode("utf-8")
    if len(payload) > MAX_OVERLAY_BYTES:
        payload = cleaned.encode("utf-8")
    if problem := overlay_problem(payload):
        raise ValueError(problem)
    return payload


def _check_overlay_links(target: Path) -> None:
    if paths.skills_dir().is_symlink():
        raise ValueError("Skill directory cannot be a symlink.")
    if target.parent.is_symlink():
        raise ValueError("Skill overlay directory cannot be a symlink.")
    if target.is_symlink():
        raise ValueError("Skill overlay file cannot be a symlink.")


def _write_overlay_atomic(target: Path, payload: bytes) -> None:
    if target.exists() and not target.is_file():
        raise ValueError("Skill overlay path is not a regular file.")
    fd, tmp_name = tempfile.mkstemp(prefix=".overlay-", suffix=".tmp", dir=target.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
        os.chmod(tmp_path, 0o600)
        if target.is_symlink():
            raise ValueError("Skill overlay file cannot be a symlink.")
        os.replace(tmp_path, target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def save_overlay(skill_name: str, content: str) -> Path:
    """Validate, security-scan, and atomically write a per-profile overlay for `skill_name`."""
    target = overlay_path(skill_name)
    payload = _validated_overlay_bytes(content)
    _check_overlay_links(target)
    with lock():
        _check_overlay_links(target)
        overlays_dir = target.parent
        if overlays_dir.exists() and not overlays_dir.is_dir():
            raise ValueError("Skill overlay path is not a directory.")
        overlays_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        _write_overlay_atomic(target, payload)
    return target


def remove_overlay(skill_name: str) -> bool:
    """Remove the per-profile overlay for `skill_name`, refusing symlinks."""
    target = overlay_path(skill_name)
    _check_overlay_links(target)
    if not paths.skills_dir().exists() or not target.parent.exists():
        return False
    with lock():
        _check_overlay_links(target)
        if not target.exists():
            return False
        if not target.is_file():
            raise ValueError("Skill overlay path is not a regular file.")
        target.unlink()
        return True


def list_overlays() -> dict[str, str]:
    """Return `{skill_name: text}` for every valid per-profile overlay."""
    root = paths.skills_dir()
    overlays_dir = root / OVERLAYS_DIR
    if root.is_symlink() or overlays_dir.is_symlink() or not overlays_dir.is_dir():
        return {}
    result: dict[str, str] = {}
    for entry in sorted(overlays_dir.iterdir()):
        if entry.is_symlink() or not entry.is_file() or entry.suffix != ".md":
            continue
        name = entry.stem
        try:
            text = load_overlay(name)
        except ValueError:
            continue
        if text is not None:
            result[name] = text
    return result
