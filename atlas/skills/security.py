"""Admission checks bind instruction and helper scans to exact bounded package bytes."""

import hashlib
import json
import os
import sys
import tempfile
import unicodedata
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any, cast

from atlas import instruction_security, paths
from atlas.instruction_security import (
    MAX_INSTRUCTION_SCAN_CHARS,
    POLICY_VERSION,
    instruction_problem,
)
from atlas.memory import threats

DATA_SUFFIXES = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".pdf",
        ".docx",
        ".xlsx",
        ".pptx",
        ".ttf",
        ".woff2",
        ".bin",
    }
)
_DATA_SUFFIXES = DATA_SUFFIXES
_ADMITTED_AT_MOST = 4096
_admitted: OrderedDict[tuple[str, str, str], str | None] = OrderedDict()
_kept: dict[str, str | None] | None = None
_bundled: dict[str, str | None] = {}
_scanned_bundled = False
_KEPT_AT_MOST = 4096


def version(files: dict[str, bytes]) -> str:
    """Match catalog package identities while binding filenames and exact bytes."""
    digest = hashlib.sha256()
    for name, content in files.items():
        digest.update(name.encode() + b"\0" + len(content).to_bytes(8, "big") + content)
    return digest.hexdigest()


def admit_cached(origin: str, digest: str, refused: str | None) -> None:
    """Record an already-validated scan result in the bounded in-memory LRU."""
    key = (origin, digest, POLICY_VERSION)
    _admitted[key] = refused
    _admitted.move_to_end(key)
    if len(_admitted) > _ADMITTED_AT_MOST:
        _admitted.popitem(last=False)
    if origin == "bundled":
        _bundled[digest] = refused


def problem(files: dict[str, bytes], *, origin: str, digest: str | None = None) -> str | None:
    """Opaque assets are data; every instruction/helper byte must be completely scannable."""
    global _scanned_bundled
    key = (origin, digest or version(files), POLICY_VERSION)
    if key in _admitted:
        _admitted.move_to_end(key)
        refused = _admitted[key]
    else:
        if origin == "bundled" and key[1] in (kept := _kept_results()):
            refused = kept[key[1]]
        else:
            refused = _inspect(files, shipped=origin == "bundled")
            _scanned_bundled = _scanned_bundled or origin == "bundled"
        _admitted[key] = refused
        if len(_admitted) > _ADMITTED_AT_MOST:
            _admitted.popitem(last=False)
    if origin == "bundled":
        _bundled[key[1]] = refused
    return refused


def _write_json_atomic(target: Path, payload: dict[str, Any]) -> bool:
    try:
        descriptor, written = tempfile.mkstemp(dir=target.parent, prefix=target.name)
    except OSError:
        return False
    try:
        with os.fdopen(descriptor, "w") as stream:
            json.dump(payload, stream)
        os.replace(written, target)
    except OSError:
        Path(written).unlink(missing_ok=True)
        return False
    return True


def keep_bundled(versions: set[str]) -> None:
    """Write the results of a bundled listing's packages for the next process, once any of them
    had to be scanned. Kept results are a speed-up only, so failing to write one is no error."""
    global _scanned_bundled
    if not _scanned_bundled:
        return
    listed = {v: _bundled[v] for v in versions if v in _bundled}
    merged = {**_read_kept(), **listed}
    results = merged if len(merged) <= _KEPT_AT_MOST else listed
    if _write_json_atomic(paths.skill_admissions_file(), {"scanner": _SCANNER, "results": results}):
        _scanned_bundled = False


def _catalog_cache_file() -> Path:
    return paths.skill_admissions_file().with_name(".skill-catalog.json")


def read_bundled_catalog(root: str, stamp: str, catalog_id: str) -> list[list[Any]] | None:
    """Read the persisted bundled catalog when scanner, catalog code, root, and stamp match."""
    try:
        raw: Any = json.loads(_catalog_cache_file().read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    doc = cast(dict[str, Any], raw)
    if (
        doc.get("scanner") != _SCANNER
        or doc.get("catalog") != catalog_id
        or doc.get("root") != root
        or doc.get("stamp") != stamp
    ):
        return None
    items: Any = doc.get("skills")
    if not isinstance(items, list):
        return None
    typed = cast(list[Any], items)
    return (
        cast(list[list[Any]], typed)
        if all(isinstance(x, list) and len(cast(list[Any], x)) == 11 for x in typed)
        else None
    )


def bundled_stamp(root: Path, skip: frozenset[str]) -> str | None:
    """Fast single-pass stat digest of the shipped bundled root and each skill's SKILL.md."""
    try:
        root_st = os.lstat(root)
        if not os.path.isdir(root) or os.path.islink(root):
            return None
        digest = hashlib.sha256(f"{root_st.st_ino}:{root_st.st_mtime_ns}".encode())
        with os.scandir(root) as it:
            entries = sorted(
                (e.name, e.path, e.is_dir(follow_symlinks=False))
                for e in it
                if not e.name.startswith(".") and e.name not in skip
            )
        for name, path, is_dir in entries:
            st = os.lstat(path)
            digest.update(f"\n{name}:{st.st_ino}:{st.st_mtime_ns}:{st.st_size}".encode())
            if is_dir:
                try:
                    mst = os.lstat(os.path.join(path, "SKILL.md"))
                except FileNotFoundError:
                    mst = None
                if mst is not None:
                    digest.update(f":{mst.st_ino}:{mst.st_mtime_ns}:{mst.st_size}".encode())
    except OSError:
        return None
    return digest.hexdigest()


def encode_bundled(root: Path, fields: tuple[Any, ...]) -> list[Any]:
    """Serialize a bundled Skill's `astuple` into a compact JSON row."""
    pb: tuple[Any, ...] | None = fields[12]
    return [
        fields[0],
        fields[1],
        fields[2],
        fields[4],
        fields[6],
        cast(Path, fields[7]).relative_to(root).as_posix(),
        list(fields[8]),
        list(fields[9]),
        bool(fields[10]),
        list(fields[11]),
        None if pb is None else [pb[0], list(pb[1]), list(pb[2]), list(pb[3]), pb[4], bool(pb[5])],
    ]


def decode_bundled[T](
    root: Path,
    row: list[Any],
    skill_cls: Callable[..., T],
    playbook_cls: Callable[..., Any],
) -> T:
    """Reconstruct a bundled Skill from a cached JSON row."""
    pb_raw: Any = row[10]
    if isinstance(pb_raw, list):
        pb = cast(list[Any], pb_raw)
        spec = playbook_cls(
            default_schedule=pb[0],
            needs=tuple(pb[1]),
            preferences=tuple(pb[2]),
            never=tuple(pb[3]),
            getting_started=pb[4],
            starts_enabled=bool(pb[5]),
        )
    else:
        spec = None
    return skill_cls(
        id=str(row[0]),
        name=str(row[1]),
        description=str(row[2]),
        origin="bundled",
        version=str(row[3]),
        enabled=True,
        problem=str(row[4]) if row[4] is not None else None,
        directory=root / str(row[5]),
        requires_tools=tuple(row[6]),
        packages=tuple(row[7]),
        subagent_only=bool(row[8]),
        include_tools=tuple(row[9]),
        playbook=spec,
    )


def write_bundled_catalog(root: str, stamp: str, catalog_id: str, items: list[list[Any]]) -> None:
    """Atomically persist the bundled catalog beside skill_admissions_file; speed-up only."""
    _write_json_atomic(
        _catalog_cache_file(),
        {
            "scanner": _SCANNER,
            "catalog": catalog_id,
            "root": root,
            "stamp": stamp,
            "skills": items,
        },
    )


def _kept_results() -> dict[str, str | None]:
    global _kept
    if _kept is None:
        _kept = _read_kept()
    return _kept


def _read_kept() -> dict[str, str | None]:
    try:
        kept: Any = json.loads(paths.skill_admissions_file().read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(kept, dict) or cast(dict[str, Any], kept).get("scanner") != _SCANNER:
        return {}
    results: Any = cast(dict[str, Any], kept).get("results")
    if not isinstance(results, dict):
        return {}
    return {
        v: r
        for v, r in cast(dict[Any, Any], results).items()
        if isinstance(v, str) and len(v) == 64 and (r is None or isinstance(r, str))
    }


def _scanner() -> str:
    identity = f"{POLICY_VERSION}\0{sys.version}\0{unicodedata.unidata_version}"
    digest = hashlib.sha256(identity.encode())
    try:
        for module in (threats.__file__, instruction_security.__file__, __file__):
            digest.update(b"\0" + Path(module).read_bytes())
    except OSError:
        return os.urandom(32).hex()
    return digest.hexdigest()


_SCANNER = _scanner()


def _inspect(files: dict[str, bytes], *, shipped: bool) -> str | None:
    for name, content in files.items():
        path = PurePosixPath(name)
        if path.parts[0] in {"assets", "templates"} and path.suffix.lower() in _DATA_SUFFIXES:
            continue
        try:
            text = content.decode("utf-8")
        except UnicodeError:
            return "Security scan incomplete: unsupported instruction or helper encoding."
        if len(text) > MAX_INSTRUCTION_SCAN_CHARS:
            return "Security scan incomplete: instruction or helper exceeds the scan limit."
        if refused := instruction_problem(text, shipped=shipped):
            return refused
    return None
