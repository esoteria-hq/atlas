"""Atomic personal skill imports and profile-owned enable/disable state."""

import base64
import hashlib
import json
import os
import re
import shutil
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Literal, cast

from atlas import file_locks, paths
from atlas.instruction_security import instruction_problem
from atlas.skills import history, security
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
    read_member,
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


def _validate_member_path(name: str) -> None:
    relative = Path(name)
    if (
        not name
        or not relative.parts
        or relative.is_absolute()
        or ".." in relative.parts
        or "\\" in name
        or name.startswith(".")
        or any(part.startswith(".") for part in relative.parts)
    ):
        raise ValueError("Skill package files must have safe relative names.")


def _read_existing_files(target: Path) -> dict[str, bytes]:
    if not target.exists():
        return {}
    return {member: read_member(target, member) for member in members(target)}


def _write_staged_members(
    temporary: Path,
    decoded: dict[str, bytes],
    data: dict[str, Any],
    *,
    allow_quarantined: bool,
) -> None:
    for member, content in decoded.items():
        destination = temporary / member
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        os.chmod(destination, 0o600)
    members(temporary)
    if allow_quarantined:
        return
    if problem := instruction_problem(_metadata_text(data)):
        raise ValueError(problem)
    if problem := security.problem(decoded, origin="personal"):
        raise ValueError(problem)


def _swap_skill_folder(
    name: str,
    decoded: dict[str, bytes],
    *,
    allow_quarantined: bool,
) -> dict[str, bytes] | None:
    """Validate and atomically replace `paths.skills_dir() / name` under `lock()`."""
    data = parse(decoded["SKILL.md"].decode("utf-8"))
    if str(data["name"]) != name:
        raise ValueError("Keep the skill name in SKILL.md matching its folder.")
    if len(decoded) > MAX_FILES or sum(map(len, decoded.values())) > MAX_PACKAGE:
        raise ValueError("This skill package exceeds the size limit.")
    target = paths.skills_dir() / name
    if target.is_symlink():
        raise ValueError("A skill directory cannot be a symlink.")
    before = _read_existing_files(target) if target.exists() else None
    temporary = Path(tempfile.mkdtemp(prefix=".import-", dir=paths.skills_dir()))
    backup = paths.skills_dir() / (".old-" + name)
    try:
        _write_staged_members(temporary, decoded, data, allow_quarantined=allow_quarantined)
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
    return before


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
    for member_name, encoded in files.items():
        _validate_member_path(member_name)
        try:
            content = base64.b64decode(encoded, validate=True)
        except ValueError as error:
            raise ValueError("Skill members need valid base64 bytes.") from error
        if len(content) > MAX_FILE:
            raise ValueError("This skill file exceeds the size limit.")
        decoded[member_name] = content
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
        before = _swap_skill_folder(name, decoded, allow_quarantined=allow_quarantined)
        line = "Created skill" if before is None else "Updated skill package"
        history.record_change(name, line=line, before=before, after=decoded)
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
        history.clear_history(skill.name)


@dataclass(frozen=True)
class FileSaved:
    id: str
    file_path: str
    version: str
    revision_id: str
    sha256: str | None = None
    status: Literal["saved"] = "saved"


@dataclass(frozen=True)
class FileStale:
    id: str
    file_path: str
    reason: str
    sha256: str | None = None
    status: Literal["stale"] = "stale"


@dataclass(frozen=True)
class FileRefused:
    id: str
    file_path: str
    reason: str
    status: Literal["refused"] = "refused"


type FileWriteOutcome = FileSaved | FileStale | FileRefused


@dataclass(frozen=True)
class FileWriteSpec:
    content: str | None = None
    content_base64: str | None = None
    opened_sha256: str | None = None
    summary: str | None = None


def _is_editable_file(path: str, raw: bytes) -> bool:
    if PurePosixPath(path).suffix.lower() in security.DATA_SUFFIXES or b"\x00" in raw:
        return False
    try:
        raw.decode("utf-8")
    except UnicodeError:
        return False
    return True


def read_skill_file(identity: str, file_path: str = "SKILL.md") -> dict[str, Any]:
    """Read one file plus folder metadata for a skill without starting any computer."""
    from atlas.skills import catalog

    skill = catalog.resolve(identity, inspection=True, extra_roots=cached_roots())
    files = catalog.snapshot(skill, inspection=True)
    if file_path not in files:
        raise ValueError("Choose a member inside this skill package.")
    raw = files[file_path]
    editable = _is_editable_file(file_path, raw)
    entries = [
        {"path": p, "size_bytes": len(b), "editable": _is_editable_file(p, b)}
        for p, b in sorted(files.items())
    ]
    return {
        "id": skill.id,
        "name": skill.name,
        "origin": skill.origin,
        "version": skill.version,
        "file_path": file_path,
        "editable": editable,
        "content": raw.decode("utf-8") if editable else None,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "size_bytes": len(raw),
        "files": entries,
        "total_bytes": sum(len(b) for b in files.values()),
        "max_file_bytes": MAX_FILE,
        "max_package_bytes": MAX_PACKAGE,
    }


def _personal_skill_name(identity: str) -> str | None:
    if not identity.startswith("personal:"):
        return None
    name = identity.removeprefix("personal:")
    return name if SKILL_NAME.fullmatch(name) else None


def _decode_write_payload(content: str | None, content_base64: str | None) -> bytes:
    if (content is None) == (content_base64 is None):
        raise ValueError("Provide either text content or base64 file bytes.")
    if content is not None:
        return content.encode("utf-8")
    try:
        return base64.b64decode(content_base64 or "", validate=True)
    except ValueError as error:
        raise ValueError("Skill file bytes must be valid base64.") from error


def _check_opened_sha(
    existing: dict[str, bytes],
    file_path: str,
    opened_sha256: str | None,
) -> tuple[str | None, str | None]:
    """Return `(reason, current_sha)` when a stale conflict exists, else `(None, None)`."""
    if file_path in existing:
        current_sha = hashlib.sha256(existing[file_path]).hexdigest()
        if opened_sha256 is None:
            return ("A file with that path already exists.", current_sha)
        if opened_sha256 != current_sha:
            return ("This file changed while you had it open.", current_sha)
        return (None, None)
    if opened_sha256 is not None:
        return ("This file was removed while you had it open.", None)
    return (None, None)


def _validate_write_input(
    identity: str,
    file_path: str,
    spec: FileWriteSpec,
) -> tuple[str, bytes] | FileRefused:
    name = _personal_skill_name(identity)
    if name is None:
        return FileRefused(
            id=identity,
            file_path=file_path,
            reason="Only personal skills can be edited.",
        )
    try:
        _validate_member_path(file_path)
        raw = _decode_write_payload(spec.content, spec.content_base64)
        if len(raw) > MAX_FILE:
            raise ValueError("This skill file exceeds the size limit.")
    except ValueError as error:
        return FileRefused(id=identity, file_path=file_path, reason=str(error))
    return name, raw


def write_skill_file(
    identity: str,
    file_path: str,
    spec: FileWriteSpec,
) -> FileWriteOutcome:
    """Create or update one file in a personal skill with `opened_sha256` conflict protection."""
    validated = _validate_write_input(identity, file_path, spec)
    if isinstance(validated, FileRefused):
        return validated
    name, raw = validated

    with lock():
        target = paths.skills_dir() / name
        if target.is_symlink() or not target.is_dir():
            return FileRefused(id=identity, file_path=file_path, reason="No such personal skill.")
        existing = _read_existing_files(target)
        conflict, current_sha = _check_opened_sha(existing, file_path, spec.opened_sha256)
        if conflict is not None:
            return FileStale(
                id=identity,
                file_path=file_path,
                sha256=current_sha,
                reason=conflict,
            )
        updated = {**existing, file_path: raw}
        try:
            before = _swap_skill_folder(name, updated, allow_quarantined=False)
        except (ValueError, UnicodeError, OSError) as error:
            return FileRefused(id=identity, file_path=file_path, reason=str(error))
        default_line = f"Added {file_path}" if file_path not in existing else f"Updated {file_path}"
        rev = history.record_change(
            name,
            line=(spec.summary or "").strip() or default_line,
            before=before,
            after=updated,
        )
        return FileSaved(
            id=identity,
            file_path=file_path,
            sha256=hashlib.sha256(raw).hexdigest(),
            version=security.version(updated),
            revision_id=rev.id,
        )


def _validate_delete_input(identity: str, file_path: str) -> str | FileRefused:
    name = _personal_skill_name(identity)
    if name is None:
        return FileRefused(
            id=identity, file_path=file_path, reason="Only personal skills can be edited."
        )
    if file_path == "SKILL.md":
        return FileRefused(
            id=identity,
            file_path=file_path,
            reason="SKILL.md cannot be removed. Use Remove skill to delete the skill.",
        )
    try:
        _validate_member_path(file_path)
    except ValueError as error:
        return FileRefused(id=identity, file_path=file_path, reason=str(error))
    return name


def _check_delete_conflict(
    existing: dict[str, bytes],
    identity: str,
    file_path: str,
    opened_sha256: str | None,
) -> FileStale | None:
    if file_path not in existing:
        return FileStale(id=identity, file_path=file_path, reason="This file was already removed.")
    if opened_sha256 is not None:
        current_sha = hashlib.sha256(existing[file_path]).hexdigest()
        if opened_sha256 != current_sha:
            return FileStale(
                id=identity,
                file_path=file_path,
                sha256=current_sha,
                reason="This file changed while you had it open.",
            )
    return None


def delete_skill_file(
    identity: str,
    file_path: str,
    *,
    opened_sha256: str | None = None,
    summary: str | None = None,
) -> FileWriteOutcome:
    """Remove a supporting file from a personal skill and record a history snapshot."""
    name = _validate_delete_input(identity, file_path)
    if isinstance(name, FileRefused):
        return name

    with lock():
        target = paths.skills_dir() / name
        if target.is_symlink() or not target.is_dir():
            return FileRefused(id=identity, file_path=file_path, reason="No such personal skill.")
        existing = _read_existing_files(target)
        if stale := _check_delete_conflict(existing, identity, file_path, opened_sha256):
            return stale
        updated = {k: v for k, v in existing.items() if k != file_path}
        try:
            before = _swap_skill_folder(name, updated, allow_quarantined=False)
        except (ValueError, UnicodeError, OSError) as error:
            return FileRefused(id=identity, file_path=file_path, reason=str(error))
        rev = history.record_change(
            name,
            line=(summary or "").strip() or f"Removed {file_path}",
            before=before,
            after=updated,
        )
        return FileSaved(
            id=identity,
            file_path=file_path,
            version=security.version(updated),
            revision_id=rev.id,
        )


def list_history(identity: str) -> list[dict[str, Any]]:
    name = _personal_skill_name(identity)
    if name is None:
        return []
    return [rev.view() for rev in history.list_revisions(name)]


def rollback_skill(identity: str, revision_id: str) -> dict[str, Any]:
    """Restore a personal skill's folder to how it looked before `revision_id`."""
    name = _personal_skill_name(identity)
    if name is None:
        raise ValueError("Only personal skills have rollback history.")
    with lock():
        target = paths.skills_dir() / name
        if target.is_symlink() or not target.is_dir():
            raise ValueError("No such personal skill.")
        revision, restored_files = history.load_snapshot(name, revision_id)
        if "SKILL.md" not in restored_files:
            raise ValueError("The snapshot is missing SKILL.md.")
        before = _swap_skill_folder(name, restored_files, allow_quarantined=False)
        new_rev = history.record_change(
            name,
            line=f"Rolled back before: {revision.line}",
            before=before,
            after=restored_files,
        )
        return {
            "id": identity,
            "version": security.version(restored_files),
            "revision_id": new_rev.id,
            "restored_paths": list(new_rev.paths),
        }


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
