"""Versioned edit history and rollback snapshots for personal skill folders."""

from __future__ import annotations

import base64
import difflib
import gzip
import json
import os
import re
import secrets
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from atlas import paths

HISTORY_DIR = ".history"
MAX_REVISIONS = 50
MAX_DIFF_LINES = 24
_REV_ID = re.compile(r"rev-[0-9]+-[0-9a-f]{8}")
_SKILL_DIR_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,99}")


@dataclass(frozen=True)
class SkillRevision:
    id: str
    at_ms: int
    line: str
    paths: tuple[str, ...]
    diff: tuple[str, ...]
    restorable: bool

    def view(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "at_ms": self.at_ms,
            "line": self.line,
            "paths": list(self.paths),
            "diff": list(self.diff),
            "restorable": self.restorable,
        }


def _validated_skill_name(skill_name: str) -> str:
    if not _SKILL_DIR_NAME.fullmatch(skill_name):
        raise ValueError("Invalid skill name for history.")
    return skill_name


def _history_root() -> Path:
    root = paths.skills_dir()
    if root.is_symlink():
        raise ValueError("Skill directory cannot be a symlink.")
    base = root / HISTORY_DIR
    if base.is_symlink():
        raise ValueError("Skill history directory cannot be a symlink.")
    return base


def _skill_history_dir(skill_name: str) -> Path:
    clean = _validated_skill_name(skill_name)
    folder = _history_root() / clean
    if folder.is_symlink():
        raise ValueError("Skill history directory cannot be a symlink.")
    return folder


def _write_bytes_atomic(target: Path, payload: bytes) -> None:
    if target.is_symlink():
        raise ValueError("Skill history file cannot be a symlink.")
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".hist-", suffix=".tmp", dir=target.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _decode_utf8(raw: bytes) -> str | None:
    if b"\x00" in raw:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeError:
        return None


def _size_words(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


def _build_diff(
    before: dict[str, bytes] | None,
    after: dict[str, bytes],
    changed_paths: list[str],
) -> tuple[str, ...]:
    lines: list[str] = []
    for member in changed_paths:
        if len(lines) >= MAX_DIFF_LINES:
            break
        old_bytes = None if before is None else before.get(member)
        new_bytes = after.get(member)
        if old_bytes is None and new_bytes is not None:
            lines.append(f"+ Added {member} ({_size_words(len(new_bytes))})")
            continue
        if old_bytes is not None and new_bytes is None:
            lines.append(f"- Removed {member}")
            continue
        if old_bytes is None or new_bytes is None:
            continue
        old_text, new_text = _decode_utf8(old_bytes), _decode_utf8(new_bytes)
        if old_text is None or new_text is None:
            lines.append(f"Updated {member} ({_size_words(len(new_bytes))})")
            continue
        diff_lines = [
            entry
            for entry in difflib.unified_diff(
                old_text.splitlines(),
                new_text.splitlines(),
                lineterm="",
                n=1,
            )
            if not entry.startswith(("---", "+++", "@@"))
        ]
        if len(changed_paths) > 1 and diff_lines:
            lines.append(f"  {member}")
        for entry in diff_lines:
            if len(lines) >= MAX_DIFF_LINES:
                break
            lines.append(entry[:220])
    return tuple(lines[:MAX_DIFF_LINES])


def _read_index(folder: Path) -> list[dict[str, Any]]:
    index_file = folder / "index.json"
    if index_file.is_symlink() or not index_file.is_file():
        return []
    try:
        raw: Any = json.loads(index_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    return [cast(dict[str, Any], item) for item in cast(list[Any], raw) if isinstance(item, dict)]


def _parse_entry(item: dict[str, Any], snapshots_dir: Path) -> SkillRevision | None:
    rev_id = item.get("id")
    at_ms = item.get("at_ms")
    line = item.get("line")
    raw_paths = item.get("paths")
    raw_diff = item.get("diff")
    if (
        not isinstance(rev_id, str)
        or not _REV_ID.fullmatch(rev_id)
        or not isinstance(at_ms, int)
        or not isinstance(line, str)
        or not isinstance(raw_paths, list)
    ):
        return None
    paths_tuple = tuple(p for p in cast(list[Any], raw_paths) if isinstance(p, str))
    diff_tuple = (
        tuple(d for d in cast(list[Any], raw_diff) if isinstance(d, str))
        if isinstance(raw_diff, list)
        else ()
    )
    snap_file = snapshots_dir / f"{rev_id}.json.gz"
    restorable = bool(item.get("restorable")) and not snap_file.is_symlink() and snap_file.is_file()
    return SkillRevision(
        id=rev_id,
        at_ms=at_ms,
        line=line,
        paths=paths_tuple,
        diff=diff_tuple,
        restorable=restorable,
    )


def record_change(
    skill_name: str,
    *,
    line: str,
    before: dict[str, bytes] | None,
    after: dict[str, bytes],
    now_ms: int | None = None,
) -> SkillRevision:
    """Persist one revision entry and its pre-change snapshot inside `management.lock()`."""
    folder = _skill_history_dir(skill_name)
    snapshots_dir = folder / "snapshots"
    if snapshots_dir.is_symlink():
        raise ValueError("Skill snapshot directory cannot be a symlink.")
    at_ms = (
        now_ms if now_ms is not None else int(time.time() * 1000)  # noqa: TID251 - revision stamp fallback when caller passes no clock
    )
    rev_id = f"rev-{at_ms}-{secrets.token_hex(4)}"
    if before is None:
        changed = sorted(after)
    else:
        all_keys = sorted(set(before) | set(after))
        changed = [k for k in all_keys if before.get(k) != after.get(k)]
        if not changed:
            changed = sorted(after)
    diff = _build_diff(before, after, changed)
    restorable = before is not None
    if before is not None:
        encoded = {k: base64.b64encode(v).decode("ascii") for k, v in sorted(before.items())}
        compressed = gzip.compress(json.dumps(encoded).encode("utf-8"), compresslevel=6)
        _write_bytes_atomic(snapshots_dir / f"{rev_id}.json.gz", compressed)
    entries = _read_index(folder)
    clean_line = line.strip()[:200] or "Updated skill files"
    record = {
        "id": rev_id,
        "at_ms": at_ms,
        "line": clean_line,
        "paths": changed,
        "diff": list(diff),
        "restorable": restorable,
    }
    kept = [record, *entries][:MAX_REVISIONS]
    kept_ids = {str(item.get("id")) for item in kept}
    _write_bytes_atomic(folder / "index.json", json.dumps(kept, indent=2).encode("utf-8"))
    if snapshots_dir.is_dir():
        for snap in snapshots_dir.iterdir():
            if snap.is_symlink() or not snap.is_file():
                continue
            stem = snap.name.removesuffix(".json.gz")
            if stem not in kept_ids:
                snap.unlink(missing_ok=True)
    return SkillRevision(
        id=rev_id,
        at_ms=at_ms,
        line=clean_line,
        paths=tuple(changed),
        diff=diff,
        restorable=restorable,
    )


def list_revisions(skill_name: str) -> list[SkillRevision]:
    """Return newest-first revision history for a personal skill."""
    try:
        folder = _skill_history_dir(skill_name)
    except ValueError:
        return []
    if not folder.is_dir():
        return []
    snapshots_dir = folder / "snapshots"
    result: list[SkillRevision] = []
    for item in _read_index(folder):
        parsed = _parse_entry(item, snapshots_dir)
        if parsed is not None:
            result.append(parsed)
    return result


def load_snapshot(skill_name: str, revision_id: str) -> tuple[SkillRevision, dict[str, bytes]]:
    """Load the pre-change files captured before `revision_id`."""
    if not _REV_ID.fullmatch(revision_id):
        raise ValueError("Unknown revision.")
    folder = _skill_history_dir(skill_name)
    snapshots_dir = folder / "snapshots"
    if snapshots_dir.is_symlink():
        raise ValueError("Skill snapshot directory cannot be a symlink.")
    revision = next((r for r in list_revisions(skill_name) if r.id == revision_id), None)
    if revision is None:
        raise ValueError("No such revision in this skill's history.")
    if not revision.restorable:
        raise ValueError("This revision has no earlier snapshot to roll back to.")
    snap_file = snapshots_dir / f"{revision_id}.json.gz"
    if snap_file.is_symlink() or not snap_file.is_file():
        raise ValueError("The snapshot for this revision is unavailable.")
    try:
        raw_json: Any = json.loads(gzip.decompress(snap_file.read_bytes()).decode("utf-8"))
    except (OSError, ValueError, UnicodeError) as error:
        raise ValueError("The snapshot for this revision could not be read.") from error
    if not isinstance(raw_json, dict):
        raise ValueError("The snapshot for this revision is invalid.")
    restored: dict[str, bytes] = {}
    for member, encoded in cast(dict[Any, Any], raw_json).items():
        if not isinstance(member, str) or not isinstance(encoded, str):
            raise ValueError("The snapshot for this revision is invalid.")
        restored[member] = base64.b64decode(encoded, validate=True)
    return revision, restored


def clear_history(skill_name: str) -> None:
    """Remove all history snapshots for a deleted personal skill."""
    try:
        folder = _skill_history_dir(skill_name)
    except ValueError:
        return
    if folder.exists() and not folder.is_symlink():
        shutil.rmtree(folder)
