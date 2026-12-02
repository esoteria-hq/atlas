"""Admission checks bind instruction and helper scans to exact bounded package bytes."""

import hashlib
import json
import os
import sys
import tempfile
import unicodedata
from pathlib import Path, PurePosixPath
from typing import Any, cast

from atlas import instruction_security, paths
from atlas.instruction_security import POLICY_VERSION, instruction_problem
from atlas.memory import threats
from atlas.memory.threats import MAX_SCAN_CHARS

_DATA_SUFFIXES = frozenset(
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
_admitted: dict[tuple[str, str, str], str | None] = {}
# Bundled packages' results by version, kept on disk for the next process: scanning the whole
# bundled tree took ten seconds of CPU in every new engine and test worker. Only the bundled tree
# is trusted to them, since whoever can write it can write this code too.
_kept: dict[str, str | None] | None = None
_bundled: dict[str, str | None] = {}
_scanned_bundled = False
# The most bundled results kept on disk before only the latest listing's are.
_KEPT_AT_MOST = 4096


def version(files: dict[str, bytes]) -> str:
    """Match catalog package identities while binding filenames and exact bytes."""
    digest = hashlib.sha256()
    for name, content in files.items():
        digest.update(name.encode() + b"\0" + len(content).to_bytes(8, "big") + content)
    return digest.hexdigest()


def problem(files: dict[str, bytes], *, origin: str) -> str | None:
    """Opaque assets are data; every instruction/helper byte must be completely scannable."""
    global _scanned_bundled
    key = (origin, version(files), POLICY_VERSION)
    if key in _admitted:
        refused = _admitted[key]
    elif origin == "bundled" and key[1] in (kept := _kept_results()):
        refused = kept[key[1]]
    else:
        refused = _inspect(files)
        _scanned_bundled = _scanned_bundled or origin == "bundled"
    if len(_admitted) >= 1024:
        _admitted.clear()
    _admitted[key] = refused
    if origin == "bundled":
        _bundled[key[1]] = refused
    return refused


def keep_bundled(versions: set[str]) -> None:
    """Write the results of a bundled listing's packages for the next process, once any of them
    had to be scanned. Kept results are a speed-up only, so failing to write one is no error."""
    global _scanned_bundled
    if not _scanned_bundled:
        return
    listed = {v: _bundled[v] for v in versions if v in _bundled}
    merged = {**_read_kept(), **listed}
    results = merged if len(merged) <= _KEPT_AT_MOST else listed
    target = paths.skill_admissions_file()
    try:
        # Written whole and then moved into place, so a process reading it never sees half.
        descriptor, written = tempfile.mkstemp(dir=target.parent, prefix=target.name)
    except OSError:
        return
    try:
        with os.fdopen(descriptor, "w") as stream:
            json.dump({"scanner": _SCANNER, "results": results}, stream)
        os.replace(written, target)
    except OSError:
        Path(written).unlink(missing_ok=True)
        return
    _scanned_bundled = False


def _kept_results() -> dict[str, str | None]:
    global _kept
    if _kept is None:
        _kept = _read_kept()
    return _kept


def _read_kept() -> dict[str, str | None]:
    """The results kept on disk, if the scanner that made them is this one, byte for byte."""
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
    """The scan's own identity: its code, its policy, and the Python whose `re` and Unicode
    tables it runs on. Any change to them leaves every kept result unused."""
    identity = f"{POLICY_VERSION}\0{sys.version}\0{unicodedata.unidata_version}"
    digest = hashlib.sha256(identity.encode())
    try:
        for module in (threats.__file__, instruction_security.__file__, __file__):
            digest.update(b"\0" + Path(module).read_bytes())
    except OSError:
        return os.urandom(32).hex()  # Code that can't be read is never matched.
    return digest.hexdigest()


_SCANNER = _scanner()


def _inspect(files: dict[str, bytes]) -> str | None:
    for name, content in files.items():
        path = PurePosixPath(name)
        if path.parts[0] in {"assets", "templates"} and path.suffix.lower() in _DATA_SUFFIXES:
            continue
        try:
            text = content.decode("utf-8")
        except UnicodeError:
            return "Security scan incomplete: unsupported instruction or helper encoding."
        if len(text) > MAX_SCAN_CHARS:
            return "Security scan incomplete: instruction or helper exceeds the scan limit."
        if refused := instruction_problem(text):
            return refused
    return None
